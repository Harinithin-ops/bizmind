import logging
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import storage
from .assistant import rephrase, respond
from .auth import Identity, audit, workspace, write_data
from .config import get_settings
from .db import (Category, ChatMessage, Dataset, Notification, NotificationRead, Relationship,
                 Report, Version, get_db)
from .http import commit, download, file_data
from .ingestion import ALIASES, DataIssue, normalized
from .jobs import process_report, process_version, result_for, run_inline
from .schemas import CategoryPayload, ChatPayload, DatasetPatch, Filters, MappingPayload, RelationshipPayload, ReportPayload

router = APIRouter()
logger = logging.getLogger(__name__)
Db = Annotated[Session, Depends(get_db)]
MemberIdentity = Annotated[Identity, Depends(workspace)]
Editor = Annotated[Identity, Depends(write_data)]
FORMATS = {".csv", ".xls", ".xlsx"}


def dataset_for(db, actor, dataset_id):
    dataset = db.scalar(select(Dataset).where(Dataset.id == dataset_id, Dataset.company_id == actor.company.id))
    if not dataset:
        raise HTTPException(404, "Dataset not found.")
    return dataset


def version_for(db, actor, version_id, ready=False):
    version = db.scalar(select(Version).join(Dataset, Dataset.id == Version.dataset_id)
                        .where(Version.id == version_id, Dataset.company_id == actor.company.id))
    if not version:
        raise HTTPException(404, "Dataset version not found.")
    if ready and version.status != "ready":
        raise HTTPException(409, "Select a dataset version that has finished processing.")
    return version


def validate_category(db, actor, category_id):
    if category_id and not db.scalar(select(Category.id).where(Category.id == category_id, Category.company_id == actor.company.id)):
        raise HTTPException(404, "Dataset category not found.")


def version_info(row):
    return {"id": row.id, "dataset_id": row.dataset_id, "filename": row.original_name, "created_at": row.created_at,
            "status": row.status, "schema": row.schema_info, "mappings": row.mappings, "options": row.options,
            "quality": row.quality, "error": row.error}


def dataset_info(row, versions):
    return {"id": row.id, "name": row.name, "category_id": row.category_id, "description": row.description,
            "created_at": row.created_at, "versions": [version_info(version) for version in versions]}


def dispatch(task, id, background, db, row):
    if get_settings().inline_jobs:
        background.add_task(run_inline, task, str(id))
        return
    if not get_settings().redis_url:
        background.add_task(task.run, str(id))
        return
    try:
        task.delay(str(id))
    except Exception:
        logger.exception("Could not submit job %s", id)
        row.status = "failed"
        if isinstance(row, Version):
            row.error = "The processing queue is temporarily unavailable. Retry this version."
        db.commit()


@router.get("/datasets")
def datasets(actor: MemberIdentity, db: Db):
    rows = db.scalars(select(Dataset).where(Dataset.company_id == actor.company.id).order_by(Dataset.created_at.desc())).all()
    versions = db.scalars(select(Version).join(Dataset, Dataset.id == Version.dataset_id)
                          .where(Dataset.company_id == actor.company.id).order_by(Version.created_at.desc(), Version.id)).all()
    by_dataset = {}
    for version in versions:
        by_dataset.setdefault(version.dataset_id, []).append(version)
    return [dataset_info(row, by_dataset.get(row.id, [])) for row in rows]


@router.get("/categories")
def categories(actor: MemberIdentity, db: Db):
    rows = db.scalars(select(Category).where(Category.company_id == actor.company.id).order_by(Category.name))
    return [{"id": row.id, "name": row.name} for row in rows]


@router.post("/categories", status_code=201)
def create_category(body: CategoryPayload, actor: Editor, db: Db):
    category = Category(company_id=actor.company.id, name=body.name)
    db.add(category)
    commit(db)
    return {"id": category.id, "name": category.name}


@router.post("/datasets/upload", status_code=202)
async def upload(actor: Editor, db: Db, background: BackgroundTasks,
                 files: list[UploadFile] = File(...), dataset_id: UUID | None = Form(None),
                 category_id: UUID | None = Form(None)):
    if not 1 <= len(files) <= 5 or (dataset_id and len(files) != 1):
        raise HTTPException(422, "Upload up to five files or one new version of an existing dataset.")
    existing = dataset_for(db, actor, dataset_id) if dataset_id else None
    validate_category(db, actor, category_id)
    batch = [await file_data(file, FORMATS) for file in files]
    keys, versions = [], []
    try:
        for name, suffix, blob in batch:
            dataset = existing or Dataset(company_id=actor.company.id, category_id=category_id, name=name[:-len(suffix)][:150])
            if not existing:
                db.add(dataset)
                db.flush()
            key = f"{actor.company.id}/original/{uuid4()}{suffix}"
            storage.put(key, blob)
            keys.append(key)
            version = Version(dataset_id=dataset.id, original_name=name, original_key=key)
            db.add(version)
            versions.append(version)
            db.add(Notification(company_id=actor.company.id, title="Upload received",
                                message=f"{name} has been saved and queued for processing."))
            audit(db, actor, "dataset.uploaded", dataset_id=str(dataset.id))
        commit(db)
    except Exception:
        for key in keys:
            storage.delete(key)
        raise
    for version in versions:
        dispatch(process_version, version.id, background, db, version)
    return [version_info(version) for version in versions]


@router.patch("/datasets/{dataset_id}")
def edit_dataset(dataset_id: UUID, body: DatasetPatch, actor: Editor, db: Db):
    dataset = dataset_for(db, actor, dataset_id)
    validate_category(db, actor, body.category_id)
    for field, value in body.model_dump().items():
        setattr(dataset, field, value)
    audit(db, actor, "dataset.updated", dataset_id=str(dataset_id))
    db.commit()
    versions = db.scalars(select(Version).where(Version.dataset_id == dataset.id).order_by(Version.created_at.desc()))
    return dataset_info(dataset, versions)


@router.get("/versions/{version_id}/original")
def original(version_id: UUID, actor: Editor, db: Db):
    version = version_for(db, actor, version_id)
    audit(db, actor, "dataset.original_downloaded", version_id=str(version_id))
    db.commit()
    return download(storage.get(version.original_key), version.original_name)


@router.get("/mappings")
def mapping_roles(actor: MemberIdentity):
    return sorted(ALIASES)


@router.post("/versions/{version_id}/remap", status_code=202)
def remap(version_id: UUID, body: MappingPayload, actor: Editor, db: Db, background: BackgroundTasks):
    parent = version_for(db, actor, version_id)
    if parent.status not in {"ready", "failed"}:
        raise HTTPException(409, "Wait for processing to finish before reprocessing.")
    version = Version(dataset_id=parent.dataset_id, original_name=parent.original_name, original_key=parent.original_key,
                      mappings=body.mappings, options=body.model_dump(exclude={"mappings"}))
    db.add(version)
    audit(db, actor, "dataset.reprocessed", source_version=str(version_id))
    db.commit()
    dispatch(process_version, version.id, background, db, version)
    return version_info(version)


@router.post("/versions/{version_id}/retry", status_code=202)
def retry_version(version_id: UUID, actor: Editor, db: Db, background: BackgroundTasks):
    version_for(db, actor, version_id)
    version = db.scalar(select(Version).where(Version.id == version_id).with_for_update().execution_options(populate_existing=True))
    if version.status != "failed":
        raise HTTPException(409, "Only failed processing jobs can be retried.")
    version.status = "queued"
    version.error = ""
    db.commit()
    dispatch(process_version, version_id, background, db, version)
    return version_info(version)


@router.get("/relationships")
def relationships(actor: MemberIdentity, db: Db):
    confirmed = db.scalars(select(Relationship).where(Relationship.company_id == actor.company.id)).all()
    rows = db.execute(select(Version, Dataset.name).join(Dataset, Dataset.id == Version.dataset_id)
                      .where(Dataset.company_id == actor.company.id, Version.status == "ready")
                      .order_by(Version.created_at.desc()))
    latest = {}
    for version, name in rows:
        latest.setdefault(version.dataset_id, (version, name))
    candidates, seen = [], {}
    used = {(row.left_id, row.right_id, row.left_column, row.right_column) for row in confirmed}
    for version, name in latest.values():
        for column in version.schema_info:
            if column["type"] != "identifier" or normalized(column["name"]) in {"id", "code"}:
                continue
            key = normalized(column["name"])
            for prior, prior_name, prior_column in seen.get(key, []):
                pair = (prior.id, version.id, prior_column, column["name"])
                inverse = (version.id, prior.id, column["name"], prior_column)
                if prior.dataset_id != version.dataset_id and pair not in used and inverse not in used:
                    candidates.append({"left_id": prior.id, "right_id": version.id, "left_column": prior_column,
                                       "right_column": column["name"], "left_name": prior_name, "right_name": name})
                if len(candidates) >= 100:
                    break
            seen.setdefault(key, []).append((version, name, column["name"]))
            if len(candidates) >= 100:
                break
        if len(candidates) >= 100:
            break
    return {"confirmed": [{"id": row.id, "left_id": row.left_id, "right_id": row.right_id,
                           "left_column": row.left_column, "right_column": row.right_column} for row in confirmed],
            "suggestions": candidates}


@router.post("/relationships", status_code=201)
def confirm_relationship(body: RelationshipPayload, actor: Editor, db: Db):
    left = version_for(db, actor, body.left_id, ready=True)
    right = version_for(db, actor, body.right_id, ready=True)
    if left.dataset_id == right.dataset_id or any(
        column not in {item["name"] for item in version.schema_info}
        for version, column in ((left, body.left_column), (right, body.right_column))
    ):
        raise HTTPException(422, "Select existing columns from two different datasets.")
    values = body.model_dump()
    if body.left_id > body.right_id:
        values = {"left_id": body.right_id, "right_id": body.left_id,
                  "left_column": body.right_column, "right_column": body.left_column}
    relationship = Relationship(company_id=actor.company.id, **values)
    db.add(relationship)
    audit(db, actor, "dataset.relationship_confirmed", left=str(body.left_id), right=str(body.right_id))
    commit(db)
    return {"id": relationship.id}


@router.delete("/relationships/{relationship_id}", status_code=204)
def remove_relationship(relationship_id: UUID, actor: Editor, db: Db):
    row = db.scalar(select(Relationship).where(Relationship.id == relationship_id, Relationship.company_id == actor.company.id))
    if not row:
        raise HTTPException(404, "Relationship not found.")
    audit(db, actor, "dataset.relationship_removed", relationship_id=str(row.id))
    db.delete(row)
    db.commit()


def apply_filters(db, version, filters):
    try:
        return result_for(db, version, filters)
    except DataIssue as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/versions/{version_id}/analytics")
def analytics(version_id: UUID, body: Filters, actor: MemberIdentity, db: Db):
    version = version_for(db, actor, version_id, ready=True)
    return apply_filters(db, version, body.model_dump(mode="json"))


@router.post("/versions/{version_id}/recommendation-explanation")
def recommendation_explanation(version_id: UUID, body: Filters, actor: Editor, db: Db):
    version = version_for(db, actor, version_id, ready=True)
    if not actor.company.llm_enabled or not get_settings().llm_model:
        raise HTTPException(409, "Enable the AI provider in company settings and configure an LLM service.")
    recommendations = apply_filters(db, version, body.model_dump(mode="json"))["recommendations"]
    if not recommendations:
        raise HTTPException(409, "There are no evidence-backed recommendations for this selection.")
    source = "\n\n".join(
        f"{item['title']}. {item['evidence']} {item['action']} {item['limitations']}"
        for item in recommendations
    )
    return {"explanation": rephrase("Summarize the actions supported by this analysis.", source), "computed": source}


def report_info(row):
    return {"id": row.id, "version_id": row.version_id, "format": row.format, "status": row.status,
            "created_at": row.created_at, "filters": row.filters}


@router.get("/reports")
def reports(actor: MemberIdentity, db: Db):
    return [report_info(row) for row in db.scalars(select(Report).where(Report.company_id == actor.company.id).order_by(Report.created_at.desc()))]


@router.post("/reports", status_code=202)
def create_report(body: ReportPayload, actor: Editor, db: Db, background: BackgroundTasks):
    version = version_for(db, actor, body.version_id, ready=True)
    filters = body.model_dump(mode="json", exclude={"version_id", "format"})
    requirements = {"start": "date", "end": "date", "category": "category", "segment": "segment"}
    for key, role in requirements.items():
        if filters[key] and role not in version.mappings:
            raise HTTPException(422, f"This report needs a mapped {role} column for the selected filter.")
    row = Report(company_id=actor.company.id, version_id=body.version_id, format=body.format, filters=filters)
    db.add(row)
    audit(db, actor, "report.requested", version_id=str(body.version_id), format=body.format)
    db.commit()
    dispatch(process_report, row.id, background, db, row)
    return report_info(row)


@router.get("/reports/{report_id}/download")
def report_download(report_id: UUID, actor: MemberIdentity, db: Db):
    row = db.scalar(select(Report).where(Report.id == report_id, Report.company_id == actor.company.id, Report.status == "ready"))
    if not row:
        raise HTTPException(404, "Report not found or not ready.")
    return download(storage.get(row.storage_key), f"bizmind-report-{row.id}.{row.format}",
                    "application/pdf" if row.format == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/notifications")
def notifications(actor: MemberIdentity, db: Db):
    seen = select(NotificationRead.notification_id).where(NotificationRead.user_id == actor.user.id)
    rows = db.execute(select(Notification, Notification.id.in_(seen)).where(Notification.company_id == actor.company.id)
                      .order_by(Notification.created_at.desc()).limit(100))
    return [{"id": row.id, "title": row.title, "message": row.message, "level": row.level,
             "created_at": row.created_at, "read": bool(was_read)} for row, was_read in rows]


@router.get("/workspace")
def workspace_snapshot(actor: MemberIdentity, db: Db):
    return {"datasets": datasets(actor, db), "categories": categories(actor, db),
            "notifications": notifications(actor, db), "reports": reports(actor, db),
            "mappings": mapping_roles(actor)}


@router.post("/notifications/{notification_id}/read", status_code=204)
def read_notification(notification_id: UUID, actor: MemberIdentity, db: Db):
    row = db.scalar(select(Notification).where(Notification.id == notification_id, Notification.company_id == actor.company.id).with_for_update())
    if not row:
        raise HTTPException(404, "Notification not found.")
    if not db.get(NotificationRead, (actor.user.id, row.id)):
        db.add(NotificationRead(user_id=actor.user.id, notification_id=row.id))
        try:
            db.commit()
        except Exception:
            db.rollback()
            if not db.get(NotificationRead, (actor.user.id, row.id)):
                raise


def messages_for(db, actor, version_id):
    return select(ChatMessage).where(ChatMessage.user_id == actor.user.id, ChatMessage.version_id == version_id)


def message_info(row):
    return {"id": row.id, "role": row.role, "content": row.content, "evidence": row.evidence, "created_at": row.created_at}


@router.get("/chat/{version_id}")
def chat_history(version_id: UUID, actor: MemberIdentity, db: Db):
    version_for(db, actor, version_id, ready=True)
    rows = db.scalars(messages_for(db, actor, version_id).order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc()).limit(60)).all()
    return [message_info(row) for row in reversed(rows)]


@router.post("/chat")
def ask(body: ChatPayload, actor: Editor, db: Db):
    version = version_for(db, actor, body.version_id, ready=True)
    results = apply_filters(db, version, body.model_dump(mode="json", exclude={"version_id", "question"}))
    prior = db.scalars(messages_for(db, actor, version.id).where(ChatMessage.role == "assistant")
                       .order_by(ChatMessage.created_at.desc()).limit(3)).all()
    answer, evidence = respond(results, body.question, prior)
    evidence["computed_answer"] = answer
    if actor.company.llm_enabled:
        answer = rephrase(body.question, answer, [row.evidence.get("computed_answer", row.content) for row in prior])
    question = ChatMessage(user_id=actor.user.id, version_id=version.id, role="user", content=body.question)
    reply = ChatMessage(user_id=actor.user.id, version_id=version.id, role="assistant", content=answer, evidence=evidence)
    db.add_all([question, reply])
    db.commit()
    return [message_info(question), message_info(reply)]
