import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from app import server


class PageTests(unittest.TestCase):
    def setUp(self):
        for name in ("init_db", "build_index"):
            patcher = mock.patch.object(server, name)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(server.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def test_the_voice_page_has_the_call_button_and_the_avatar(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        for needle in ('id="start"', 'id="avatar"', "/static/avatar.js", "/static/real_avatar.js", "/static/photo_avatar.js", "/ws/call"):
            self.assertIn(needle, response.text)

    def test_the_old_text_page_is_still_available(self):
        response = self.client.get("/text")
        self.assertEqual(response.status_code, 200)
        self.assertIn("/api/chat", response.text)

    def test_the_avatar_script_and_theme_are_served(self):
        script = self.client.get("/static/avatar.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn("class Avatar", script.text)
        self.assertEqual(self.client.get("/static/theme.css").status_code, 200)

    def test_the_static_folder_cannot_be_used_to_read_other_files(self):
        for path in ("/static/../app/agent.py", "/static/%2e%2e/app/agent.py", "/static/..%2fapp%2fagent.py", "/static/missing.js"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)


    def test_the_photo_avatar_files_are_served_and_listed_in_the_manifest(self):
        import json
        script = self.client.get("/static/photo_avatar.js")
        self.assertEqual(script.status_code, 200)
        manifest = self.client.get("/static/avatar/manifest.json")
        self.assertEqual(manifest.status_code, 200)
        data = json.loads(manifest.text)
        self.assertTrue(data["poses"])
        for pose in data["poses"].values():
            photo = self.client.get(pose["file"])
            self.assertEqual(photo.status_code, 200, pose["file"])
            self.assertTrue(photo.headers["content-type"].startswith("image/"))
        for role in [data["roles"]["idle"], data["roles"]["think"], *data["roles"]["talk"]]:
            self.assertIn(role, data["poses"])


    def test_the_real_face_avatar_files_are_all_served(self):
        import json
        data = json.loads(self.client.get("/static/avatar3/manifest.json").text)
        files = [data["base"]] + [p["file"] for p in data["mouth"] + data["eyeL"] + data["eyeR"]]
        self.assertGreaterEqual(len(data["mouth"]), 4)
        self.assertEqual(len(data["eyeL"]), len(data["eyeR"]))
        for f in files:
            self.assertEqual(self.client.get(f).status_code, 200, f)
        self.assertEqual(self.client.get("/static/real_avatar.js").status_code, 200)



if __name__ == "__main__":
    unittest.main(verbosity=2)