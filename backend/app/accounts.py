import logging
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import storage
from .auth import (COOKIE, PASSWORDS, Identity, audit, check_password, clear_session_cookie, delivery_message, email_link, identity,
                   issue, manage, platform, session_cookie, token_user, workspace)
from .db import Audit, Company, CompanyDocument, Dataset, Member, Notification, Report, Token, User, Version, get_db
from .http import commit, download, file_data
from .schemas import (CompanyReview, EmailPayload, InvitePayload, KeyPayload, Login, MemberRole, PasswordPayload,
                      PlatformRole, Registration, SettingsPayload, VerificationDocument)

router = APIRouter()
logger = logging.getLogger(__name__)
Db = Annotated[Session, Depends(get_db)]
MemberIdentity = Annotated[Identity, Depends(workspace)]
Manager = Annotated[Identity, Depends(manage)]
Platform = Annotated[Identity, Depends(platform)]
DOCUMENTS = {".pdf": (b"%PDF-", "application/pdf"), ".png": (b"\x89PNG\r\n\x1a\n", "image/png"),
             ".jpg": (b"\xff\xd8\xff", "image/jpeg"), ".jpeg": (b"\xff\xd8\xff", "image/jpeg")}


def read_json(model, payload):
    try:
        return model.model_validate_json(payload)
    except ValidationError as error:
        raise HTTPException(422, [{"loc": ["body", *item["loc"]], "msg": item["msg"]} for item in error.errors()]) from None


async def verification_file(file):
    name, suffix, blob = await file_data(file, DOCUMENTS)
    signature, media = DOCUMENTS[suffix]
    if not blob.startswith(signature):
        raise HTTPException(422, "The document content does not match the file extension.")
    return name, blob, media


def user_email(db, email):
    return db.scalar(select(User).where(User.email == email.lower()))


def send(address, purpose, secret):
    try:
        email_link(address, purpose, secret)
    except Exception:
        logger.error("Email delivery failed for %s", purpose)
        raise HTTPException(503, "Email delivery is unavailable. Try requesting a new link.") from None


@router.post("/auth/register", status_code=201)
async def register(db: Db, payload: str = Form(...), file: UploadFile = File(...)):
    values = read_json(Registration, payload)
    name, blob, media = await verification_file(file)
    email = values.email.lower()
    if user_email(db, email) or db.scalar(select(Company.id).where(Company.email == email)):
        raise HTTPException(409, "A company or account already uses this email.")
    profile = values.model_dump(mode="json", exclude={"name", "email", "industry", "password"})
    profile["domain"] = values.domain or values.website.host
    company = Company(name=values.name, email=email, industry=values.industry, profile=profile)
    user = User(email=email, name=values.representative, password_hash=PASSWORDS.hash(values.password))
    db.add_all([company, user])
    db.flush()
    key = f"{company.id}/verification/{uuid4()}"
    db.add(Member(company_id=company.id, user_id=user.id, role="owner"))
    db.add(CompanyDocument(company_id=company.id, name=name, storage_key=key, media_type=media))
    secret = issue(db, user, "verify")
    audit(db, Identity(user, company, "owner"), "company.registered")
    storage.put(key, blob)
    try:
        commit(db)
    except Exception:
        storage.delete(key)
        raise
    send(email, "verify", secret)
    return {"message": delivery_message(
        "Check your company email to confirm the registration. Platform review follows email confirmation.",
        "Registration saved. ",
    )}


@router.post("/auth/verification-document")
async def new_document(db: Db, payload: str = Form(...), file: UploadFile = File(...)):
    values = read_json(VerificationDocument, payload)
    user = user_email(db, values.company_email)
    if not check_password(user, values.password):
        raise HTTPException(401, "Email or password is incorrect.")
    company = db.scalar(select(Company).where(Company.email == user.email).with_for_update())
    if not company or company.status not in {"needs_info", "rejected"}:
        raise HTTPException(409, "The company cannot resubmit a verification document at this stage.")
    name, blob, media = await verification_file(file)
    key = f"{company.id}/verification/{uuid4()}"
    storage.put(key, blob)
    db.add(CompanyDocument(company_id=company.id, name=name, storage_key=key, media_type=media))
    company.status = "pending"
    audit(db, Identity(user, company, "owner"), "company.document_resubmitted")
    try:
        commit(db)
    except Exception:
        storage.delete(key)
        raise
    return {"message": "Updated document submitted for review."}


@router.post("/auth/login")
def login(payload: Login, response: Response, request: Request, db: Db):
    user = user_email(db, payload.email)
    if not check_password(user, payload.password):
        raise HTTPException(401, "Email or password is incorrect.")
    if not user.verified:
        raise HTTPException(403, delivery_message(
            "Confirm your email before signing in. Use Resend verification if you need a new link.",
            "Confirm your email before signing in. ",
        ))
    member = db.scalar(select(Member).where(Member.user_id == user.id))
    company = db.get(Company, member.company_id) if member else None
    if not user.platform_admin and (not company or company.status != "approved"):
        note = f" {company.review_note}" if company and company.review_note else ""
        status = company.status.replace("_", " ") if company else "unavailable"
        raise HTTPException(403, f"Company access is {status}.{note}")
    previous = request.cookies.get(COOKIE)
    if previous:
        token_user(db, previous, "session", consume=True)
    session_cookie(response, issue(db, user, "session"))
    audit(db, Identity(user, company, "platform_admin" if user.platform_admin else member.role), "auth.login")
    db.commit()
    return {"role": "platform_admin" if user.platform_admin else member.role}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, db: Db):
    token_user(db, request.cookies.get(COOKIE), "session", consume=True)
    db.commit()
    clear_session_cookie(response)


@router.get("/auth/me")
def me(actor: Annotated[Identity, Depends(identity)]):
    return {"id": actor.user.id, "name": actor.user.name, "email": actor.user.email,
            "role": actor.role, "company": company_info(actor.company) if actor.company else None}


def company_info(company):
    return {"id": company.id, "name": company.name, "email": company.email, "industry": company.industry,
            "status": company.status, "note": company.review_note, "profile": company.profile, "llm_enabled": company.llm_enabled}


@router.post("/auth/resend")
@router.post("/auth/forgot")
def request_link(payload: EmailPayload, request: Request, db: Db):
    purpose = "verify" if request.url.path.endswith("/resend") else "reset"
    user = user_email(db, payload.email)
    if user and user.password_hash and ((purpose == "verify" and not user.verified) or (purpose == "reset" and user.verified)):
        secret = issue(db, user, purpose)
        db.commit()
        try:
            send(user.email, purpose, secret)
        except HTTPException:
            pass
    return {"message": delivery_message(
        "If an eligible account exists, a link will be sent to that address.",
        "If an eligible account exists, BizMind creates a new link. ",
    )}


@router.post("/auth/verify")
def verify(payload: KeyPayload, db: Db):
    user = token_user(db, payload.token, "verify", consume=True)
    if not user:
        raise HTTPException(400, "This verification link is invalid or has expired.")
    user.verified = True
    db.execute(delete(Token).where(Token.user_id == user.id, Token.purpose == "verify"))
    db.commit()
    return {"message": "Email confirmed. You can sign in after your company is approved."}


@router.post("/auth/reset")
@router.post("/auth/invite")
def set_password(payload: PasswordPayload, request: Request, db: Db):
    purpose = "invite" if request.url.path.endswith("/invite") else "reset"
    user = token_user(db, payload.token, purpose, consume=True)
    if not user:
        raise HTTPException(400, "This link is invalid or has expired.")
    user.password_hash = PASSWORDS.hash(payload.password)
    user.verified = True
    db.execute(delete(Token).where(Token.user_id == user.id, Token.purpose.in_(("session", purpose))))
    db.commit()
    return {"message": "Your password is ready. Sign in to continue."}


@router.get("/company/members")
def members(actor: Manager, db: Db):
    records = db.execute(select(User, Member).join(Member, Member.user_id == User.id)
                         .where(Member.company_id == actor.company.id).order_by(User.name))
    return [{"id": user.id, "email": user.email, "name": user.name, "verified": user.verified, "role": member.role}
            for user, member in records]


@router.post("/company/members", status_code=201)
def invite_user(payload: InvitePayload, actor: Manager, db: Db):
    if payload.role == "company_admin" and actor.role != "owner":
        raise HTTPException(403, "Only the company owner can appoint administrators.")
    email = payload.email.lower()
    user = user_email(db, email)
    if user:
        member = db.scalar(select(Member).where(Member.user_id == user.id, Member.company_id == actor.company.id))
        if not member or user.verified or member.role != payload.role:
            raise HTTPException(409, "This email already has an account.")
    else:
        user = User(email=email, name=payload.name)
        db.add(user)
        db.flush()
        db.add(Member(company_id=actor.company.id, user_id=user.id, role=payload.role))
    secret = issue(db, user, "invite")
    audit(db, actor, "member.invited", user_id=str(user.id), role=payload.role)
    commit(db)
    send(email, "invite", secret)
    return {"message": delivery_message("Invitation sent.", "Invitation created. ")}


@router.patch("/company/members/{user_id}")
def change_member(user_id: UUID, payload: MemberRole, actor: Manager, db: Db):
    member = db.scalar(select(Member).where(Member.user_id == user_id, Member.company_id == actor.company.id).with_for_update())
    if not member:
        raise HTTPException(404, "Member not found.")
    if member.role == "owner" or user_id == actor.user.id or (
        "company_admin" in {member.role, payload.role} and actor.role != "owner"
    ):
        raise HTTPException(403, "Your role cannot make this change.")
    member.role = payload.role
    audit(db, actor, "member.role_changed", user_id=str(user_id), role=payload.role)
    db.commit()
    return {"message": "Workspace role updated."}


@router.patch("/company/settings")
def company_settings(payload: SettingsPayload, actor: Manager, db: Db):
    actor.company.llm_enabled = payload.llm_enabled
    audit(db, actor, "company.llm_settings", enabled=payload.llm_enabled)
    db.commit()
    return company_info(actor.company)


@router.get("/admin/companies")
def companies(actor: Platform, db: Db):
    records = db.execute(select(Company, User.verified).join(User, User.email == Company.email).order_by(Company.created_at.desc()))
    return [{**company_info(company), "verified": verified} for company, verified in records]


@router.get("/admin/companies/{company_id}/documents")
def verification_documents(company_id: UUID, actor: Platform, db: Db):
    records = db.scalars(select(CompanyDocument).where(CompanyDocument.company_id == company_id).order_by(CompanyDocument.created_at.desc()))
    return [{"id": row.id, "name": row.name, "created_at": row.created_at} for row in records]


@router.get("/admin/documents/{document_id}")
def review_document(document_id: UUID, actor: Platform, db: Db):
    record = db.get(CompanyDocument, document_id)
    if not record:
        raise HTTPException(404, "Document not found.")
    audit(db, actor, "company.document_downloaded", record.company_id, document_id=str(record.id))
    db.commit()
    return download(storage.get(record.storage_key), record.name, record.media_type)


@router.post("/admin/companies/{company_id}/review")
def review(company_id: UUID, payload: CompanyReview, actor: Platform, db: Db):
    company = db.scalar(select(Company).where(Company.id == company_id).with_for_update())
    if not company:
        raise HTTPException(404, "Company not found.")
    if payload.status in {"needs_info", "rejected", "suspended"} and not payload.note:
        raise HTTPException(422, "Provide a reason or describe the information required.")
    if payload.status == "approved":
        owner = user_email(db, company.email)
        if not owner or not owner.verified or not db.scalar(select(CompanyDocument.id).where(CompanyDocument.company_id == company.id).limit(1)):
            raise HTTPException(409, "A confirmed email and a verification document are required.")
    company.status = payload.status
    company.review_note = payload.note
    if payload.status != "approved":
        user_ids = select(Member.user_id).where(Member.company_id == company.id)
        db.execute(delete(Token).where(Token.user_id.in_(user_ids), Token.purpose == "session"))
    db.add(Notification(company_id=company.id, title="Company review updated",
                        message=f"Status: {company.status.replace('_', ' ')}. {company.review_note}"))
    audit(db, actor, "company.reviewed", company.id, status=company.status)
    db.commit()
    return company_info(company)


@router.get("/admin/users")
def platform_users(actor: Platform, db: Db):
    records = db.execute(select(User, Member.role).outerjoin(Member, User.id == Member.user_id).order_by(User.created_at.desc()).limit(500))
    return [{"id": user.id, "name": user.name, "email": user.email, "verified": user.verified,
             "role": "platform_admin" if user.platform_admin else role, "platform_admin": user.platform_admin, "eligible": role is None}
            for user, role in records]


@router.patch("/admin/users/{user_id}")
def set_platform_role(user_id: UUID, payload: PlatformRole, actor: Platform, db: Db):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found.")
    if user_id == actor.user.id or not target.verified or db.scalar(select(Member.id).where(Member.user_id == user_id)):
        raise HTTPException(403, "Only a separate verified platform account can change platform roles.")
    target.platform_admin = payload.enabled
    db.execute(delete(Token).where(Token.user_id == target.id, Token.purpose == "session"))
    audit(db, actor, "platform.role_changed", user_id=str(user_id), enabled=payload.enabled)
    db.commit()
    return {"message": "Platform role updated."}


@router.get("/admin/operations")
def platform_operations(actor: Platform, db: Db):
    events = db.scalars(select(Audit).order_by(Audit.created_at.desc()).limit(200))
    return {"jobs": dict(db.execute(select(Version.status, func.count()).group_by(Version.status)).all()),
            "reports": dict(db.execute(select(Report.status, func.count()).group_by(Report.status)).all()),
            "usage": {"companies": db.scalar(select(func.count()).select_from(Company)),
                      "users": db.scalar(select(func.count()).select_from(User)),
                      "datasets": db.scalar(select(func.count()).select_from(Dataset))},
            "audit": [{"id": event.id, "action": event.action, "company_id": event.company_id, "actor_id": event.actor_id,
                       "details": event.details, "created_at": event.created_at} for event in events]}
