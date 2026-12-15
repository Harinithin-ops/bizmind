import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from alembic import command
from alembic.config import Config
import httpx
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

# Initialize a private database and object store before importing application settings.
TEMP = tempfile.TemporaryDirectory()
os.environ.update(APP_ENV="local", DATABASE_URL="sqlite:///" + (Path(TEMP.name) / "test.db").as_posix(),
                  LOCAL_STORAGE=str(Path(TEMP.name) / "private"), FRONTEND_URL="http://localhost:3000",
                  S3_BUCKET="", REDIS_URL="", SMTP_HOST="", SMTP_FROM="", SMTP_USER="", SMTP_PASSWORD="", LLM_MODEL="",
                  BREVO_API_KEY="", BREVO_SENDER_EMAIL="", BOOTSTRAP_ADMIN_EMAIL="", BOOTSTRAP_ADMIN_PASSWORD="")

from app import auth
from app.analytics import analyze
from app.assistant import respond
from app.auth import PASSWORDS
from app.config import Settings
from app.db import SessionLocal, User, engine
from app.ingestion import DataIssue, clean
from app.main import app

ORIGIN = {"Origin": "http://localhost:3000"}
PASSWORD = "a-long-test-password"


class EmailTests(unittest.TestCase):
    def test_brevo_sends_the_same_verification_link_over_https(self):
        provider = Settings(_env_file=None, brevo_api_key="test-api-key", brevo_sender_email="sender@example.com",
                            frontend_url="https://app.example.com")
        outbound = httpx.Response(201, request=httpx.Request("POST", "https://api.brevo.com/v3/smtp/email"))
        with patch.object(auth, "settings", provider), patch.object(auth.httpx, "post", return_value=outbound) as send:
            auth.email_link("recipient@example.com", "verify", "verification-test-token")
        self.assertEqual(send.call_args.args[0], "https://api.brevo.com/v3/smtp/email")
        payload = send.call_args.kwargs["json"]
        self.assertEqual(payload["to"], [{"email": "recipient@example.com"}])
        self.assertEqual(payload["sender"]["email"], "sender@example.com")
        self.assertIn("https://app.example.com/#action=verify&token=verification-test-token", payload["textContent"])


def csv_data():
    rows = ["Date,Revenue,Expenses,Order_ID,Customer_ID,Category,Notes"]
    for index in range(1, 13):
        rows.append(f"2025-{index:02}-01,{index * 100},{index * 50},o{index},c{index % 3},Core,{'missing' if index != 12 else ''}")
    return ("\n".join(rows) + "\n").encode()


class IngestionTests(unittest.TestCase):
    def test_rupee_grouping_and_explicit_currency(self):
        data = 'Revenue\n"₹12,10,800.00"\n"Rs. 1,20,000"\n'.encode()
        frame, _, mappings, quality = clean(data, "revenue.csv", {}, {})
        result = analyze(frame, mappings, currency_hints=quality["currency_hints"])
        self.assertEqual(result["currency"], "INR")
        self.assertEqual(result["metrics"]["revenue"]["value"], 1330800)
        answer, _ = respond(result, "What is the total revenue?", [])
        self.assertIn("₹13,30,800.00", answer)
        frame, _, mappings, _ = clean(b"Revenue,Currency\n100,USD", "revenue.csv", {}, {})
        self.assertEqual(analyze(frame, mappings)["currency"], "USD")

    def test_custom_numeric_columns_follow_selected_records(self):
        data = b"Date,Shipments,Transit Days\n2025-01-01,30,2\n2025-02-01,10,4\n2025-02-02,20,2\n"
        frame, _, mappings, _ = clean(data, "fulfillment.csv", {}, {})
        result = analyze(frame, mappings, {"start": "2025-02-01"})
        self.assertIsNone(result["metrics"]["revenue"]["value"])
        self.assertEqual(result["numeric_columns"][0], {"name": "Shipments", "count": 2, "missing": 0,
                                                         "minimum": 10, "average": 15, "maximum": 20})
        answer, evidence = respond(result, "What is the average for Shipments?", [])
        self.assertIn("Shipments averages 15.00", answer)
        self.assertEqual(evidence["table"][0]["count"], 2)

    def test_dates_ambiguity_and_currency(self):
        data = 'Date,Revenue,Order_ID\n01/02/2025,"$2,000.00",0002\n03/04/2025,€50,0003\n'.encode()
        frame, schema, mappings, quality = clean(data, "mixed.csv", {}, {})
        self.assertEqual(frame["Order_ID"].iloc[0], "0002")
        self.assertTrue(frame["Date"].isna().all())
        self.assertEqual(quality["invalid"], 2)
        result = analyze(frame, mappings, currency_hints=quality["currency_hints"])
        self.assertIsNone(result["metrics"]["revenue"]["value"])
        frame, _, _, _ = clean(data, "mixed.csv", {}, {"day_first": True})
        self.assertEqual(str(frame["Date"].iloc[0].date()), "2025-02-01")

    def test_rejects_malformed_csv_and_missing_headers(self):
        for data in (b"A,B\n1,2,3", b"A,\n1,2", b"A,A\n1,2"):
            with self.assertRaises(DataIssue):
                clean(data, "broken.csv", {}, {})

    def test_other_industries_and_workbook_sheet_selection(self):
        book = Workbook()
        sheet = book.active
        sheet.title = "Inventory"
        sheet.append(["SKU", "Date", "Stock", "Reorder Level"])
        sheet.append(["A", "2025-01-01", 21, 5])
        sheet.append(["A", "2025-02-01", 2, 5])
        sheet.append(["B", "2025-02-01", 20, 3])
        second = book.create_sheet("Staff")
        second.append(["Employee_ID", "Salary", "Department", "Attendance"])
        second.append(["E01", 2000, "Operations", 20])
        second.append(["E02", 2500, "Research", 19])
        file = BytesIO()
        book.save(file)
        frame, _, mappings, quality = clean(file.getvalue(), "operations.xlsx", {}, {})
        result = analyze(frame, mappings)
        self.assertEqual(quality["sheets"], ["Inventory", "Staff"])
        self.assertEqual(result["metrics"]["stock"]["value"], 22)
        self.assertEqual(result["metrics"]["low_stock"]["value"], 1)
        frame, _, mappings, _ = clean(file.getvalue(), "operations.xlsx", {}, {"sheet": "Staff"})
        result = analyze(frame, mappings)
        self.assertEqual(result["metrics"]["employees"]["value"], 2)
        self.assertEqual(result["metrics"]["salary"]["value"], 2250)
        self.assertIsNone(result["metrics"]["revenue"]["value"])


class WorkspaceTests(unittest.TestCase):
    def test_auth_body_limits_and_validation_privacy(self):
        with TestClient(app, headers=ORIGIN) as client:
            value = "x" * (70 * 1024)
            endpoint = "/api/auth/login"
            self.ok(client.post(endpoint, json={"email": "owner@example.com", "password": value}), 413)
            chunks = iter((b'{"email":"owner@example.com","password":"', value.encode(), b'"}'))
            self.ok(client.post(endpoint, content=chunks, headers={"Content-Type": "application/json"}), 413)
            invalid_password = "Private-Input-" * 12
            response = client.post(endpoint, json={"email": "owner@example.com", "password": invalid_password})
            self.ok(response, 422)
            self.assertNotIn(invalid_password, response.text)
    @classmethod
    def setUpClass(cls):
        ini = Path(__file__).resolve().parents[1] / "alembic.ini"
        command.upgrade(Config(str(ini)), "head")
        with SessionLocal() as db:
            db.add(User(email="platform@example.com", name="Admin", password_hash=PASSWORDS.hash(PASSWORD),
                        platform_admin=True, verified=True))
            db.commit()

    @classmethod
    def tearDownClass(cls):
        engine.dispose()

    def ok(self, response, code=200):
        self.assertEqual(response.status_code, code, response.text[:500])
        if not response.content:
            return None
        return response.json() if response.headers.get("content-type", "").startswith("application/json") else response.content

    def link_token(self, email):
        outbox = Path(TEMP.name) / "private" / "outbox"
        files = sorted(outbox.glob("*.txt"), key=lambda file: file.stat().st_mtime_ns, reverse=True)
        text = next(file.read_text(encoding="utf-8") for file in files if file.read_text(encoding="utf-8").startswith(f"To: {email}\n"))
        link = urlsplit(text.strip().splitlines()[-1])
        self.assertEqual(link.query, "")
        return parse_qs(link.fragment)["token"][0]

    def login(self, client, email, password=PASSWORD):
        return client.post("/api/auth/login", json={"email": email, "password": password})

    def register(self, client, admin, name, email):
        import json

        payload = {"name": name, "email": email, "website": "https://example.com", "industry": "Hospital / healthcare",
                   "location": "Chicago", "address": "123 Example Street", "employees": 12, "representative": "Alex Chen",
                   "designation": "Director", "contact": "+15550101010", "password": PASSWORD}
        files = {"file": ("verification.pdf", b"%PDF-1.7\nTest verification document", "application/pdf")}
        self.ok(client.post("/api/auth/register", files=files, data={"payload": json.dumps({**payload, "domain": "https://example.com/path"})}), 422)
        registration = self.ok(client.post("/api/auth/register", files=files, data={"payload": json.dumps(payload)}), 201)
        self.assertIn("local outbox", registration["message"])
        self.ok(self.login(client, email), 403)
        row = next(row for row in self.ok(admin.get("/api/admin/companies")) if row["email"] == email)
        root = f"/api/admin/companies/{row['id']}"
        self.ok(admin.post(root + "/review", json={"status": "approved"}), 409)
        token = self.link_token(email)
        self.ok(client.post("/api/auth/verify", json={"token": token}))
        self.ok(client.post("/api/auth/verify", json={"token": token}), 400)
        self.ok(self.login(client, email), 403)
        document = self.ok(admin.get(root + "/documents"))[0]
        self.assertTrue(self.ok(admin.get(f"/api/admin/documents/{document['id']}")).startswith(b"%PDF"))
        self.ok(admin.post(root + "/review", json={"status": "approved"}))
        self.ok(self.login(client, email))
        company = self.ok(client.get("/api/auth/me"))["company"]
        self.assertEqual(company["profile"]["domain"], "example.com")
        self.assertEqual(company["industry"], "Hospital / healthcare")
        return root

    def test_company_review_upload_reports_and_tenant_boundaries(self):
        with TestClient(app, headers=ORIGIN) as admin, TestClient(app, headers=ORIGIN) as owner, TestClient(app, headers=ORIGIN) as outsider:
            self.ok(self.login(admin, "platform@example.com"))
            root = self.register(owner, admin, "First Company", "first@example.com")
            self.register(outsider, admin, "Second Company", "second@example.com")
            self.ok(admin.get("/api/datasets"), 403)
            self.ok(owner.get("/api/admin/companies"), 403)
            self.ok(owner.post("/api/categories", json={"name": "Finance"}, headers={"Origin": "https://wrong.example"}), 403)
            category = self.ok(owner.post("/api/categories", json={"name": "Finance"}), 201)
            upload = owner.post("/api/datasets/upload", data={"category_id": category["id"]},
                                files={"files": ("sales.csv", csv_data(), "text/csv")})
            version = self.ok(upload, 202)[0]
            version_url = f"/api/versions/{version['id']}"
            dataset = self.ok(owner.get("/api/datasets"))[0]
            owner_snapshot = self.ok(owner.get("/api/workspace"))
            other_snapshot = self.ok(outsider.get("/api/workspace"))
            self.assertEqual(owner_snapshot["datasets"][0]["id"], dataset["id"])
            self.assertEqual(owner_snapshot["categories"][0]["name"], "Finance")
            self.assertTrue(owner_snapshot["notifications"])
            self.assertIn("revenue", owner_snapshot["mappings"])
            self.assertEqual(other_snapshot["datasets"], [])
            self.assertEqual(other_snapshot["categories"], [])
            self.assertEqual(other_snapshot["reports"], [])
            self.assertEqual(dataset["versions"][0]["status"], "ready", dataset["versions"][0]["error"])
            self.assertEqual(dataset["versions"][0]["quality"]["missing"], 1)
            self.assertEqual(self.ok(owner.get(version_url + "/original")), csv_data())
            self.assertEqual(self.ok(outsider.get("/api/datasets")), [])
            self.ok(outsider.get(version_url + "/original"), 404)
            self.ok(outsider.post(version_url + "/analytics", json={}), 404)
            results = self.ok(owner.post(version_url + "/analytics", json={}))
            self.assertEqual(results["metrics"]["revenue"]["value"], 7800)
            self.assertEqual(results["currency"], "INR")
            self.assertEqual(results["metrics"]["profit"]["value"], 3900)
            self.assertEqual(results["metrics"]["margin"]["value"], 50)
            self.assertEqual(results["forecasts"]["revenue"]["status"], "ready")
            filtered = self.ok(owner.post(version_url + "/analytics", json={"start": "2025-11-01", "category": "Core"}))
            self.assertEqual(filtered["metrics"]["revenue"]["value"], 2300)
            self.assertEqual(filtered["forecasts"]["revenue"]["status"], "insufficient")
            remapped = self.ok(owner.post(version_url + "/remap", json={"mappings": {"revenue": None}}), 202)
            remapped_results = self.ok(owner.post(f"/api/versions/{remapped['id']}/analytics", json={}))
            self.assertIsNone(remapped_results["metrics"]["revenue"]["value"])
            request = {"version_id": version["id"], "question": "What is my total revenue?"}
            reply = self.ok(owner.post("/api/chat", json=request))
            self.assertEqual(reply[1]["evidence"]["value"], 7800)
            self.ok(outsider.post("/api/chat", json=request), 404)
            self.ok(outsider.get(f"/api/chat/{version['id']}"), 404)
            for format in ("xlsx", "pdf"):
                report = self.ok(owner.post("/api/reports", json={"version_id": version["id"], "format": format}), 202)
                file = f"/api/reports/{report['id']}/download"
                data = self.ok(owner.get(file))
                self.ok(outsider.get(file), 404)
                if format == "xlsx":
                    workbook = load_workbook(BytesIO(data))
                    self.assertIn("Business KPIs", workbook.sheetnames)
                    self.assertIn("₹", workbook["Business KPIs"]["B2"].number_format)
                else:
                    self.assertTrue(data.startswith(b"%PDF"))
            notice = self.ok(owner.get("/api/notifications"))[0]
            self.ok(outsider.post(f"/api/notifications/{notice['id']}/read"), 404)
            self.ok(owner.post(f"/api/notifications/{notice['id']}/read"), 204)
            self.assertTrue(next(n for n in self.ok(owner.get("/api/notifications")) if n["id"] == notice["id"])["read"])
            self.ok(owner.post("/api/company/members", json={"email": "viewer@example.com", "name": "View User", "role": "viewer"}), 201)
            with TestClient(app, headers=ORIGIN) as viewer:
                self.ok(viewer.post("/api/auth/invite", json={"token": self.link_token("viewer@example.com"), "password": PASSWORD}))
                self.ok(self.login(viewer, "viewer@example.com"))
                self.ok(viewer.post(version_url + "/analytics", json={}))
                self.ok(viewer.get(version_url + "/original"), 403)
                self.ok(viewer.post("/api/chat", json=request), 403)
            self.ok(admin.post(root + "/review", json={"status": "suspended", "note": "Administrative review"}))
            self.ok(owner.get("/api/datasets"), 401)
            self.ok(owner.post("/api/auth/forgot", json={"email": "first@example.com"}))
            self.ok(owner.post("/api/auth/reset", json={"token": self.link_token("first@example.com"), "password": PASSWORD + "1"}))
            self.ok(self.login(owner, "first@example.com"), 401)
            self.ok(admin.post(root + "/review", json={"status": "approved"}))
            self.ok(self.login(owner, "first@example.com", PASSWORD + "1"))
            self.ok(owner.post("/api/auth/logout"), 204)
            self.ok(owner.get("/api/datasets"), 401)


if __name__ == "__main__":
    unittest.main()
