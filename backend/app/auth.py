import hashlib
import secrets
import smtplib
import ssl
from dataclasses import dataclass
from datetime import timedelta
from email.message import EmailMessage
from urllib.parse import urlencode

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import storage
from .config import get_settings
from .db import Audit, Company, Member, SessionLocal, Token, User, get_db, utcnow

settings = get_settings()
PASSWORDS = PasswordHasher()
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))
COOKIE = "__Host-bizmind_session" if settings.production else "bizmind_session"
LIFETIMES = {"session": timedelta(hours=12), "verify": timedelta(hours=24),
             "reset": timedelta(hours=1), "invite": timedelta(days=3)}
LOCAL_OUTBOX_NOTICE = (
    "Email delivery is disabled in this local workspace. "
    "The link is saved in the local outbox (backend/.private/outbox by default)."
)


def delivery_message(email_message, local_prefix=""):
    if settings.email_provider != "outbox":
        return email_message
    return f"{local_prefix}{LOCAL_OUTBOX_NOTICE}"


def bootstrap_admin():
    if not settings.bootstrap_admin_email:
        return
    email = settings.bootstrap_admin_email.lower()
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.platform_admin.is_(True)).limit(1)):
            return
        if db.scalar(select(User.id).where(User.email == email)):
            raise RuntimeError("The bootstrap email already belongs to an existing account.")
        user = User(email=email, name="Platform Administrator", verified=True, platform_admin=True,
                    password_hash=PASSWORDS.hash(settings.bootstrap_admin_password.get_secret_value()))
        db.add(user)
        db.flush()
        db.add(Audit(actor_id=user.id, action="auth.platform_admin_bootstrapped", details={}))
        db.commit()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def issue(db, user, purpose):
    secret = secrets.token_urlsafe(40)
    db.add(Token(user_id=user.id, purpose=purpose, digest=digest(secret), expires_at=utcnow() + LIFETIMES[purpose]))
    return secret


def token_user(db, secret, purpose, consume=False):
    if not secret or len(secret) > 150:
        return None
    match = select(Token).where(Token.digest == digest(secret), Token.purpose == purpose, Token.expires_at > utcnow())
    if consume:
        user_id = db.scalar(delete(Token).where(Token.id.in_(match.with_only_columns(Token.id))).returning(Token.user_id))
    else:
        user_id = db.scalar(match.with_only_columns(Token.user_id))
    return db.get(User, user_id) if user_id else None


def email_link(address, action, key):
    titles = {"verify": "Verify your BizMind email", "reset": "Reset your BizMind password", "invite": "Join your BizMind workspace"}
    link = settings.frontend_url + "/#" + urlencode({"action": action, "token": key})
    if settings.email_provider == "outbox":
        storage.put(f"outbox/{secrets.token_hex(16)}.txt", f"To: {address}\n{titles[action]}\n\n{link}\n".encode())
        return
    content = f"Open the following link to continue with BizMind AI:\n\n{link}\n\nIf you did not request this, you can ignore this email."
    if settings.email_provider == "brevo":
        response = httpx.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": settings.brevo_api_key.get_secret_value()},
            json={"sender": {"name": "BizMind", "email": settings.brevo_sender_email},
                  "to": [{"email": address}], "subject": titles[action], "textContent": content},
            timeout=10,
        )
        response.raise_for_status()
        return
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = address
    message["Subject"] = titles[action]
    message.set_content(content)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


def check_password(user, password):
    try:
        verified = PASSWORDS.verify(user.password_hash if user and user.password_hash else DUMMY_HASH, password)
        return bool(user and user.password_hash and verified)
    except (VerifyMismatchError, InvalidHashError):
        return False


def session_cookie(response: Response, secret):
    response.set_cookie(COOKIE, secret, max_age=int(LIFETIMES["session"].total_seconds()), httponly=True,
                        secure=settings.production, samesite="lax", path="/")


def clear_session_cookie(response: Response):
    response.delete_cookie(COOKIE, path="/", httponly=True, secure=settings.production, samesite="lax")


@dataclass(frozen=True)
class Identity:
    user: User
    company: Company | None
    role: str


def identity(request: Request, db: Session = Depends(get_db)):
    user = token_user(db, request.cookies.get(COOKIE), "session")
    if not user or not user.verified:
        raise HTTPException(401, "Sign in to continue.")
    if user.platform_admin:
        return Identity(user, None, "platform_admin")
    member = db.scalar(select(Member).where(Member.user_id == user.id))
    company = db.get(Company, member.company_id) if member else None
    if not company or company.status != "approved":
        raise HTTPException(403, "The company is awaiting approval or access is suspended.")
    return Identity(user, company, member.role)


def workspace(actor: Identity = Depends(identity)):
    if actor.company is None:
        raise HTTPException(403, "Company membership is required.")
    return actor


def role_access(*allowed):
    def authorize(actor: Identity = Depends(identity)):
        if actor.role not in allowed:
            raise HTTPException(403, "Your role does not allow this action.")
        return actor
    return authorize


manage = role_access("owner", "company_admin")
write_data = role_access("owner", "company_admin", "analyst")
platform = role_access("platform_admin")


def audit(db, actor, action, company_id=None, **details):
    db.add(Audit(company_id=company_id or (actor.company.id if actor and actor.company else None),
                 actor_id=actor.user.id if actor else None, action=action, details=details))
