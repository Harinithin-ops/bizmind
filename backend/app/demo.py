from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4

from sqlalchemy import select

from . import storage
from .auth import PASSWORDS
from .config import get_settings
from .db import Audit, Category, Company, Dataset, Member, SessionLocal, User, Version
from .jobs import process_version


EMAIL = "demo@bizmind.example.com"
SAMPLES = (
    ("inventory-snapshot.csv", "Inventory Snapshot", "Operations", "On-hand quantities and reorder levels by SKU."),
    ("fulfillment-performance.csv", "Fulfillment Performance", "Operations", "Shipment and delivery measures by month and site."),
    ("monthly-sales.csv", "Monthly Sales", "Finance", "Revenue, expenses and profitability across twelve months."),
)


def create_demo():
    settings = get_settings()
    if settings.production or settings.s3_bucket or not settings.database_url.startswith("sqlite:"):
        raise ValueError("The presentation seed requires local mode, SQLite and local file storage.")
    sample_dir = Path(__file__).resolve().parents[2] / "samples"
    files = {name: (sample_dir / name).read_bytes() for name, *_ in SAMPLES}
    password = None
    keys = []
    pending = []
    with SessionLocal() as db:
        try:
            user = db.scalar(select(User).where(User.email == EMAIL))
            company = db.scalar(select(Company).where(Company.email == EMAIL))
            if user or company:
                member = db.scalar(select(Member).where(Member.user_id == user.id)) if user else None
                if not (user and company and member and member.company_id == company.id
                        and company.profile.get("workspace_type") == "Presentation demo"
                        and not user.platform_admin and company.status == "approved"):
                    raise ValueError("The demo email already belongs to another or inactive account.")
            else:
                password = "BizMind-" + token_urlsafe(12)
                company = Company(name="BizMind Presentation", email=EMAIL, industry="Retail and distribution",
                                  status="approved", profile={"domain": "bizmind.example.com",
                                  "website": "https://bizmind.example.com", "workspace_type": "Presentation demo"})
                user = User(email=EMAIL, name="Demo Presenter", verified=True, password_hash=PASSWORDS.hash(password))
                db.add_all([company, user])
                db.flush()
                db.add(Member(company_id=company.id, user_id=user.id, role="owner"))
                db.add(Audit(company_id=company.id, actor_id=user.id, action="demo.workspace_created"))
            for filename, title, category_name, description in SAMPLES:
                dataset = db.scalar(select(Dataset).where(Dataset.company_id == company.id, Dataset.name == title))
                if dataset:
                    version = db.scalar(select(Version).where(Version.dataset_id == dataset.id)
                                        .order_by(Version.created_at.desc()).limit(1))
                    if version:
                        if version.status in {"queued", "failed"}:
                            pending.append(version.id)
                        prior_sales_fixture = files[filename].replace(b",INR,", b",USD,") if filename == "monthly-sales.csv" else None
                        if not prior_sales_fixture or storage.get(version.original_key).splitlines() != prior_sales_fixture.splitlines():
                            continue
                else:
                    category = db.scalar(select(Category).where(Category.company_id == company.id, Category.name == category_name))
                    if not category:
                        category = Category(company_id=company.id, name=category_name)
                        db.add(category)
                        db.flush()
                    dataset = Dataset(company_id=company.id, category_id=category.id, name=title, description=description)
                    db.add(dataset)
                    db.flush()
                key = f"{company.id}/original/{uuid4()}.csv"
                storage.put(key, files[filename])
                keys.append(key)
                version = Version(dataset_id=dataset.id, original_name=filename, original_key=key)
                db.add(version)
                db.flush()
                pending.append(version.id)
            db.commit()
        except Exception:
            for key in keys:
                storage.delete(key)
            raise
    for version_id in pending:
        process_version.run(str(version_id))
    with SessionLocal() as db:
        failed = [version_id for version_id in pending if db.get(Version, version_id).status != "ready"]
    if failed:
        if password:
            print(f"Presentation login: {EMAIL}\nPassword: {password}")
        raise RuntimeError("A sample dataset failed to process. Rerun create-demo to retry.")
    return EMAIL, password
