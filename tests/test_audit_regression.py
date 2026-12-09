import http.cookiejar
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER_PY = ROOT / "tools" / "server.py"
STAFF_PASSWORD = "test-staff-password-123"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class AuditRegressionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp_dir = tempfile.TemporaryDirectory(prefix="ibhan_test_")
        cls.data_dir = Path(cls.tmp_dir.name)
        cls.port = free_port()
        cls.base_url = f"http://127.0.0.1:{cls.port}"

        env = os.environ.copy()
        env["HOST"] = "127.0.0.1"
        env["PORT"] = str(cls.port)
        env["IBHAN_DATA_DIR"] = str(cls.data_dir)
        env["IBHAN_STAFF_PASSWORD"] = STAFF_PASSWORD
        env["IBHAN_SESSION_SECRET"] = "test-session-secret-xyz"
        env.pop("SMTP_HOST", None)

        cls.proc = subprocess.Popen(
            [sys.executable, str(SERVER_PY), str(cls.port)],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        no_proxy_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                with no_proxy_opener.open(f"{cls.base_url}/healthz", timeout=1) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                time.sleep(0.15)
        else:
            cls.proc.terminate()
            out, err = cls.proc.communicate(timeout=3)
            cls.tmp_dir.cleanup()
            raise RuntimeError(f"Server failed to start.\nSTDOUT:\n{out}\nSTDERR:\n{err}")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.proc.poll() is None:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
        cls.tmp_dir.cleanup()

    def _request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        headers: dict[str, str] | None = None,
        opener: urllib.request.OpenerDirector | None = None,
    ) -> tuple[int, dict | str]:
        req_headers = dict(headers or {})
        raw = None
        if body is not None:
            raw = json.dumps(body).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(f"{self.base_url}{path}", data=raw, headers=req_headers, method=method)
        send = (opener or urllib.request.build_opener(urllib.request.ProxyHandler({}))).open
        try:
            with send(req, timeout=5) as resp:
                text = resp.read().decode("utf-8", errors="replace")
                try:
                    return resp.status, json.loads(text)
                except Exception:
                    return resp.status, text
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", errors="replace")
            try:
                return exc.code, json.loads(text)
            except Exception:
                return exc.code, text

    def _staff_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {STAFF_PASSWORD}"}

    def test_01_p0_access_controls_and_health(self) -> None:
        st, health = self._request("GET", "/healthz")
        self.assertEqual(st, 200)
        self.assertTrue(health["ok"])
        self.assertEqual(health["db"], "ok")

        # Protected pages and APIs reject unauthenticated callers
        for method, path in (
            ("GET", "/crm.html"),
            ("GET", "/cms.html"),
            ("GET", "/api/crm/leads"),
            ("GET", "/api/crm/analytics"),
            ("GET", "/api/crm/automation"),
            ("GET", "/api/cms/posts?status=draft"),
            ("GET", "/api/cms/posts?status=all"),
            ("POST", "/api/cms/posts"),
            ("PUT", "/api/content"),
            ("POST", "/api/crm/leads/1/convert"),
            ("PATCH", "/api/crm/leads/1"),
        ):
            code, _ = self._request(method, path, body={} if method in ("POST", "PUT", "PATCH") else None)
            self.assertEqual(code, 401, f"Expected 401 for unauthenticated {method} {path}, got {code}")

        # Cookie login / session / logout lifecycle
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(cj))
        bad_code, _ = self._request("POST", "/api/auth/login", {"password": "wrong"}, opener=opener)
        self.assertEqual(bad_code, 401)

        ok_code, ok_data = self._request("POST", "/api/auth/login", {"password": STAFF_PASSWORD}, opener=opener)
        self.assertEqual(ok_code, 200)
        self.assertTrue(ok_data["ok"])

        crm_code, _ = self._request("GET", "/crm.html", opener=opener)
        self.assertEqual(crm_code, 200)
        leads_code, _ = self._request("GET", "/api/crm/leads", opener=opener)
        self.assertEqual(leads_code, 200)

        out_code, _ = self._request("POST", "/api/auth/logout", {}, opener=opener)
        self.assertEqual(out_code, 200)
        after_code, _ = self._request("GET", "/api/crm/leads", opener=opener)
        self.assertEqual(after_code, 401)

    def test_02_p0_draft_posts_hidden_from_public(self) -> None:
        code, created = self._request(
            "POST",
            "/api/cms/posts",
            {"title": "Secret Draft Guide", "status": "draft", "excerpt": "Internal"},
            headers=self._staff_headers(),
        )
        self.assertEqual(code, 201)
        slug = created["post"]["slug"]
        pid = created["post"]["id"]

        pub_code, pub_list = self._request("GET", "/api/cms/posts?status=published")
        self.assertEqual(pub_code, 200)
        self.assertFalse(any(p["slug"] == slug for p in pub_list["posts"]))

        get_draft_code, _ = self._request("GET", f"/api/cms/posts/{slug}")
        self.assertEqual(get_draft_code, 404)

        del_code, _ = self._request("DELETE", f"/api/cms/posts/{pid}", headers=self._staff_headers())
        self.assertEqual(del_code, 200)

    def test_03_p1_local_email_spooled_not_sent_and_no_auto_advance(self) -> None:
        code, res = self._request(
            "POST",
            "/api/enquiries",
            {
                "name": "Ananya Roy",
                "email": "ananya@example.com",
                "phone": "9830098300",
                "project_location": "Joka",
                "brief": "3 BHK interior design",
                "utm_source": "google",
                "utm_medium": "organic",
            },
        )
        self.assertEqual(code, 201)
        self.assertEqual(res["stage"], "New", "Lead must NOT auto-advance to Contacted when SMTP is disabled")
        self.assertEqual(res["lead_score"], 75)
        self.assertEqual(res["source_channel"], "Search")

        _, auto = self._request("GET", "/api/crm/automation", headers=self._staff_headers())
        self.assertEqual(auto["stats"]["emails_sent"], 0)
        self.assertGreaterEqual(auto["stats"]["emails_spooled"], 1)
        qid = res["welcome_email_id"]
        q_item = next(q for q in auto["email_queue"] if q["id"] == qid)
        self.assertEqual(q_item["status"], "spooled")

    def test_04_p1_idempotency_optimistic_concurrency_and_reopen(self) -> None:
        sub_id = "sub-idemp-001"
        payload = {
            "submission_id": sub_id,
            "name": "Rohan Das",
            "phone": "9831122334",
            "project_location": "Joka",
            "brief": "3 BHK home interior",
            "utm_source": "google",
            "utm_medium": "cpc",
        }
        c1, r1 = self._request("POST", "/api/enquiries", payload)
        self.assertEqual(c1, 201)
        self.assertFalse(r1["duplicate_prevented"])
        self.assertEqual(r1["lead_score"], 55)
        self.assertEqual(r1["priority"], "Warm")
        lead_id = r1["lead_id"]

        c2, r2 = self._request("POST", "/api/enquiries", payload)
        self.assertEqual(c2, 200)
        self.assertTrue(r2["duplicate_prevented"])
        self.assertEqual(r2["lead_id"], lead_id)

        # First convert succeeds
        cv1, cv1_data = self._request(
            "POST",
            f"/api/crm/leads/{lead_id}/convert",
            {"expected_stage": "New", "target_stage": "Contacted"},
            headers=self._staff_headers(),
        )
        self.assertEqual(cv1, 200)
        self.assertEqual(cv1_data["stage"], "Contacted")

        # Retrying the same convert with stale expected_stage returns 409 Conflict
        cv2, _ = self._request(
            "POST",
            f"/api/crm/leads/{lead_id}/convert",
            {"expected_stage": "New", "target_stage": "Contacted"},
            headers=self._staff_headers(),
        )
        self.assertEqual(cv2, 409)

        # Move to Consultation then Lost, then reopen to Contacted
        self._request(
            "POST",
            f"/api/crm/leads/{lead_id}/convert",
            {"expected_stage": "Contacted", "target_stage": "Consultation"},
            headers=self._staff_headers(),
        )
        p_lost, lost_data = self._request(
            "PATCH",
            f"/api/crm/leads/{lead_id}",
            {"expected_stage": "Consultation", "stage": "Lost"},
            headers=self._staff_headers(),
        )
        self.assertEqual(p_lost, 200)
        self.assertEqual(lost_data["lead"]["auto_followup_paused"], 1)

        p_reopen, reopen_data = self._request(
            "PATCH",
            f"/api/crm/leads/{lead_id}",
            {"expected_stage": "Lost", "stage": "Contacted"},
            headers=self._staff_headers(),
        )
        self.assertEqual(p_reopen, 200)
        self.assertEqual(reopen_data["lead"]["auto_followup_paused"], 0)
        self.assertTrue(bool(reopen_data["lead"]["next_followup_date"]))

    def test_05_p1_attribution_and_funnel_consistency(self) -> None:
        # Paid Facebook enquiry must classify as Facebook, not Instagram
        c_fb, r_fb = self._request(
            "POST",
            "/api/enquiries",
            {
                "name": "Meera Nair",
                "phone": "9832233445",
                "project_location": "Behala",
                "brief": "Modular kitchen",
                "utm_source": "facebook",
                "utm_medium": "cpc",
                "utm_campaign": "winter_kitchen",
            },
        )
        self.assertEqual(c_fb, 201)
        self.assertEqual(r_fb["source_channel"], "Facebook")

        # Newsletter with Google organic UTM classifies as Search
        c_nl, _ = self._request(
            "POST",
            "/api/newsletter",
            {
                "email": "reader@example.com",
                "source_page": "/blog.html",
                "utm_source": "google",
                "utm_medium": "organic",
                "utm_campaign": "blog_seo",
            },
        )
        self.assertEqual(c_nl, 201)

        conn = sqlite3.connect(self.data_dir / "crm.sqlite3")
        try:
            row = conn.execute(
                "SELECT source_channel, meta_json FROM funnel_events WHERE event_type='newsletter_subscribe' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            self.assertEqual(row[0], "Search")
            self.assertEqual(json.loads(row[1]).get("utm_campaign"), "blog_seo")
        finally:
            conn.close()

        # Funnel totals and by_source must agree even when a Consultation lead is moved to Lost
        _, analytics = self._request("GET", "/api/crm/analytics", headers=self._staff_headers())
        search_bucket = next(b for b in analytics["by_source"] if b["source"] == "Search")
        total_cons = sum(b["consultations"] for b in analytics["by_source"])
        self.assertEqual(analytics["totals"]["consultations_booked"], total_cons)
        self.assertGreaterEqual(search_bucket["consultations"], 1)

    def test_06_p1_validation_and_deal_value(self) -> None:
        bad_code, bad_data = self._request(
            "POST",
            "/api/enquiries",
            {
                "name": "Test Invalid",
                "email": "not-an-email",
                "project_location": "Behala",
                "brief": "2 BHK",
                "budget_range": "-50000",
                "target_start_date": "not-a-date",
            },
        )
        self.assertEqual(bad_code, 400)
        self.assertFalse(bad_data["saved"])
        self.assertIn("email", bad_data["field_errors"])
        self.assertIn("budget_range", bad_data["field_errors"])
        self.assertIn("target_start_date", bad_data["field_errors"])

        # Negative deal_value on PATCH must return 400, not 200
        _, leads_res = self._request("GET", "/api/crm/leads", headers=self._staff_headers())
        lead_id = leads_res["leads"][0]["id"]
        neg_code, _ = self._request(
            "PATCH",
            f"/api/crm/leads/{lead_id}",
            {"deal_value": -100},
            headers=self._staff_headers(),
        )
        self.assertEqual(neg_code, 400)

        bad_date_code, _ = self._request(
            "PATCH",
            f"/api/crm/leads/{lead_id}",
            {"next_followup_date": "31-12-2026"},
            headers=self._staff_headers(),
        )
        self.assertEqual(bad_date_code, 400)

    def test_07_p2_contact_identity_preserved(self) -> None:
        c1, r1 = self._request(
            "POST",
            "/api/enquiries",
            {
                "name": "First Person",
                "phone": "9839900001",
                "project_location": "Behala",
                "brief": "2 BHK wardrobe",
            },
        )
        self.assertEqual(c1, 201)
        c2, r2 = self._request(
            "POST",
            "/api/enquiries",
            {
                "name": "Second Person",
                "phone": "9839900001",
                "project_location": "Joka",
                "brief": "3 BHK kitchen",
            },
        )
        self.assertEqual(c2, 201)
        _, leads = self._request("GET", "/api/crm/leads", headers=self._staff_headers())
        by_id = {l["id"]: l for l in leads["leads"]}
        self.assertEqual(by_id[r1["lead_id"]]["contact_name"], "First Person")
        self.assertEqual(by_id[r2["lead_id"]]["contact_name"], "Second Person")

    def test_08_p1_cms_empty_published_no_stale_fallback(self) -> None:
        _, all_posts = self._request("GET", "/api/cms/posts?status=all", headers=self._staff_headers())
        for p in all_posts["posts"]:
            self._request("DELETE", f"/api/cms/posts/{p['id']}", headers=self._staff_headers())

        pub_code, pub_res = self._request("GET", "/api/cms/posts?status=published")
        self.assertEqual(pub_code, 200)
        self.assertEqual(pub_res["posts"], [])

        cnt_code, cnt_res = self._request("GET", "/api/content")
        self.assertEqual(cnt_code, 200)
        self.assertEqual(cnt_res["blog"], [])

    def test_09_p1_smtp_error_marks_failed_and_retryable(self) -> None:
        # Start a short-lived server with SMTP_HOST pointing to an unreachable port
        closed_port = free_port()
        port2 = free_port()
        with tempfile.TemporaryDirectory(prefix="ibhan_smtp_") as td:
            env = os.environ.copy()
            env["HOST"] = "127.0.0.1"
            env["PORT"] = str(port2)
            env["IBHAN_DATA_DIR"] = td
            env["IBHAN_STAFF_PASSWORD"] = STAFF_PASSWORD
            env["IBHAN_SESSION_SECRET"] = "test-session-secret-smtp"
            env["SMTP_HOST"] = "127.0.0.1"
            env["SMTP_PORT"] = str(closed_port)
            proc2 = subprocess.Popen(
                [sys.executable, str(SERVER_PY), str(port2)],
                cwd=str(ROOT),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                for _ in range(40):
                    try:
                        with opener.open(f"http://127.0.0.1:{port2}/healthz", timeout=1) as r:
                            if r.status == 200:
                                break
                    except Exception:
                        time.sleep(0.15)
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port2}/api/enquiries",
                    data=json.dumps(
                        {
                            "name": "Smtp Fail Lead",
                            "email": "fail@example.com",
                            "project_location": "Behala",
                            "brief": "2 BHK kitchen",
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(req, timeout=5) as r:
                    res = json.loads(r.read().decode("utf-8"))
                self.assertEqual(res["stage"], "New")
                req_auto = urllib.request.Request(
                    f"http://127.0.0.1:{port2}/api/crm/automation",
                    headers={"Authorization": f"Bearer {STAFF_PASSWORD}"},
                )
                with opener.open(req_auto, timeout=5) as r:
                    auto = json.loads(r.read().decode("utf-8"))
                self.assertEqual(auto["stats"]["emails_sent"], 0)
                self.assertEqual(auto["stats"]["emails_failed"], 1)
                self.assertEqual(auto["email_queue"][0]["status"], "failed")
                self.assertTrue(bool(auto["email_queue"][0]["error_msg"]))
            finally:
                proc2.terminate()
                proc2.wait(timeout=5)
                if proc2.stdout:
                    proc2.stdout.close()
                if proc2.stderr:
                    proc2.stderr.close()

    def test_10_monthly_newsletter_cms_and_automation(self) -> None:
        # Unauthenticated access to newsletter CMS must be blocked
        unauth_code, _ = self._request("GET", "/api/cms/newsletters")
        self.assertEqual(unauth_code, 401)

        # Subscribe two readers
        self._request("POST", "/api/newsletter", {"email": "digest1@example.com", "source_page": "/"})
        self._request("POST", "/api/newsletter", {"email": "digest2@example.com", "source_page": "/blog.html"})

        # Unsubscribe digest2 via token
        conn = sqlite3.connect(self.data_dir / "crm.sqlite3")
        try:
            tok = conn.execute(
                "SELECT unsubscribe_token FROM newsletter_subscribers WHERE email = 'digest2@example.com'"
            ).fetchone()[0]
        finally:
            conn.close()
        unsub_code, _ = self._request("POST", "/api/newsletter/unsubscribe", {"token": tok})
        self.assertEqual(unsub_code, 200)

        # Auto-draft monthly issue
        ad_code, ad_res = self._request(
            "POST",
            "/api/cms/newsletters/auto-draft",
            {"issue_month": "2026-12"},
            headers=self._staff_headers(),
        )
        self.assertEqual(ad_code, 201)
        cid = ad_res["campaign"]["id"]
        self.assertEqual(ad_res["campaign"]["status"], "draft")

        # Preview HTML
        prev_code, prev_res = self._request(
            "POST",
            f"/api/cms/newsletters/{cid}/preview",
            {},
            headers=self._staff_headers(),
        )
        self.assertEqual(prev_code, 200)
        self.assertIn("2026-12", prev_res["html"])

        # Schedule for past UTC time and run automation cycle
        upd_code, upd_res = self._request(
            "PUT",
            f"/api/cms/newsletters/{cid}",
            {"status": "scheduled", "scheduled_for": "2026-01-01T00:00:00+00:00"},
            headers=self._staff_headers(),
        )
        self.assertEqual(upd_code, 200)
        self.assertEqual(upd_res["campaign"]["status"], "scheduled")

        run_code, run_res = self._request(
            "POST",
            "/api/crm/automation/run",
            {"force_due": False},
            headers=self._staff_headers(),
        )
        self.assertEqual(run_code, 200)
        self.assertGreaterEqual(run_res["newsletters_processed"], 1)

        # Verify campaign was processed only for active subscribers (not digest2)
        list_code, list_res = self._request("GET", "/api/cms/newsletters", headers=self._staff_headers())
        self.assertEqual(list_code, 200)
        camp = next(c for c in list_res["campaigns"] if c["id"] == cid)
        self.assertEqual(camp["status"], "spooled")
        self.assertGreaterEqual(camp["spooled_count"], 1)

        conn = sqlite3.connect(self.data_dir / "crm.sqlite3")
        try:
            q_recips = [
                r[0]
                for r in conn.execute(
                    "SELECT recipient_email FROM email_queue WHERE template_key = ?",
                    (f"newsletter_campaign:{cid}",),
                ).fetchall()
            ]
        finally:
            conn.close()
        self.assertIn("digest1@example.com", q_recips)
        self.assertNotIn("digest2@example.com", q_recips)

    def test_11_security_layer_hardening(self) -> None:
        # 1. Case/path normalization & hidden data blocking
        for path in ("/CRM.HTML", "/./cms.html", "/cms/", "/staff-login"):
            code, _ = self._request("GET", path)
            self.assertEqual(code, 401, f"Expected 401 for {path}, got {code}")
        data_code, _ = self._request("GET", "/data/content.json")
        self.assertEqual(data_code, 404)

        # 2. Security headers on responses
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"{self.base_url}/", timeout=5) as r:
            hdrs = {k.lower(): v for k, v in r.headers.items()}
            self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
            self.assertEqual(hdrs.get("x-frame-options"), "SAMEORIGIN")
            self.assertIn("strict-origin", hdrs.get("referrer-policy", ""))

        # 3. Upload magic-byte check rejects disguised HTML as .png
        import base64
        bad_b64 = base64.b64encode(b"<html><script>alert(1)</script></html>").decode("ascii")
        bad_up_code, _ = self._request(
            "POST",
            "/api/cms/upload",
            {"filename": "evil.png", "data_base64": bad_b64},
            headers=self._staff_headers(),
        )
        self.assertEqual(bad_up_code, 400)

        # 4. Cookie CSRF Origin check blocks cross-origin mutations
        cj = http.cookiejar.CookieJar()
        cookie_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(cj))
        login_c, _ = self._request("POST", "/api/auth/login", {"password": STAFF_PASSWORD}, opener=cookie_opener)
        self.assertEqual(login_c, 200)
        csrf_code, _ = self._request(
            "POST",
            "/api/cms/posts",
            {"title": "CSRF Test", "status": "draft"},
            headers={"Origin": "https://evil.example"},
            opener=cookie_opener,
        )
        self.assertEqual(csrf_code, 403)

        # 5. Brute-force login rate limiting (use distinct X-Forwarded-For IP so other tests aren't affected)
        for _ in range(8):
            c, _ = self._request(
                "POST",
                "/api/auth/login",
                {"password": "bad-password"},
                headers={"X-Forwarded-For": "203.0.113.99"},
            )
            self.assertEqual(c, 401)
        rl_code, _ = self._request(
            "POST",
            "/api/auth/login",
            {"password": "bad-password"},
            headers={"X-Forwarded-For": "203.0.113.99"},
        )
        self.assertEqual(rl_code, 429)

    def test_12_reaudit_fixes_uploads_newsletter_and_restart(self) -> None:
        import base64

        # 1. Valid PNG and MP4 uploads succeed and are served
        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
        mp4_bytes = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
        up_png_c, up_png = self._request(
            "POST",
            "/api/cms/upload",
            {"filename": "sample.png", "data_base64": base64.b64encode(png_bytes).decode("ascii")},
            headers=self._staff_headers(),
        )
        self.assertEqual(up_png_c, 201)
        self.assertTrue(up_png["url"].startswith("/assets/uploads/"))

        up_mp4_c, up_mp4 = self._request(
            "POST",
            "/api/cms/upload",
            {"filename": "clip.mp4", "data_base64": base64.b64encode(mp4_bytes).decode("ascii")},
            headers=self._staff_headers(),
        )
        self.assertEqual(up_mp4_c, 201)
        self.assertEqual(up_mp4["media_type"], "video")

        # 2. Auto-draft twice for same month reuses existing issue
        c1, r1 = self._request("POST", "/api/cms/newsletters/auto-draft", {"issue_month": "2027-01"}, headers=self._staff_headers())
        self.assertEqual(c1, 201)
        c2, r2 = self._request("POST", "/api/cms/newsletters/auto-draft", {"issue_month": "2027-01"}, headers=self._staff_headers())
        self.assertEqual(c2, 200)
        self.assertTrue(r2["reused"])
        self.assertEqual(r1["campaign"]["id"], r2["campaign"]["id"])
        cid = r1["campaign"]["id"]

        # 3. Invalid schedule date rejected with 400
        bad_sched_c, _ = self._request(
            "PUT",
            f"/api/cms/newsletters/{cid}",
            {"status": "scheduled", "scheduled_for": "bad date"},
            headers=self._staff_headers(),
        )
        self.assertEqual(bad_sched_c, 400)

        # 4. Draft blog post included in featured_post_ids is omitted in preview
        _, d_post = self._request(
            "POST",
            "/api/cms/posts",
            {"title": "Unpublished Draft Post", "status": "draft"},
            headers=self._staff_headers(),
        )
        draft_pid = d_post["post"]["id"]
        self._request(
            "PUT",
            f"/api/cms/newsletters/{cid}",
            {"featured_post_ids": [draft_pid]},
            headers=self._staff_headers(),
        )
        prev_c, prev_r = self._request("POST", f"/api/cms/newsletters/{cid}/preview", {}, headers=self._staff_headers())
        self.assertEqual(prev_c, 200)
        self.assertIn(draft_pid, prev_r["omitted_post_ids"])
        self.assertNotIn("Unpublished Draft Post", prev_r["html"])

        # 5. Unsubscribe requires POST confirmation (GET does not unsubscribe)
        self._request("POST", "/api/newsletter", {"email": "optout@example.com", "source_page": "/"})
        conn = sqlite3.connect(self.data_dir / "crm.sqlite3")
        try:
            tok = conn.execute("SELECT unsubscribe_token FROM newsletter_subscribers WHERE email = 'optout@example.com'").fetchone()[0]
        finally:
            conn.close()
        get_u_c, _ = self._request("GET", f"/api/newsletter/unsubscribe?token={tok}")
        self.assertEqual(get_u_c, 200)
        conn = sqlite3.connect(self.data_dir / "crm.sqlite3")
        try:
            st_after_get = conn.execute("SELECT status FROM newsletter_subscribers WHERE email = 'optout@example.com'").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(st_after_get, "active")

        post_u_c, _ = self._request("POST", "/api/newsletter/unsubscribe", {"token": tok})
        self.assertEqual(post_u_c, 200)
        conn = sqlite3.connect(self.data_dir / "crm.sqlite3")
        try:
            st_after_post = conn.execute("SELECT status FROM newsletter_subscribers WHERE email = 'optout@example.com'").fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(st_after_post, "unsubscribed")

        # 6. Legacy convert without expected_stage returns 400
        _, lead_r = self._request(
            "POST",
            "/api/enquiries",
            {"name": "Stage Guard Lead", "phone": "9830077777", "project_location": "Behala", "brief": "2 BHK"},
        )
        no_exp_c, _ = self._request(
            "POST",
            f"/api/crm/leads/{lead_r['lead_id']}/convert",
            {},
            headers=self._staff_headers(),
        )
        self.assertEqual(no_exp_c, 400)

    def test_13_deleted_cms_stays_empty_after_restart(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ibhan_restart_") as td:
            env = os.environ.copy()
            env["HOST"] = "127.0.0.1"
            env["IBHAN_DATA_DIR"] = td
            env["IBHAN_STAFF_PASSWORD"] = STAFF_PASSWORD
            env["IBHAN_SESSION_SECRET"] = "test-session-secret-restart"
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def start_srv(port: int) -> subprocess.Popen:
                e = {**env, "PORT": str(port)}
                p = subprocess.Popen(
                    [sys.executable, str(SERVER_PY), str(port)],
                    cwd=str(ROOT),
                    env=e,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                for _ in range(40):
                    try:
                        with opener.open(f"http://127.0.0.1:{port}/healthz", timeout=1) as r:
                            if r.status == 200:
                                return p
                    except Exception:
                        time.sleep(0.15)
                p.terminate()
                raise RuntimeError("Server did not start")

            p1 = free_port()
            proc1 = start_srv(p1)
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{p1}/api/cms/posts?status=all",
                    headers={"Authorization": f"Bearer {STAFF_PASSWORD}"},
                )
                with opener.open(req, timeout=5) as r:
                    posts = json.loads(r.read().decode("utf-8"))["posts"]
                for post in posts:
                    d_req = urllib.request.Request(
                        f"http://127.0.0.1:{p1}/api/cms/posts/{post['id']}",
                        headers={"Authorization": f"Bearer {STAFF_PASSWORD}"},
                        method="DELETE",
                    )
                    with opener.open(d_req, timeout=5):
                        pass
            finally:
                proc1.terminate()
                proc1.wait(timeout=5)
                if proc1.stdout:
                    proc1.stdout.close()
                if proc1.stderr:
                    proc1.stderr.close()

            p2 = free_port()
            proc2 = start_srv(p2)
            try:
                with opener.open(f"http://127.0.0.1:{p2}/api/cms/posts?status=published", timeout=5) as r:
                    posts_after = json.loads(r.read().decode("utf-8"))["posts"]
                self.assertEqual(posts_after, [])
            finally:
                proc2.terminate()
                proc2.wait(timeout=5)
                if proc2.stdout:
                    proc2.stdout.close()
                if proc2.stderr:
                    proc2.stderr.close()

    def test_14_appointment_booking_fields(self) -> None:
        code, res = self._request(
            "POST",
            "/api/enquiries",
            {
                "name": "Appointment Client",
                "phone": "9830011223",
                "project_location": "Joka",
                "brief": "3 BHK consultation booking",
                "appointment_date": "2026-12-20",
                "appointment_slot": "04:00 PM – 05:00 PM",
            },
        )
        self.assertEqual(code, 201)
        self.assertEqual(res.get("appointment_date"), "2026-12-20")
        self.assertEqual(res.get("appointment_slot"), "04:00 PM – 05:00 PM")

        _, leads = self._request("GET", "/api/crm/leads", headers=self._staff_headers())
        by_id = {l["id"]: l for l in leads["leads"]}
        lead = by_id[res["lead_id"]]
        self.assertEqual(lead.get("appointment_date"), "2026-12-20")
        self.assertEqual(lead.get("appointment_slot"), "04:00 PM – 05:00 PM")

        bad_code, _ = self._request(
            "POST",
            "/api/enquiries",
            {
                "name": "Bad Date Client",
                "phone": "9830011224",
                "project_location": "Behala",
                "brief": "2 BHK consultation",
                "appointment_date": "20-12-2026",
            },
        )
        self.assertEqual(bad_code, 400)

    def test_15_blog_ssr_canonical_404_and_unique_galleries(self) -> None:
        create_code, created = self._request(
            "POST",
            "/api/cms/posts",
            {
                "slug": "3bhk-interior-cost-guide",
                "title": "What affects the cost of a 3-BHK interior in Kolkata?",
                "subtitle": "Compare 3-BHK estimates by floor plan, scope, and materials.",
                "excerpt": "Compare 3-BHK interior estimates with non-binding ballparks.",
                "category": "Budget & Planning",
                "status": "published",
                "blocks": [
                    {
                        "type": "callout",
                        "title": "Pricing Disclaimer · Subjective & Project-Specific",
                        "body": "All rupee ranges in this guide are wide, non-binding illustrative ballparks.",
                    }
                ],
            },
            headers=self._staff_headers(),
        )
        self.assertIn(create_code, (200, 201))
        slug = created["post"]["slug"]

        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"{self.base_url}/blog.html?post={slug}", timeout=5) as r:
            self.assertEqual(r.status, 200)
            html_body = r.read().decode("utf-8")
        self.assertIn(
            f'<link rel="canonical" href="https://ibhaninteriors.com/blog.html?post={slug}"',
            html_body,
        )
        self.assertIn("<title>What affects the cost of a 3-BHK interior in Kolkata? | Ibhan Interiors</title>", html_body)
        self.assertIn('"@type": "Article"', html_body)
        self.assertIn("Pricing Disclaimer", html_body)
        self.assertIn("Dipuraj Thapa", html_body)

        try:
            opener.open(f"{self.base_url}/blog.html?post=nonexistent-slug-xyz", timeout=5)
            self.fail("Expected 404 for unknown blog slug")
        except urllib.error.HTTPError as err:
            self.assertEqual(err.code, 404)
            err.close()

        svc_code, svc_data = self._request("GET", "/api/services")
        self.assertEqual(svc_code, 200)
        services = svc_data.get("services", [])
        self.assertEqual(len(services), 6)
        all_srcs = [item["src"] for s in services for item in s.get("gallery", [])]
        self.assertEqual(len(all_srcs), len(set(all_srcs)), "Duplicate gallery image paths detected")

    def test_16_caching_gzip_304_range_and_page_load_times(self) -> None:
        import gzip as gz_mod

        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        # 1. Versioned CSS & JS: gzip + 1-year immutable Cache-Control + ETag + 304 Not Modified
        css_req = urllib.request.Request(
            f"{self.base_url}/css/styles.css?v=20261208m",
            headers={"Accept-Encoding": "gzip"},
        )
        with opener.open(css_req, timeout=5) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.headers.get("Content-Encoding"), "gzip")
            self.assertIn("max-age=31536000", r.headers.get("Cache-Control", ""))
            self.assertIn("immutable", r.headers.get("Cache-Control", ""))
            css_etag = r.headers.get("ETag")
            self.assertTrue(bool(css_etag))
            gz_bytes = r.read()
        raw_css = gz_mod.decompress(gz_bytes)
        self.assertLess(len(gz_bytes), len(raw_css) * 0.35)

        cond_req = urllib.request.Request(
            f"{self.base_url}/css/styles.css?v=20261208m",
            headers={"If-None-Match": css_etag, "Accept-Encoding": "gzip"},
        )
        try:
            opener.open(cond_req, timeout=5)
            self.fail("Expected 304 Not Modified for matching ETag")
        except urllib.error.HTTPError as err:
            self.assertEqual(err.code, 304)
            self.assertEqual(len(err.read()), 0)
            err.close()

        # 2. Binary WebP frame: immutable cache + HTTP 206 Partial Content byte-range support
        range_req = urllib.request.Request(
            f"{self.base_url}/frames/desktop/frame_0001.webp?v=20261208m",
            headers={"Range": "bytes=0-511"},
        )
        with opener.open(range_req, timeout=5) as r:
            self.assertEqual(r.status, 206)
            self.assertIn("bytes 0-511/", r.headers.get("Content-Range", ""))
            self.assertEqual(len(r.read()), 512)

        # 3. Staff pages & staff APIs must remain strictly Cache-Control: no-store
        for staff_path in ("/cms.html", "/crm.html", "/api/crm/leads"):
            s_req = urllib.request.Request(
                f"{self.base_url}{staff_path}",
                headers={"Authorization": f"Bearer {STAFF_PASSWORD}", "Accept-Encoding": "gzip"},
            )
            with opener.open(s_req, timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(r.headers.get("Cache-Control"), "no-store")

        # 4. Load-time & gzip verification across all client-facing and non-client-facing pages
        all_pages = [
            ("/", False),
            ("/about.html", False),
            ("/services.html", False),
            ("/services/full-home-interiors.html", False),
            ("/services/modular-kitchens.html", False),
            ("/services/wardrobes-storage.html", False),
            ("/services/false-ceiling-lighting.html", False),
            ("/services/home-renovation.html", False),
            ("/services/living-balcony-pooja.html", False),
            ("/portfolio/joka-3bhk-concept.html", False),
            ("/blog.html", False),
            ("/privacy.html", False),
            ("/terms.html", False),
            ("/cms.html", True),
            ("/crm.html", True),
        ]
        for path, needs_auth in all_pages:
            hdrs = {"Accept-Encoding": "gzip"}
            if needs_auth:
                hdrs["Authorization"] = f"Bearer {STAFF_PASSWORD}"
            t0 = time.perf_counter()
            req = urllib.request.Request(f"{self.base_url}{path}", headers=hdrs)
            with opener.open(req, timeout=5) as r:
                body = r.read()
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                self.assertEqual(r.status, 200)
                self.assertEqual(r.headers.get("Content-Encoding"), "gzip")
                self.assertGreater(len(body), 100)
                self.assertLess(elapsed_ms, 500.0, f"Slow page response on {path}: {elapsed_ms:.1f}ms")


    def test_17_partner_referral_redirect_and_address(self) -> None:
        # Old developer-named concept URL redirects permanently to the neutral one.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None

        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        try:
            opener.open(f"{self.base_url}/portfolio/godrej-se7en-joka-3bhk.html", timeout=5)
            self.fail("expected a redirect")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 301)
            self.assertEqual(exc.headers.get("Location"), "/portfolio/joka-3bhk-concept.html")

        # Partner page is served and kept out of search results.
        status, html = self._request("GET", "/partners/se7en.html")
        self.assertEqual(status, 200)
        self.assertIn("partnerReferralForm", html)
        self.assertIn("noindex", html)

        # A partner referral lands in the CRM as builder outreach.
        status, data = self._request(
            "POST",
            "/api/enquiries",
            {
                "name": "Referred Buyer",
                "phone": "+91 98300 11223",
                "audience_tag": "Builder",
                "project_location": "Joka · Tower 3",
                "brief": "Partner referral: Full-home interiors. Buyer consent confirmed.",
                "submission_id": "partner-ref-test-1",
                "landing_page": "/partners/se7en.html",
                "cta_source": "partner_referral_form",
                "utm_source": "builder-partner",
                "utm_medium": "referral",
            },
        )
        self.assertIn(status, (200, 201))
        self.assertTrue(data.get("saved"))

        # Public pages carry the Joka address and no old address or Lake Gardens.
        for path in ("/", "/about.html", "/js/common.js", "/js/site-config.js"):
            status, text = self._request("GET", path)
            self.assertEqual(status, 200)
            self.assertNotIn("Lake Gardens", text, path)
            self.assertNotIn("Studio 3B", text, path)
            self.assertNotIn("700045", text, path)

if __name__ == "__main__":
    unittest.main()
