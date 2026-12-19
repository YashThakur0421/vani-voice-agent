import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import db, lightsearch, rag, tools


class FakeCursor:
    description = [mock.Mock(), mock.Mock()]
    description[0].name, description[1].name = "id", "name"
    rowcount = 1

    def __init__(self):
        self.sql, self.params = None, None

    def execute(self, sql, params):
        self.sql, self.params = sql, params

    def fetchone(self):
        return (7, "Asha")

    def fetchall(self):
        return [(7, "Asha")]


class FakePg:
    def __init__(self):
        self.cursor_ = FakeCursor()

    def cursor(self):
        return self.cursor_


class TranslateTests(unittest.TestCase):
    def test_question_marks_become_placeholders(self):
        sql, is_insert = db.translate("SELECT id FROM inquiries WHERE phone = ? AND id > ?")
        self.assertEqual(sql, "SELECT id FROM inquiries WHERE phone = %s AND id > %s")
        self.assertFalse(is_insert)

    def test_insert_gets_returning_id(self):
        sql, is_insert = db.translate("INSERT INTO callbacks (name) VALUES (?)")
        self.assertTrue(is_insert)
        self.assertTrue(sql.endswith("RETURNING id"))

    def test_autoincrement_becomes_serial(self):
        sql, _ = db.translate("CREATE TABLE t (id INTEGER PRIMARY KEY AUTOINCREMENT, a TEXT)")
        self.assertIn("SERIAL PRIMARY KEY", sql)
        self.assertNotIn("AUTOINCREMENT", sql)

    def test_a_percent_sign_in_the_text_is_kept(self):
        sql, _ = db.translate("SELECT 1 WHERE a LIKE '5%'")
        self.assertIn("5%%", sql)


class PgWrapperTests(unittest.TestCase):
    def make(self):
        conn = db.PgConnection.__new__(db.PgConnection)
        conn._conn = FakePg()
        return conn

    def test_insert_gives_the_new_id(self):
        conn = self.make()
        cursor = conn.execute("INSERT INTO inquiries (name) VALUES (?)", ("Asha",))
        self.assertEqual(cursor.lastrowid, 7)
        self.assertEqual(conn._conn.cursor_.params, ("Asha",))

    def test_rows_are_tuples_unless_a_row_factory_is_set(self):
        conn = self.make()
        self.assertEqual(conn.execute("SELECT id, name FROM t").fetchall(), [(7, "Asha")])
        conn.row_factory = object()
        self.assertEqual(conn.execute("SELECT id, name FROM t").fetchone(), {"id": 7, "name": "Asha"})


class ConnectChoiceTests(unittest.TestCase):
    def test_the_real_file_goes_online_when_an_address_is_set(self):
        with mock.patch.dict(os.environ, {"DATABASE_URL": "postgresql://x/y"}), \
                mock.patch.object(db, "PgConnection") as pg:
            db.connect(db.DEFAULT_FILE)
            pg.assert_called_once_with("postgresql://x/y")

    def test_a_test_file_never_goes_online(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.dict(os.environ, {"DATABASE_URL": "postgresql://x/y"}), \
                mock.patch.object(db, "PgConnection") as pg:
            conn = db.connect(Path(folder) / "t.db")
            conn.close()
            pg.assert_not_called()

    def test_on_vercel_without_an_address_it_still_works_in_a_temporary_file(self):
        env = {"VERCEL": "1", "DATABASE_URL": "", "POSTGRES_URL": ""}
        with mock.patch.dict(os.environ, env):
            conn = db.connect(db.DEFAULT_FILE)
            conn.execute("CREATE TABLE IF NOT EXISTS probe (a INTEGER)")
            conn.close()
        self.assertTrue((Path(tempfile.gettempdir()) / "vani-inquiries.db").exists())

    def test_on_your_pc_it_is_the_normal_file(self):
        self.assertEqual(tools.DB_FILE, db.DEFAULT_FILE)


class KeywordSearchTests(unittest.TestCase):
    def titles(self, question):
        with mock.patch.dict(os.environ, {"VANI_SEARCH": "light"}):
            return [item["title"] for item in rag.search(question)]

    def test_each_topic_finds_its_section(self):
        cases = {
            "Is there a hostel?": "Hostel",
            "do you have AC rooms": "Hostel",
            "which companies come for recruitment": "Placement cell",
            "tell me about the cultural festival": "Anakhronos",
            "how do I reach the admission office": "Admission office locations",
            "which sports do you have": "Sports",
            "who are the teachers": "Faculty",
            "what is BCA": "BCA",
            "is there a library": "Library",
            "what is the email of admission": "Contact details",
        }
        for question, word in cases.items():
            with self.subTest(question):
                self.assertTrue(any(word in t for t in self.titles(question)), self.titles(question))

    def test_a_fee_question_reaches_the_not_available_section(self):
        self.assertTrue(any("not available" in t for t in self.titles("What is the fee?")))

    def test_the_address_question_finds_the_address(self):
        with mock.patch.dict(os.environ, {"VANI_SEARCH": "light"}):
            found = " ".join(item["text"] for item in rag.search("What is the address of the college?")).lower()
        self.assertIn("em-4/1", found)

    def test_results_have_the_same_shape_as_chroma(self):
        with mock.patch.dict(os.environ, {"VANI_SEARCH": "light"}):
            first = rag.search("hostel")[0]
        self.assertEqual(set(first), {"id", "title", "text", "distance"})

    def test_it_can_be_switched_by_hand(self):
        with mock.patch.dict(os.environ, {"VANI_SEARCH": "light"}):
            self.assertTrue(rag.light_mode())
        with mock.patch.dict(os.environ, {"VANI_SEARCH": "chroma"}):
            self.assertFalse(rag.light_mode())

    def test_online_it_is_always_the_keyword_search(self):
        with mock.patch.dict(os.environ, {"VERCEL": "1", "VANI_SEARCH": ""}):
            self.assertTrue(rag.light_mode())

    def test_stemming_and_synonyms(self):
        self.assertEqual(lightsearch.stem("rooms"), "room")
        self.assertIn("hostel", lightsearch.query_terms("do you have ac rooms"))


def run_python(code, **env):
    full = dict(os.environ, **env)
    return subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=full, capture_output=True, text=True)


class OnlineStartTests(unittest.TestCase):
    def test_the_voice_file_loads_without_the_offline_libraries(self):
        code = (
            "import sys\n"
            "for m in ('sounddevice','faster_whisper','piper_tts','av','chromadb'): sys.modules[m] = None\n"
            "import app.voice as v\n"
            "print(v.split_sentences('Hello. Bye.'))\n"
        )
        result = run_python(code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("['Hello.', 'Bye.']", result.stdout)

    def test_a_missing_offline_library_only_fails_when_it_is_used(self):
        code = (
            "import sys\n"
            "sys.modules['faster_whisper'] = None\n"
            "import app.voice as v\n"
            "try:\n    v.get_model()\nexcept ImportError:\n    print('ImportError when used')\n"
        )
        self.assertIn("ImportError when used", run_python(code).stdout)

    def test_on_vercel_calls_end_before_the_five_minute_limit(self):
        result = run_python("from app import limits; print(limits.MAX_CALL_SECONDS, __import__('os').environ.get('TRUST_PROXY'))",
                            VERCEL="1", VANI_MAX_CALL_SECONDS="", TRUST_PROXY="")
        self.assertEqual(result.stdout.split(), ["270", "1"], result.stderr)

    def test_on_your_pc_nothing_changes(self):
        env = {k: v for k, v in os.environ.items() if k not in ("VERCEL", "VANI_MAX_CALL_SECONDS", "TRUST_PROXY")}
        result = subprocess.run([sys.executable, "-c", "from app import limits; print(limits.MAX_CALL_SECONDS)"],
                                cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(result.stdout.strip(), "300", result.stderr)

    def test_the_project_files_for_vercel_exist(self):
        for name in ("vercel.json", "requirements.txt", "requirements-local.txt", ".python-version"):
            self.assertTrue((ROOT / name).exists(), name)
        online = (ROOT / "requirements.txt").read_text()
        for heavy in ("chromadb", "faster-whisper", "sounddevice", "piper", "av=="):
            self.assertNotIn(heavy, online)
        for needed in ("fastapi", "websockets", "edge-tts", "psycopg"):
            self.assertIn(needed, online)


if __name__ == "__main__":
    unittest.main()
