import logging
from datetime import datetime, timezone
from io import BytesIO
from threading import Lock
from uuid import UUID

import pandas as pd
from celery import Celery
from sqlalchemy import select

from . import storage
from .analytics import analyze, numeric_profiles
from .config import get_settings
from .db import Analysis, Company, Dataset, Notification, Report, SessionLocal, Version
from .ingestion import MONEY, DataIssue, clean
from .reports import generate

settings = get_settings()
logger = logging.getLogger(__name__)
inline_lock = Lock()
celery = Celery("bizmind", broker=settings.redis_url or "memory://")
celery.conf.update(task_serializer="json", accept_content=["json"], task_ignore_result=True,
                   task_acks_late=True, task_reject_on_worker_lost=True, worker_prefetch_multiplier=1)


def run_inline(task, id):
    with inline_lock:
        task.run(id)


def result_for(db, version, filters):
    hints = version.quality.get("currency_hints")
    if any(filters.values()):
        frame = pd.read_parquet(BytesIO(storage.get(version.processed_key)))
        return analyze(frame, version.mappings, filters, hints)
    result = db.scalar(select(Analysis.result).where(Analysis.version_id == version.id))
    if result is not None and "currency_source" not in result and MONEY.intersection(version.mappings):
        frame = pd.read_parquet(BytesIO(storage.get(version.processed_key)))
        return analyze(frame, version.mappings, currency_hints=hints)
    if result is None or "numeric_columns" in result:
        return result
    mapped = set(version.mappings.values())
    columns = [column["name"] for column in version.schema_info
               if column["type"] == "numeric" and column["name"] not in mapped]
    profiles = []
    if columns:
        frame = pd.read_parquet(BytesIO(storage.get(version.processed_key)), columns=columns)
        profiles = numeric_profiles(frame, version.mappings, hints)
    return {**result, "numeric_columns": profiles}


@celery.task
def process_version(record_id):
    started = datetime.now(timezone.utc)
    with SessionLocal() as db:
        version = db.scalar(select(Version).where(Version.id == UUID(record_id)).with_for_update())
        if not version or version.status not in {"queued", "failed"}:
            return
        dataset = db.get(Dataset, version.dataset_id)
        try:
            source = storage.get(version.original_key)
            frame, schema, mappings, quality = clean(source, version.original_name, version.mappings, version.options)
            results = analyze(frame, mappings, currency_hints=quality["currency_hints"])
            key = f"{dataset.company_id}/processed/{version.id}.parquet"
            storage.put(key, frame.to_parquet(index=False))
            version.processed_key = key
            version.schema_info = schema
            version.mappings = mappings
            quality["processing_ms"] = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
            version.quality = quality
            version.status = "ready"
            version.error = ""
            db.add(Analysis(version_id=version.id, result=results))
            db.add(Notification(company_id=dataset.company_id, title="Dataset ready",
                                message=f"{dataset.name} has {quality['processed']:,} processed records. Analytics and eligible predictions are available."))
            if quality["score"] < 100:
                db.add(Notification(company_id=dataset.company_id, title="Review data quality", message=f"{dataset.name} scored {quality['score']:.1f}%.", level="warning"))
            if results["anomalies"]:
                db.add(Notification(company_id=dataset.company_id, title="Unusual patterns detected",
                                    message=f"Review {len(results['anomalies'])} flagged monthly observations in {dataset.name}.", level="warning"))
        except Exception as exc:
            logger.exception("Dataset processing failed for %s", version.id)
            db.rollback()
            version = db.scalar(select(Version).where(Version.id == UUID(record_id)).with_for_update())
            if version.status == "ready":
                return
            version.status = "failed"
            version.error = str(exc) if isinstance(exc, DataIssue) else "The file could not be parsed or processed. Check its format and try a new version."
            db.add(Notification(company_id=dataset.company_id, title="Dataset processing failed", message=f"{dataset.name}: {version.error}", level="error"))
        db.commit()


@celery.task
def process_report(record_id):
    with SessionLocal() as db:
        report = db.scalar(select(Report).where(Report.id == UUID(record_id)).with_for_update())
        if not report or report.status not in {"queued", "failed"}:
            return
        company = db.get(Company, report.company_id)
        version = db.get(Version, report.version_id)
        dataset = db.get(Dataset, version.dataset_id)
        try:
            result = result_for(db, version, report.filters)
            key = f"{company.id}/reports/{report.id}.{report.format}"
            storage.put(key, generate(company, dataset, report, result, version.quality))
            report.storage_key = key
            report.status = "ready"
            db.add(Notification(company_id=company.id, title="Report ready", message=f"The {report.format.upper()} report for {dataset.name} is ready to download."))
        except Exception:
            logger.exception("Report generation failed for %s", report.id)
            report.status = "failed"
            db.add(Notification(company_id=company.id, title="Report generation failed", message=f"Review the reporting filters for {dataset.name} and retry.", level="error"))
        db.commit()
