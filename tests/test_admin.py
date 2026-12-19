import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import admin, tools

app = FastAPI()
app.include_router(admin.router)

GOOD = ("admin", "open-sesame-123")


def next_working_day():
    """Visits are only possible Monday to Friday, so test data must not use a weekend."""
    day = date.today() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day.isoformat()


class AdminTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patcher in (mock.patch.object(tools, "DB_FILE", Path(folder.name) / "test.db"),
                        mock.patch.dict(os.environ, {"ADMIN_PASSWORD": GOOD[1]})):
            patcher.start()
            self.addCleanup(patcher.stop)
        tools.init_db()
        inquiry = tools.save_inquiry("Yash Thakur", "8017053367", "BCA")
        booked = tools.book_visit(inquiry["inquiry_id"], next_working_day(), "11:00")
        assert booked["ok"], booked          # the test data itself must be valid
        tools.request_callback("Asha Roy", "9830012345", "fees")
        self.client = TestClient(app)

    def test_no_password_means_no_access(self):
        for auth in (None, ("admin", "wrong"), ("someone", GOOD[1])):
            with self.subTest(auth=auth):
                response = self.client.get("/api/admin/data", auth=auth)
                self.assertEqual(response.status_code, 401)
                self.assertNotIn("www-authenticate", response.headers)       # the browser's own password box must not appear
        page = self.client.get("/admin", follow_redirects=False)
        self.assertEqual((page.status_code, page.headers["location"]), (303, "/admin/login"))

    def test_admin_is_switched_off_when_no_password_is_configured(self):
        with mock.patch.dict(os.environ, {"ADMIN_PASSWORD": ""}):
            self.assertEqual(self.client.get("/api/admin/data", auth=GOOD).status_code, 503)

    def test_the_data_has_all_three_lists_newest_first(self):
        data = self.client.get("/api/admin/data", auth=GOOD).json()
        self.assertEqual(data["inquiries"][0]["name"], "Yash Thakur")
        self.assertEqual(data["visits"][0]["visit_time"], "11:00")
        self.assertEqual(data["callbacks"][0]["reason"], "fees")
        self.assertEqual(data["callbacks"][0]["status"], "pending")

    def test_the_summary_is_read_aloud_with_the_server_voice_and_needs_the_password(self):
        async def fake_mp3(text): return b"ID3-fake-mp3"
        stub = mock.MagicMock(); stub.fetch_mp3 = fake_mp3; stub.split_sentences = lambda text: [text]
        admin.SPEECH_CACHE.clear()
        with mock.patch.dict(sys.modules, {"app.voice": stub}):
            self.assertEqual(self.client.post("/api/admin/speak", json={"text": "Good morning."}).status_code, 401)
            ok = self.client.post("/api/admin/speak", json={"text": "Good morning."}, auth=GOOD)
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.headers["content-type"], "audio/mpeg")
            self.assertEqual(ok.content, b"ID3-fake-mp3")
            for bad in ("", "x" * 1600):
                self.assertEqual(self.client.post("/api/admin/speak", json={"text": bad}, auth=GOOD).status_code, 400)

    def test_when_the_voice_fails_the_page_is_told_so_it_can_use_the_browser_voice(self):
        async def broken(text): raise RuntimeError("no internet")
        stub = mock.MagicMock(); stub.fetch_mp3 = broken; stub.split_sentences = lambda text: [text]
        admin.SPEECH_CACHE.clear()
        with mock.patch.dict(sys.modules, {"app.voice": stub}):
            self.assertEqual(self.client.post("/api/admin/speak", json={"text": "Hello"}, auth=GOOD).status_code, 502)

    def test_a_summary_of_several_sentences_is_joined_and_remembered(self):
        asked = []
        async def fake_mp3(text):
            asked.append(text); return b"[" + text.encode() + b"]"
        stub = mock.MagicMock(); stub.fetch_mp3 = fake_mp3
        stub.split_sentences = lambda text: [p.strip() for p in text.split(".") if p.strip()]
        admin.SPEECH_CACHE.clear()
        with mock.patch.dict(sys.modules, {"app.voice": stub}):
            first = self.client.post("/api/admin/speak", json={"text": "One. Two. Three."}, auth=GOOD)
            again = self.client.post("/api/admin/speak", json={"text": "One. Two. Three."}, auth=GOOD)
        self.assertEqual(first.content, b"[One][Two][Three]")
        self.assertEqual(again.content, first.content)
        self.assertEqual(len(asked), 3)            # the second request came from memory

    def test_call_notes_are_listed_and_the_full_conversation_opens_on_demand(self):
        from app import summary
        history = [{"role": "user", "parts": [{"text": "Tell me about BCA"}]}, {"role": "model", "parts": [{"text": "It is three years."}]}]
        with mock.patch.object(summary, "ask_for_notes", return_value=("Asked about BCA.", "No follow-up needed.")):
            call_id = summary.save_summary(__import__("datetime").datetime.now(), 42, history, "Hello.")
        data = self.client.get("/api/admin/data", auth=GOOD).json()
        self.assertEqual(data["calls"][0]["summary"], "Asked about BCA.")
        self.assertEqual(data["calls"][0]["conclusion"], "No follow-up needed.")
        self.assertNotIn("transcript", data["calls"][0])
        full = self.client.get(f"/api/admin/calls/{call_id}", auth=GOOD).json()["transcript"]
        self.assertEqual(full[1], {"who": "Caller", "text": "Tell me about BCA"})
        self.assertEqual(self.client.get("/api/admin/calls/999", auth=GOOD).status_code, 404)
        self.assertEqual(self.client.get(f"/api/admin/calls/{call_id}").status_code, 401)

    def test_the_calls_list_exists_even_before_any_call_was_recorded(self):
        self.assertEqual(self.client.get("/api/admin/data", auth=GOOD).json()["calls"], [])

    def test_a_callback_can_be_marked_done(self):
        response = self.client.post("/api/admin/callbacks/1/status", json={"status": "done"}, auth=GOOD)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/admin/data", auth=GOOD).json()["callbacks"][0]["status"], "done")

    def test_a_visit_can_be_cancelled(self):
        self.client.post("/api/admin/visits/1/status", json={"status": "cancelled"}, auth=GOOD)
        self.assertEqual(self.client.get("/api/admin/data", auth=GOOD).json()["visits"][0]["status"], "cancelled")

    def test_bad_requests_are_refused(self):
        post = lambda path, status: self.client.post(path, json={"status": status}, auth=GOOD).status_code
        self.assertEqual(post("/api/admin/callbacks/1/status", "banana"), 422)
        self.assertEqual(post("/api/admin/callbacks/99/status", "done"), 404)
        self.assertEqual(post("/api/admin/inquiries/1/status", "done"), 404)
        self.assertEqual(post("/api/admin/callbacks;DROP/1/status", "done"), 404)
        self.assertEqual(self.client.post("/api/admin/callbacks/1/status", json={"status": "done"}).status_code, 401)

    def test_page_is_served_after_signing_in(self):
        self.client.post("/api/admin/login", json={"username": GOOD[0], "password": GOOD[1]})
        response = self.client.get("/admin", follow_redirects=False)
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])

    def test_the_page_needs_the_sign_in_cookie_even_if_the_browser_remembers_an_old_password(self):
        response = self.client.get("/admin", auth=GOOD, follow_redirects=False)       # the old password-box login alone is not enough for the page
        self.assertEqual((response.status_code, response.headers["location"]), (303, "/admin/login"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
