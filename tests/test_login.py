import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import admin, tools

app = FastAPI()
app.include_router(admin.router)

PASSWORD = "open-sesame-123"
GOOD = {"username": "admin", "password": PASSWORD}


class LoginTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patcher in (mock.patch.object(tools, "DB_FILE", Path(folder.name) / "test.db"),
                        mock.patch.dict(os.environ, {"ADMIN_PASSWORD": PASSWORD}),
                        mock.patch.object(admin.time, "sleep")):          # the guessing delay would only slow the tests
            patcher.start()
            self.addCleanup(patcher.stop)
        admin.FAILED.clear()
        tools.init_db()
        self.client = TestClient(app)

    def test_the_sign_in_page_is_public(self):
        page = self.client.get("/admin/login")
        self.assertEqual(page.status_code, 200)
        self.assertIn('id="form"', page.text)

    def test_signing_in_sets_a_cookie_that_opens_the_admin_page_and_data(self):
        response = self.client.post("/api/admin/login", json=GOOD)
        self.assertEqual(response.status_code, 200)
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)
        self.assertNotIn("max-age", cookie)                      # a normal sign-in ends when the browser closes
        self.assertEqual(self.client.get("/api/admin/data").status_code, 200)       # the cookie alone is enough
        self.assertEqual(self.client.get("/admin", follow_redirects=False).status_code, 200)
        self.assertEqual(self.client.get("/admin/login", follow_redirects=False).status_code, 303)   # already signed in

    def test_remember_this_device_keeps_the_cookie_for_30_days(self):
        response = self.client.post("/api/admin/login", json=dict(GOOD, remember=True))
        self.assertIn(f"max-age={admin.REMEMBER_SECONDS}", response.headers["set-cookie"].lower())

    def test_a_wrong_password_is_refused_and_gives_no_cookie(self):
        for body in (dict(GOOD, password="nope"), dict(GOOD, username="Yash Thakur", password="nope"), {"username": "", "password": ""}):
            with self.subTest(body=body):
                response = self.client.post("/api/admin/login", json=body)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json()["detail"], "Wrong password.")
                self.assertNotIn("set-cookie", response.headers)
        self.assertEqual(self.client.get("/api/admin/data").status_code, 401)

    def test_after_five_wrong_tries_even_the_right_password_waits(self):
        for _ in range(admin.MAX_FAILS):
            self.assertEqual(self.client.post("/api/admin/login", json=dict(GOOD, password="nope")).status_code, 401)
        blocked = self.client.post("/api/admin/login", json=GOOD)
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked.headers)
        admin.FAILED.clear()                                      # (ten minutes later)
        self.assertEqual(self.client.post("/api/admin/login", json=GOOD).status_code, 200)

    def test_signing_out_removes_the_cookie(self):
        self.client.post("/api/admin/login", json=GOOD)
        self.client.post("/api/admin/logout")
        self.assertEqual(self.client.get("/api/admin/data").status_code, 401)

    def test_a_forged_a_changed_or_an_expired_cookie_is_refused(self):
        good = admin.make_token(600)
        expires, nonce, shown, signature = good.split(".")
        other = admin.make_token(600, "Someone Else").split(".")[2]
        forged = [f"{int(expires) + 99999}.{nonce}.{shown}.{signature}", f"{expires}.{nonce}.{shown}.{'0' * len(signature)}",
                  f"{expires}.{nonce}.{other}.{signature}",               # a different name with the old signature
                  f"{expires}.{nonce}.{signature}",                       # an old three-part cookie
                  "garbage", "", "a.b.c.d", f"{expires}.{nonce}"]
        for token in forged:
            with self.subTest(token=token):
                self.assertFalse(admin.token_ok(token))
        self.assertTrue(admin.token_ok(good))
        with mock.patch.object(admin.time, "time", return_value=time.time() + 700):
            self.assertFalse(admin.token_ok(good))                # 10 minutes of life, 11 minutes later

    def test_changing_the_password_signs_everyone_out(self):
        self.client.post("/api/admin/login", json=GOOD)
        self.assertEqual(self.client.get("/api/admin/data").status_code, 200)
        with mock.patch.dict(os.environ, {"ADMIN_PASSWORD": "a-new-password"}):
            self.assertEqual(self.client.get("/api/admin/data").status_code, 401)

    def test_scripts_can_still_use_the_user_name_and_password_directly(self):
        self.assertEqual(self.client.get("/api/admin/data", auth=("admin", PASSWORD)).status_code, 200)

    def sign_in_as(self, name):
        self.client.post("/api/admin/login", json={"username": name, "password": PASSWORD})
        return self.client.get("/api/admin/me").json()["name"]

    def test_any_name_can_sign_in_and_is_greeted_by_that_name(self):
        self.assertEqual(self.sign_in_as("yash thakur"), "Yash Thakur")
        self.assertEqual(self.sign_in_as("Ramesh"), "Ramesh")
        self.assertEqual(self.sign_in_as("admin"), "Admin")
        self.assertEqual(self.sign_in_as("RAMESH KUMAR"), "Ramesh Kumar")
        self.assertEqual(self.sign_in_as("McDonald"), "McDonald")            # mixed capitals are left as typed
        self.assertEqual(self.sign_in_as("Rahul Sen"), "Rahul Sen")

    def test_names_in_other_scripts_are_kept(self):
        self.assertEqual(self.sign_in_as("য়াশ ঠাকুর"), "য়াশ ঠাকুর")
        self.assertEqual(self.sign_in_as("यश ठाकुर"), "यश ठाकुर")

    def test_the_name_is_cleaned_before_it_is_shown(self):
        self.assertEqual(self.sign_in_as("<b>Joy</b> Sen"), "Joy Sen")
        name = self.sign_in_as("<script>alert(1)</script> Yash")
        for bad in "<>()/":
            self.assertNotIn(bad, name)
        self.assertLessEqual(len(self.sign_in_as("a" * 200)), 40)
        self.assertEqual(self.sign_in_as(""), "Admin")                        # no name typed
        self.assertEqual(self.sign_in_as("12345 !!!"), "Admin")               # nothing usable left

    def test_a_script_using_the_password_box_method_is_just_admin(self):
        self.assertEqual(self.client.get("/api/admin/me", auth=("admin", PASSWORD)).json()["name"], "Admin")

    def test_who_am_i_needs_a_sign_in(self):
        self.assertEqual(self.client.get("/api/admin/me").status_code, 401)

    def test_signing_in_is_refused_when_no_password_is_set(self):
        with mock.patch.dict(os.environ, {"ADMIN_PASSWORD": ""}):
            self.assertEqual(self.client.post("/api/admin/login", json=GOOD).status_code, 503)
            self.assertEqual(self.client.post("/api/admin/login", json={"username": "admin", "password": ""}).status_code, 503)


if __name__ == "__main__":
    unittest.main()
