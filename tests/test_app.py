"""Automated tests for Capital backend: Auth, ETL, Post-Write Analytics, and REST API."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import tempfile
import time
import unittest
import zipfile
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from backend.config import Settings
from backend.db.local_store import LocalDocumentStore
from backend.main import create_app
from backend.services.analytics_engine import AnalyticsEngine
from backend.services.spreadsheet_importer import import_xlsx_bytes, import_xlsx_file
from scripts.migrate_to_multiuser import migrate_legacy_root_to_workspace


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

    def request(
        self,
        method: str,
        url: str,
        json_body=None,
        extra_headers: dict[str, str] | None = None,
        send_csrf_header: bool = True,
    ) -> _SimpleResponse:
        return asyncio.run(
            self._async_request(method, url, json_body, extra_headers, send_csrf_header)
        )

    async def _async_request(
        self,
        method: str,
        url: str,
        json_body=None,
        extra_headers: dict[str, str] | None = None,
        send_csrf_header: bool = True,
    ) -> _SimpleResponse:
        parsed = urlsplit(url)
        body = b""
        headers: list[tuple[bytes, bytes]] = [(b"host", b"testserver")]
        if send_csrf_header:
            headers.append((b"x-requested-with", b"fetch"))
        if extra_headers:
            for hk, hv in extra_headers.items():
                headers.append((hk.lower().encode("ascii"), hv.encode("ascii")))
        if json_body is not None:
            body = json.dumps(json_body, allow_nan=True).encode("utf-8")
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
        done = asyncio.Event()

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            await done.wait()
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
                if not message.get("more_body", False):
                    done.set()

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
            access_mode="allowlist",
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
        self.assertIn("__session", self.client.cookies)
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

        self._login_dev()
        ws = self.client.get("/api/workspace").json()["workspace"]
        scoped_store = self.store.for_workspace(ws["id"])
        summary = import_xlsx_file(
            SCRATCH_XLSX,
            store=scoped_store,
            analytics=AnalyticsEngine(scoped_store, birth_year=1984),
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
        yr_sum = bundle["yearly_series"]["summary"]
        self.assertEqual(yr_sum["latest_year"], 2025)
        self.assertAlmostEqual(yr_sum["latest_capital"], 855881.0, places=2)
        self.assertEqual(yr_sum["next_forecast_year"], 2026)

    def test_independent_yearly_crud_and_analytics(self) -> None:
        self._login_dev()

        # Create 2024 and 2025 annual records independently
        r24 = self.client.put(
            "/api/yearly/2024",
            json={"year": 2024, "capital": 500000.0, "notes": "Fechamento 2024"},
        )
        self.assertEqual(r24.status_code, 200)
        self.assertEqual(r24.json()["analytics_run"]["trigger_event"], "yearly_record_created")

        r25 = self.client.put(
            "/api/yearly/2025",
            json={"year": 2025, "capital": 600000.0, "notes": "Meta superada"},
        )
        self.assertEqual(r25.status_code, 200)

        # List with search & range filters
        filtered = self.client.get("/api/yearly?search=Meta").json()
        self.assertEqual(filtered["count"], 1)
        self.assertEqual(filtered["items"][0]["year"], 2025)

        # Verify yearly analytics materialized automatically (+20% YoY)
        yr_analytics = self.client.get("/api/analytics/yearly").json()
        self.assertEqual(yr_analytics["summary"]["latest_year"], 2025)
        self.assertAlmostEqual(yr_analytics["summary"]["yoy_diff"], 100000.0)
        self.assertAlmostEqual(yr_analytics["summary"]["yoy_pct"], 0.2)

        # Update 2025 annual record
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

        # Delete 2025 annual record -> latest_year reverts to 2024
        dl = self.client.delete("/api/yearly/2025")
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.json()["analytics_run"]["trigger_event"], "yearly_record_deleted")
        self.assertEqual(
            self.client.get("/api/analytics/yearly").json()["summary"]["latest_year"],
            2024,
        )

    def test_production_hardening_and_security_headers(self) -> None:
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        hdrs = {k.decode("latin1").lower(): v.decode("latin1") for k, v in health.raw_headers}
        self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
        self.assertEqual(hdrs.get("x-frame-options"), "DENY")
        self.assertEqual(hdrs.get("cross-origin-opener-policy"), "same-origin-allow-popups")

        # Unsafe Cloud Run configuration must fail fast
        unsafe_cfg = Settings(
            db_backend="local",
            local_data_dir=Path(self.tmpdir.name),
            is_cloud_run=True,
            dev_auth_bypass=True,
            google_client_id="client-id",
            cookie_secure=True,
            session_secret="a" * 40,
        )
        with self.assertRaises(RuntimeError):
            create_app(cfg=unsafe_cfg, store=self.store)

        # Missing short session secret in Cloud Run must fail fast
        short_secret_cfg = Settings(
            db_backend="local",
            local_data_dir=Path(self.tmpdir.name),
            is_cloud_run=True,
            dev_auth_bypass=False,
            google_client_id="client-id",
            cookie_secure=True,
            session_secret="short",
        )
        with self.assertRaises(RuntimeError):
            create_app(cfg=short_secret_cfg, store=self.store)

        # Valid Cloud Run config disables docs, hides dev email & sets HSTS
        prod_cfg = Settings(
            db_backend="local",
            local_data_dir=Path(self.tmpdir.name),
            is_cloud_run=True,
            enable_api_docs=False,
            access_mode="open",
            dev_auth_bypass=False,
            google_client_id="client-id.apps.googleusercontent.com",
            allowed_emails=[],
            cookie_secure=True,
            session_secret="x" * 48,
        )
        prod_app = create_app(cfg=prod_cfg, store=self.store)
        prod_client = _AsgiClient(prod_app)
        prod_health = prod_client.get("/api/health")
        prod_hdrs = {k.decode("latin1").lower(): v.decode("latin1") for k, v in prod_health.raw_headers}
        self.assertIn("strict-transport-security", prod_hdrs)
        self.assertEqual(prod_hdrs.get("cache-control"), "private, no-store")
        self.assertIn("content-security-policy", prod_hdrs)
        self.assertNotIn("unsafe-eval", prod_hdrs["content-security-policy"])
        self.assertEqual(prod_health.json(), {"status": "ok"})
        self.assertEqual(prod_client.get("/openapi.json").status_code, 200)  # SPA fallback serves index.html, not OpenAPI JSON
        self.assertNotIn("openapi", prod_client.get("/openapi.json").text[:60].lower())
        self.assertEqual(prod_client.post("/api/auth/dev-login", json={}).status_code, 403)
        auth_cfg = prod_client.get("/api/auth/config").json()
        self.assertEqual(auth_cfg["default_dev_email"], "")
        self.assertEqual(auth_cfg["access_mode"], "open")
        self.assertIsNone(auth_cfg["database"])
        self.assertIsNone(auth_cfg["gcp_project"])

        # Public legal pages and favicon work without auth
        privacy = prod_client.get("/privacy")
        self.assertEqual(privacy.status_code, 200)
        self.assertIn("Política de Privacidade", privacy.text)
        terms = prod_client.get("/terms")
        self.assertEqual(terms.status_code, 200)
        self.assertIn("Termos de Uso", terms.text)
        fav = prod_client.get("/favicon.ico")
        self.assertEqual(fav.status_code, 200)
        self.assertTrue(fav.content.startswith(b"\x89PNG"))

    def test_multiuser_open_mode_strict_isolation(self) -> None:
        open_cfg = Settings(
            db_backend="local",
            local_data_dir=Path(self.tmpdir.name),
            access_mode="open",
            google_client_id="open-client.apps.googleusercontent.com",
            allowed_emails=[],
            session_secret="multiuser-secret-key-with-at-least-32-chars",
            dev_auth_bypass=False,
            cookie_secure=False,
        )
        open_store = LocalDocumentStore(Path(self.tmpdir.name) / "open_db")
        open_app = create_app(cfg=open_cfg, store=open_store)

        priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwks = {"k1": _pub_jwk(priv, "k1")}
        now = int(time.time())

        alice_jwt = _build_signed_rs256_jwt(
            priv,
            {
                "iss": "https://accounts.google.com",
                "aud": open_cfg.google_client_id,
                "exp": now + 3600,
                "sub": "google-sub-alice-001",
                "email": "alice@example.com",
                "email_verified": True,
                "name": "Alice Silva",
            },
            kid="k1",
        )
        bob_jwt = _build_signed_rs256_jwt(
            priv,
            {
                "iss": "https://accounts.google.com",
                "aud": open_cfg.google_client_id,
                "exp": now + 3600,
                "sub": "google-sub-bob-002",
                "email": "bob@example.com",
                "email_verified": True,
                "name": "Bob Souza",
            },
            kid="k1",
        )

        alice = _AsgiClient(open_app)
        bob = _AsgiClient(open_app)

        with patch.object(open_app.state.auth, "_fetch_google_jwks", return_value=jwks):
            ra = alice.post("/api/auth/google", json={"credential": alice_jwt})
            rb = bob.post("/api/auth/google", json={"credential": bob_jwt})
            self.assertEqual(ra.status_code, 200)
            self.assertEqual(rb.status_code, 200)

        ws_a = ra.json()["workspace"]
        ws_b = rb.json()["workspace"]
        self.assertNotEqual(ws_a["id"], ws_b["id"])
        self.assertIsNone(ws_a["birth_year"])
        self.assertIsNone(ws_b["birth_year"])

        # Alice creates account, monthly snapshot (50k) and yearly record (2025: 50k)
        acct_a = alice.post(
            "/api/accounts",
            json={"institution": "Nubank", "account_type": "Reserva", "category": "Caixa & Liquidez"},
        ).json()["account"]["id"]
        alice.put("/api/snapshots/2026-01", json={"month": "2026-01", "entries": {acct_a: 50000.0}})
        alice.put("/api/yearly/2025", json={"year": 2025, "capital": 50000.0})

        # Bob creates account, monthly snapshot (12k) and yearly record (2025: 12k)
        acct_b = bob.post(
            "/api/accounts",
            json={"institution": "Itaú", "account_type": "CC", "category": "Caixa & Liquidez"},
        ).json()["account"]["id"]
        bob.put("/api/snapshots/2026-01", json={"month": "2026-01", "entries": {acct_b: 12000.0}})
        bob.put("/api/yearly/2025", json={"year": 2025, "capital": 12000.0})

        # Verify strict isolation on overview, accounts, CSV, JSON, and cross-tenant mutations
        ov_a = alice.get("/api/analytics/overview").json()
        ov_b = bob.get("/api/analytics/overview").json()
        self.assertAlmostEqual(ov_a["current_net_worth"], 50000.0)
        self.assertAlmostEqual(ov_b["current_net_worth"], 12000.0)
        # Adaptive milestones for 12k should include 25k (not 500k+)
        self.assertEqual(ov_b["milestones"][0]["target"], 25000)

        self.assertEqual(len(alice.get("/api/accounts").json()["items"]), 1)
        self.assertEqual(len(bob.get("/api/accounts").json()["items"]), 1)
        self.assertEqual(bob.delete(f"/api/accounts/{acct_a}").status_code, 404)
        self.assertNotIn("Nubank", bob.get("/api/data/export/csv").text)
        self.assertNotIn("Itaú", alice.get("/api/data/export/csv").text)

        # Updating Alice's birth_year recomputes only Alice's age
        upd = alice.patch("/api/workspace", json={"name": "Patrimônio Alice", "birth_year": 1990})
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["workspace"]["name"], "Patrimônio Alice")
        yr_a = alice.get("/api/analytics/yearly").json()["items"]
        yr_b = bob.get("/api/analytics/yearly").json()["items"]
        self.assertEqual(yr_a[0]["age"], 35)
        self.assertIsNone(yr_b[0]["age"])

    def test_legacy_migration_and_workspace_adoption(self) -> None:
        mig_store = LocalDocumentStore(Path(self.tmpdir.name) / "mig_db")
        # Seed legacy single-tenant root collections
        mig_store.set_doc(
            "accounts",
            "nubank_cc",
            {"id": "nubank_cc", "institution": "Nubank", "account_type": "CC", "label": "Nubank — CC", "category": "Caixa & Liquidez", "is_active": True},
        )
        mig_store.set_doc(
            "monthly_snapshots",
            "2026-12",
            {"id": "2026-12", "month": "2026-12", "entries": {"nubank_cc": 99999.0}, "total": 99999.0},
        )
        mig_store.set_doc(
            "yearly_history",
            "2025",
            {"id": "2025", "year": 2025, "capital": 80000.0},
        )

        res = migrate_legacy_root_to_workspace(
            mig_store,
            workspace_id="ws_vinicius_capital",
            owner_email="viniciusmayer@gmail.com",
            workspace_name="Eleonor & Vinicius",
            birth_year=1984,
            cleanup_legacy=False,
        )
        self.assertEqual(res["copied_counts"]["accounts"], 1)
        self.assertEqual(res["copied_counts"]["monthly_snapshots"], 1)
        self.assertEqual(res["copied_counts"]["yearly_history"], 1)
        # Legacy root docs preserved when cleanup_legacy=False
        self.assertEqual(len(mig_store.list_docs("accounts")), 1)

        # Now user logs in via Google RS256 with a fresh Google sub -> automatically adopts migrated workspace!
        cfg = Settings(
            db_backend="local",
            local_data_dir=Path(self.tmpdir.name) / "mig_db",
            access_mode="open",
            google_client_id="mig-client.apps.googleusercontent.com",
            session_secret="migration-test-secret-with-more-than-32-chars",
            dev_auth_bypass=False,
            cookie_secure=False,
        )
        app = create_app(cfg=cfg, store=mig_store)
        client = _AsgiClient(app)

        priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwks = {"k2": _pub_jwk(priv, "k2")}
        jwt_tok = _build_signed_rs256_jwt(
            priv,
            {
                "iss": "https://accounts.google.com",
                "aud": cfg.google_client_id,
                "exp": int(time.time()) + 3600,
                "sub": "real-google-sub-vinicius",
                "email": "viniciusmayer@gmail.com",
                "email_verified": True,
                "name": "Eleonor Vinicius",
            },
            kid="k2",
        )
        with patch.object(app.state.auth, "_fetch_google_jwks", return_value=jwks):
            login = client.post("/api/auth/google", json={"credential": jwt_tok})
            self.assertEqual(login.status_code, 200)
            self.assertEqual(login.json()["workspace"]["id"], "ws_vinicius_capital")

        ov = client.get("/api/analytics/overview").json()
        self.assertAlmostEqual(ov["current_net_worth"], 99999.0)
        yr = client.get("/api/analytics/yearly").json()["items"]
        self.assertEqual(yr[0]["age"], 41)  # 2025 - 1984

    def test_security_controls_csrf_csv_zipbomb_jwt_and_ratelimit(self) -> None:
        self._login_dev()

        # 1. CSRF checks: missing X-Requested-With on cookie-authenticated POST -> 403
        no_xrw = self.client.request(
            "POST",
            "/api/accounts",
            json_body={"institution": "TestBank", "category": "Outros"},
            send_csrf_header=False,
        )
        self.assertEqual(no_xrw.status_code, 403)

        # Cross-site Sec-Fetch-Site -> 403
        cross_site = self.client.request(
            "POST",
            "/api/accounts",
            json_body={"institution": "TestBank", "category": "Outros"},
            extra_headers={"Sec-Fetch-Site": "cross-site"},
        )
        self.assertEqual(cross_site.status_code, 403)

        # Mismatched Origin -> 403
        bad_origin = self.client.request(
            "POST",
            "/api/accounts",
            json_body={"institution": "TestBank", "category": "Outros"},
            extra_headers={"Origin": "https://evil.example.com"},
        )
        self.assertEqual(bad_origin.status_code, 403)

        # Matching Firebase Hosting X-Forwarded-Host -> 201
        ok_proxy = self.client.request(
            "POST",
            "/api/accounts",
            json_body={"institution": "=CMD|' /C calc'!A0", "account_type": "+1+1", "category": "Outros"},
            extra_headers={
                "Origin": "https://capital.eleonorvinicius.com",
                "X-Forwarded-Host": "capital.eleonorvinicius.com",
            },
        )
        self.assertEqual(ok_proxy.status_code, 201)

        # 2. CSV Formula Injection neutralization
        csv_text = self.client.get("/api/data/export/csv").text
        self.assertIn("'=CMD|' /C calc'!A0", csv_text)
        self.assertIn("'+1+1", csv_text)

        # 3. Finite float validation rejects NaN/Infinity
        bad_nan = self.client.put(
            "/api/yearly/2025",
            json={"year": 2025, "capital": float("nan")},
        )
        self.assertEqual(bad_nan.status_code, 422)

        # 4. Session JWT header alg verification rejects alg=none
        tampered_tok = (
            _b64url(b'{"alg":"none","typ":"JWT"}')
            + "."
            + _b64url(b'{"sub":"viniciusmayer@gmail.com","exp":9999999999}')
            + "."
            + _b64url(b"fake")
        )
        self.assertIsNone(self.app.state.auth.verify_session_token(tampered_tok))

        # 5. XLSX parser rejects XML DOCTYPE and Zip Bomb decompression
        doctype_buf = io.BytesIO()
        with zipfile.ZipFile(doctype_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("xl/workbook.xml", '<!DOCTYPE foo [<!ENTITY x "y">]><workbook/>')
            zf.writestr("xl/_rels/workbook.xml.rels", "<Relationships/>")
        with self.assertRaises(ValueError):
            import_xlsx_bytes(doctype_buf.getvalue(), self.store, AnalyticsEngine(self.store))

        bomb_buf = io.BytesIO()
        with zipfile.ZipFile(bomb_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("xl/workbook.xml", "A" * (11 * 1024 * 1024))
            zf.writestr("xl/_rels/workbook.xml.rels", "<Relationships/>")
        with self.assertRaises(ValueError):
            import_xlsx_bytes(bomb_buf.getvalue(), self.store, AnalyticsEngine(self.store))

        # 6. Rate limiting on /api/analytics/recompute (> 10/min -> 429)
        for _ in range(10):
            r = self.client.post("/api/analytics/recompute")
            self.assertEqual(r.status_code, 200)
        r_limited = self.client.post("/api/analytics/recompute")
        self.assertEqual(r_limited.status_code, 429)

        # 7. O(1) workspace_owners index populated on login
        owners_docs = self.store.list_docs("workspace_owners")
        self.assertEqual(len(owners_docs), 1)
        self.assertEqual(owners_docs[0]["email"], "viniciusmayer@gmail.com")


if __name__ == "__main__":
    unittest.main()
