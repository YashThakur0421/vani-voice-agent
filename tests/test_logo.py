import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from app import server

PAGES = ("index.html", "login.html", "admin.html", "text.html")


class LogoTests(unittest.TestCase):
    def setUp(self):
        for name in ("init_db", "build_index"):
            p = mock.patch.object(server, name)
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(server.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def test_every_page_links_the_icon(self):
        for name in PAGES:
            text = (ROOT / "web" / name).read_text(encoding="utf-8")
            self.assertIn("/static/icons/favicon.svg", text, name)
            self.assertIn("apple-touch-icon", text, name)

    def test_icon_files_exist_and_are_served(self):
        for path in ("/static/icons/favicon.svg", "/static/icons/icon-32.png",
                     "/static/icons/apple-touch-icon.png", "/static/icons/og-image.png", "/favicon.ico"):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_preview_image_gets_the_real_address(self):
        r = self.client.get("/", headers={"host": "vani.example.com"})
        self.assertIn('content="http://vani.example.com/static/icons/og-image.png"', r.text)
        self.assertNotIn("__BASE__", r.text)

    def test_proxy_headers_used_only_when_trusted(self):
        h = {"host": "internal", "x-forwarded-host": "vani.vercel.app", "x-forwarded-proto": "https"}
        self.assertIn("http://internal/static", self.client.get("/", headers=h).text)
        with mock.patch.dict("os.environ", {"TRUST_PROXY": "1"}):
            self.assertIn("https://vani.vercel.app/static", self.client.get("/", headers=h).text)


if __name__ == "__main__":
    unittest.main()
