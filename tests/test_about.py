import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def about():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    match = re.search(r'<section class="page" id="v-about" hidden>(.*?)</section>', html, re.S)
    assert match, "About section not found"
    return match.group(1)


def words():
    return re.sub(r"<[^>]+>", " ", about()).lower()          # the visible words only


class AboutPageTests(unittest.TestCase):
    def test_it_has_the_main_parts(self):
        text = about()
        for part in ("ab-hero", "How a call goes", "What she can help with", "What she will not do",
                     "Good to know", "What happens to your call", "About this project"):
            self.assertIn(part, text)

    def test_it_does_not_invent_numbers_or_promises(self):
        self.assertIsNone(re.search(r"\d", words()), "the About page should show no figures")
        for bad in ("guarantee", "lakh", "\u20b9", "highest package"):
            self.assertNotIn(bad, words())

    def test_it_says_this_is_a_student_project_not_the_college(self):
        self.assertIn("student project", about())
        self.assertIn("not an official service of the college", about())

    def test_it_says_the_face_is_not_a_real_person(self):
        self.assertIn("not a real person", about())

    def test_the_picture_and_the_button_work(self):
        text = about()
        self.assertIn("/static/avatar3/base.jpg", text)
        self.assertTrue((ROOT / "web" / "static" / "avatar3" / "base.jpg").exists())
        self.assertIn('href="#/talk"', text)

    def test_every_icon_it_uses_exists(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        icons = set(re.findall(r'data-i="(\w+)"', about()))
        for name in icons:
            self.assertRegex(html, rf"\b{name}:\s*'<", name)

    def test_there_is_one_about_section_and_the_menu_links_to_it(self):
        html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count('id="v-about"'), 1)
        self.assertIn('href="#/about"', html)

    def test_external_links_are_safe(self):
        for tag in re.findall(r'<a [^>]*target="_blank"[^>]*>', about()):
            self.assertIn("noopener", tag)


if __name__ == "__main__":
    unittest.main()
