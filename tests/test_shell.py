import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from app import server


class ShellTests(unittest.TestCase):
    def setUp(self):
        for name in ("init_db", "build_index"):
            patcher = mock.patch.object(server, name)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(server.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def test_the_shared_stylesheet_is_served_and_linked(self):
        css = self.client.get("/static/shell.css")
        self.assertEqual(css.status_code, 200)
        self.assertIn(".rail", css.text)
        self.assertIn("/static/shell.css", self.client.get("/").text)

    def test_the_voice_page_has_talk_about_and_contact_and_the_call_controls(self):
        page = self.client.get("/").text
        for needle in ('id="v-talk"', 'id="v-about"', 'id="v-contact"', 'id="mute"', 'id="speaker"', 'id="end"', 'id="clock"', 'href="/admin"'):
            self.assertIn(needle, page)

    def test_the_contact_page_shows_no_numbers_written_into_the_markup_by_accident(self):
        page = self.client.get("/").text
        self.assertEqual(page.count("admission@ticollege.ac.in"), 1)       # one place to edit: the CONTACT line in the script
