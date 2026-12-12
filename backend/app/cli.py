import argparse
from getpass import getpass
from uuid import UUID

from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select

from .auth import PASSWORDS
from .db import SessionLocal, User
from .demo import create_demo
from .jobs import process_report, process_version


def main():
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    actions = parser.add_subparsers(dest="action", required=True)
    admin = actions.add_parser("create-admin")
    admin.add_argument("email")
    admin.add_argument("--name", default="Platform Administrator")
    admin.add_argument("--inactive", action="store_true")
    actions.add_parser("create-demo", help="Create a local presentation workspace with sample data.")
    replay = actions.add_parser("replay-job")
    replay.add_argument("kind", choices=["dataset", "report"])
    replay.add_argument("id", type=UUID)
    args = parser.parse_args()
    if args.action == "create-demo":
        try:
            email, password = create_demo()
        except (RuntimeError, ValueError) as exc:
            parser.error(str(exc))
        print(f"Presentation login: {email}")
        if password:
            print(f"Password: {password}")
        return
    if args.action == "replay-job":
        task = process_version if args.kind == "dataset" else process_report
        task.run(str(args.id))
        return
    email = TypeAdapter(EmailStr).validate_python(args.email).lower()
    password = getpass("Administrator password (at least 12 characters): ")
    if not 12 <= len(password) <= 128 or password != getpass("Repeat password: "):
        parser.error("Passwords must match and contain 12–128 characters.")
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.email == email)):
            parser.error("An account with this email already exists.")
        db.add(User(email=email, name=args.name, password_hash=PASSWORDS.hash(password), platform_admin=not args.inactive, verified=True))
        db.commit()
    print(f"Created platform account for {email}.")


if __name__ == "__main__":
    main()
