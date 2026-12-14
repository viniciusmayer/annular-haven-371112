"""Automated tests for Capital backend: Auth, ETL, Post-Write Analytics, and REST API."""

from __future__ import annotations

import asyncio
import base64
import json
import tempfile
import time
import unittest
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from backend.config import Settings
from backend.db.local_store import LocalDocumentStore
from backend.main import create_app
from backend.services.spreadsheet_importer import import_xlsx_file


SCRATCH_XLSX = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "d2cc6a5c-482c-4e2f-9455-413c26f5b286/scratch/EleonorVinicius-Capital.xlsx"
)


class _SimpleResponse:
    def __init__(self, status_code: int, headers: list[tuple[bytes, bytes]], body: bytes) -> None:
        self.status_code = status_code
        self.raw_headers = headers
        self.content = body
        self.text = body.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.text)


class _AsgiClient:
    """Zero-dependency ASGI test client with cookie persistence."""

    def __init__(self, app) -> None:
        self.app = app
        self.cookies: dict[str, str] = {}

    def request(self, method: str, url: str, json_body=None) -> _SimpleResponse:
        return asyncio.run(self._async_request(method, url, json_body))

    async def _async_request(self, method: str, url: str, json_body=None) -> _SimpleResponse:
        parsed = urlsplit(url)
        body = b""
        headers: list[tuple[bytes, bytes]] = [(b"host", b"testserver")]
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            headers.append((b"content-type", b"application/json"))
            headers.append((b"content-length", str(len(body)).encode("ascii")))
        if self.cookies:
            cookie_hdr = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            headers.append((b"cookie", cookie_hdr.encode("ascii")))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": parsed.path,
            "raw_path": parsed.path.encode("ascii"),
            "query_string": parsed.query.encode("ascii"),
            "headers": headers,
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }

        sent = False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        status_code = 500
        resp_headers: list[tuple[bytes, bytes]] = []
        chunks: list[bytes] = []

        async def send(message):
            nonlocal status_code, resp_headers
            if message["type"] == "http.response.start":
                status_code = message["status"]
                resp_headers = list(message.get("headers", []))
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        await self.app(scope, receive, send)

        for k, v in resp_headers:
            if k.lower() == b"set-cookie":
                sc = SimpleCookie()
                sc.load(v.decode("latin1"))
                for name, morsel in sc.items():
                    if morsel["max-age"] == "0" or morsel.value == "":
                        self.cookies.pop(name, None)
                    else:
                        self.cookies[name] = morsel.value

        return _SimpleResponse(status_code, resp_headers, b"".join(chunks))

    def get(self, url: str) -> _SimpleResponse:
        return self.request("GET", url)

    def post(self, url: str, json=None) -> _SimpleResponse:
        return self.request("POST", url, json)

    def put(self, url: str, json=None) -> _SimpleResponse:
        return self.request("PUT", url, json)

    def patch(self, url: str, json=None) -> _SimpleResponse:
        return self.request("PATCH", url, json)

    def delete(self, url: str) -> _SimpleResponse:
        return self.request("DELETE", url)


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _build_signed_rs256_jwt(private_key, claims: dict, kid: str = "test-kid") -> str:
    header = {"alg": "RS256", "typ": "JWT", "kid": kid}
    h = _b64url(json.dumps(header, separators=(",", ":")).encode())
    p = _b64url(json.dumps(claims, separators=(",", ":")).encode())
    sig = private_key.sign(f"{h}.{p}".encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
    return f"{h}.{p}.{_b64url(sig)}"


def _pub_jwk(private_key, kid: str = "test-kid") -> dict:
    nums = private_key.public_key().public_numbers()
    n_bytes = nums.n.to_bytes((nums.n.bit_length() + 7) // 8, "big")
    e_bytes = nums.e.to_bytes((nums.e.bit_length() + 7) // 8, "big")
    return {"kid": kid, "kty": "RSA", "alg": "RS256", "n": _b64url(n_bytes), "e": _b64url(e_bytes)}


class CapitalAppTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.cfg = Settings(
            db_backend="local",
            local_data_dir=Path(self.tmpdir.name),
            google_client_id="test-google-client-id.apps.googleusercontent.com",
            allowed_emails=["viniciusmayer@gmail.com"],
            session_secret="super-secret-test-key-with-more-than-32-chars",
            dev_auth_bypass=True,
            cookie_secure=False,
        )
        self.store = LocalDocumentStore(Path(self.tmpdir.name))
        self.app = create_app(cfg=self.cfg, store=self.store)
        self.client = _AsgiClient(self.app)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _login_dev(self) -> None:
        resp = self.client.post(
            "/api/auth/dev-login",
            json={"email": "viniciusmayer@gmail.com", "name": "Eleonor Vinicius"},
        )
        self.assertEqual(resp.status_code, 200)

    def test_auth_protection_and_allowlist(self) -> None:
        self.assertEqual(self.client.get("/api/analytics/overview").status_code, 401)

        bad = self.client.post("/api/auth/dev-login", json={"email": "intruder@example.com"})
        self.assertEqual(bad.status_code, 403)

        self._login_dev()
        me = self.client.get("/api/auth/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["user"]["email"], "viniciusmayer@gmail.com")

    def test_google_id_token_rs256_verification(self) -> None:
        priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwks = {"test-kid": _pub_jwk(priv, "test-kid")}
        now = int(time.time())

        valid_token = _build_signed_rs256_jwt(
            priv,
            {
                "iss": "https://accounts.google.com",
                "aud": self.cfg.google_client_id,
                "exp": now + 3600,
                "email": "viniciusmayer@gmail.com",
                "email_verified": True,
                "name": "Vinicius Mayer",
            },
        )
        with patch.object(self.app.state.auth, "_fetch_google_jwks", return_value=jwks):
            resp = self.client.post("/api/auth/google", json={"credential": valid_token})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["user"]["auth_provider"], "google")

        forbidden_token = _build_signed_rs256_jwt(
            priv,
            {
                "iss": "https://accounts.google.com",
                "aud": self.cfg.google_client_id,
                "exp": now + 3600,
                "email": "someoneelse@gmail.com",
                "email_verified": True,
                "name": "Other User",
            },
        )
        with patch.object(self.app.state.auth, "_fetch_google_jwks", return_value=jwks):
            resp2 = self.client.post("/api/auth/google", json={"credential": forbidden_token})
            self.assertEqual(resp2.status_code, 403)

    def test_post_write_analytics_trigger_on_crud(self) -> None:
        self._login_dev()

        r1 = self.client.post(
            "/api/accounts",
            json={
                "institution": "Nubank",
                "account_type": "Caixinhas",
                "category": "Caixa & Liquidez",
                "is_liquid": True,
            },
        )
        self.assertEqual(r1.status_code, 201)
        acct_liq = r1.json()["account"]["id"]
        self.assertEqual(r1.json()["analytics_run"]["trigger_event"], "account_created")

        r2 = self.client.post(
            "/api/accounts",
            json={
                "institution": "BTG Pactual",
                "account_type": "Ações",
                "category": "Renda Variável",
            },
        )
        self.assertEqual(r2.status_code, 201)
        acct_eq = r2.json()["account"]["id"]

        s1 = self.client.put(
            "/api/snapshots/2026-01",
            json={"month": "2026-01", "entries": {acct_liq: 10000.0, acct_eq: 20000.0}},
        )
        self.assertEqual(s1.status_code, 200)
        self.assertEqual(s1.json()["analytics_run"]["trigger_event"], "snapshot_created")

        s2 = self.client.put(
            "/api/snapshots/2026-02",
            json={"month": "2026-02", "entries": {acct_liq: 11000.0, acct_eq: 22000.0}},
        )
        self.assertEqual(s2.status_code, 200)
        self.assertEqual(s2.json()["analytics_run"]["trigger_event"], "snapshot_created")

        ov = self.client.get("/api/analytics/overview").json()
        self.assertAlmostEqual(ov["current_net_worth"], 33000.0)
        self.assertAlmostEqual(ov["mom_diff"], 3000.0)
        self.assertAlmostEqual(ov["mom_pct"], 0.1)
        self.assertAlmostEqual(ov["cash_liquidity"], 11000.0)

        p = self.client.patch(
            "/api/snapshots/2026-02/entry",
            json={"account_id": acct_liq, "value": 15000.0},
        )
        self.assertEqual(p.status_code, 200)
        self.assertEqual(p.json()["analytics_run"]["trigger_event"], "balance_patched")

        ov2 = self.client.get("/api/analytics/overview").json()
        self.assertAlmostEqual(ov2["current_net_worth"], 37000.0)
        self.assertAlmostEqual(ov2["mom_diff"], 7000.0)

        meta = self.client.get("/api/analytics/pipeline").json()
        events = [r["trigger_event"] for r in meta["recent_runs"]]
        self.assertIn("balance_patched", events)
        self.assertIn("snapshot_created", events)
        self.assertIn("account_created", events)

    def test_xlsx_etl_import_real_spreadsheet(self) -> None:
        if not SCRATCH_XLSX.is_file():
            self.skipTest("Spreadsheet fixture not present")

        summary = import_xlsx_file(
            SCRATCH_XLSX,
            store=self.store,
            analytics=self.app.state.analytics,
            actor="unittest",
            replace_existing=True,
        )
        self.assertEqual(summary["months_imported"], 74)
        self.assertEqual(summary["first_month"], "2020-04")
        self.assertEqual(summary["latest_month"], "2026-12")
        self.assertEqual(summary["yearly_records_imported"], 16)

        self._login_dev()
        bundle = self.client.get("/api/analytics/bundle").json()
        self.assertAlmostEqual(bundle["overview"]["current_net_worth"], 968511.6, places=2)
        self.assertAlmostEqual(bundle["overview"]["peak_value"], 1036727.53, places=2)
        self.assertEqual(bundle["overview"]["peak_month"], "2026-05")

        csv_resp = self.client.get("/api/data/export/csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("2026-12", csv_resp.text)

        json_resp = self.client.get("/api/data/export/json")
        self.assertEqual(json_resp.status_code, 200)
        self.assertEqual(len(json_resp.json()["monthly_snapshots"]), 74)

        # Verify Monthly and Annual concepts remain independent (2025 yearly = 855881, Dec 2026 monthly = 968511.6)
        self.assertEqual(summary["owner_email"], "viniciusmayer@gmail.com")
        self.assertIsNotNone(self.app.state.users.get_user("viniciusmayer@gmail.com"))
        yr_sum = bundle["yearly_series"]["summary"]
        self.assertEqual(yr_sum["latest_year"], 2025)
        self.assertAlmostEqual(yr_sum["latest_capital"], 855881.0, places=2)
        self.assertEqual(yr_sum["next_forecast_year"], 2026)

    def test_independent_yearly_crud_and_analytics(self) -> None:
        self._login_dev()

        r24 = self.client.put(
            "/api/yearly/2024",
            json={"year": 2024, "capital": 500000.0, "notes": "Fechamento 2024"},
        )
        self.assertEqual(r24.status_code, 200)
        self.assertEqual(r24.json()["record"]["owner_email"], "viniciusmayer@gmail.com")
        self.assertEqual(r24.json()["analytics_run"]["trigger_event"], "yearly_record_created")

        r25 = self.client.put(
            "/api/yearly/2025",
            json={"year": 2025, "capital": 600000.0, "notes": "Meta superada"},
        )
        self.assertEqual(r25.status_code, 200)

        filtered = self.client.get("/api/yearly?search=Meta").json()
        self.assertEqual(filtered["count"], 1)
        self.assertEqual(filtered["items"][0]["year"], 2025)

        yr_analytics = self.client.get("/api/analytics/yearly").json()
        self.assertEqual(yr_analytics["summary"]["latest_year"], 2025)
        self.assertAlmostEqual(yr_analytics["summary"]["yoy_diff"], 100000.0)
        self.assertAlmostEqual(yr_analytics["summary"]["yoy_pct"], 0.2)

        upd = self.client.put(
            "/api/yearly/2025",
            json={"year": 2025, "capital": 650000.0, "notes": "Revisado"},
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["analytics_run"]["trigger_event"], "yearly_record_updated")
        self.assertAlmostEqual(
            self.client.get("/api/analytics/yearly").json()["summary"]["latest_capital"],
            650000.0,
        )

        dl = self.client.delete("/api/yearly/2025")
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.json()["analytics_run"]["trigger_event"], "yearly_record_deleted")
        self.assertEqual(
            self.client.get("/api/analytics/yearly").json()["summary"]["latest_year"],
            2024,
        )

    def test_auto_user_creation_and_multi_user_isolation(self) -> None:
        # Use open configuration (allowed_emails=[]) so any new Google/dev user is auto-created
        open_dir = tempfile.TemporaryDirectory()
        self.addCleanup(open_dir.cleanup)
        open_cfg = Settings(
            db_backend="local",
            local_data_dir=Path(open_dir.name),
            google_client_id="test-google-client-id.apps.googleusercontent.com",
            allowed_emails=[],
            session_secret="super-secret-test-key-with-more-than-32-chars",
            dev_auth_bypass=True,
            cookie_secure=False,
        )
        open_store = LocalDocumentStore(Path(open_dir.name))
        open_app = create_app(cfg=open_cfg, store=open_store)

        client_a = _AsgiClient(open_app)
        client_b = _AsgiClient(open_app)

        # User A does not exist yet -> auto-created on first login
        self.assertIsNone(open_app.state.users.get_user("viniciusmayer@gmail.com"))
        login_a1 = client_a.post(
            "/api/auth/dev-login",
            json={"email": "viniciusmayer@gmail.com", "name": "Eleonor Vinicius"},
        )
        self.assertEqual(login_a1.status_code, 200)
        self.assertTrue(login_a1.json()["user_created"])
        self.assertIsNotNone(open_app.state.users.get_user("viniciusmayer@gmail.com"))

        # Subsequent login for User A -> existing user (user_created=False)
        login_a2 = client_a.post(
            "/api/auth/dev-login",
            json={"email": "viniciusmayer@gmail.com"},
        )
        self.assertEqual(login_a2.status_code, 200)
        self.assertFalse(login_a2.json()["user_created"])

        # User A creates an account, monthly snapshot, and annual entry
        acct_a = client_a.post(
            "/api/accounts",
            json={"institution": "Itaú", "account_type": "CC", "category": "Caixa & Liquidez"},
        ).json()["account"]
        self.assertEqual(acct_a["owner_email"], "viniciusmayer@gmail.com")
        client_a.put(
            "/api/snapshots/2026-12",
            json={"month": "2026-12", "entries": {acct_a["id"]: 50000.0}},
        )
        client_a.put("/api/yearly/2025", json={"year": 2025, "capital": 800000.0})

        # User B logs in for the first time -> auto-created with completely isolated empty portfolio
        login_b = client_b.post(
            "/api/auth/dev-login",
            json={"email": "maria@gmail.com", "name": "Maria Silva"},
        )
        self.assertEqual(login_b.status_code, 200)
        self.assertTrue(login_b.json()["user_created"])

        # User B MUST NOT see User A's accounts, snapshots, yearly entries, or analytics
        self.assertEqual(len(client_b.get("/api/accounts").json()["items"]), 0)
        self.assertEqual(client_b.get("/api/snapshots").json()["count"], 0)
        self.assertEqual(client_b.get("/api/yearly").json()["count"], 0)
        ov_b = client_b.get("/api/analytics/overview").json()
        self.assertEqual(ov_b["current_net_worth"], 0.0)
        self.assertEqual(ov_b["total_months"], 0)

        # User B creates her own account with the SAME institution/type and SAME month/year!
        acct_b = client_b.post(
            "/api/accounts",
            json={"institution": "Itaú", "account_type": "CC", "category": "Caixa & Liquidez"},
        ).json()["account"]
        self.assertEqual(acct_b["owner_email"], "maria@gmail.com")
        client_b.put(
            "/api/snapshots/2026-12",
            json={"month": "2026-12", "entries": {acct_b["id"]: 12345.0}},
        )
        client_b.put("/api/yearly/2025", json={"year": 2025, "capital": 100000.0})

        # Verify zero collision: User A still sees 50,000 / 800,000; User B sees 12,345 / 100,000
        self.assertAlmostEqual(
            client_a.get("/api/analytics/overview").json()["current_net_worth"], 50000.0
        )
        self.assertAlmostEqual(
            client_a.get("/api/analytics/yearly").json()["summary"]["latest_capital"], 800000.0
        )
        self.assertAlmostEqual(
            client_b.get("/api/analytics/overview").json()["current_net_worth"], 12345.0
        )
        self.assertAlmostEqual(
            client_b.get("/api/analytics/yearly").json()["summary"]["latest_capital"], 100000.0
        )

        # User B deleting her 2025 record must not affect User A's 2025 record
        self.assertEqual(client_b.delete("/api/yearly/2025").status_code, 200)
        self.assertEqual(client_b.get("/api/yearly").json()["count"], 0)
        self.assertEqual(client_a.get("/api/yearly").json()["count"], 1)


if __name__ == "__main__":
    unittest.main()
