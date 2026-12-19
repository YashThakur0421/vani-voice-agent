import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import rag

# (question, a phrase that must appear in the top 3 chunks, lowercase)
CASES = [
    ("Is there a hostel?", "air-conditioned"),
    ("Do you have AC rooms in the hostel?", "air-conditioned"),
    ("Which sports are there?", "table tennis"),
    ("Tell me about the cultural festival", "anakhronos"),
    ("Which companies come for recruitment?", "microsoft"),
    ("What is the fee?", "course-wise fees"),
    ("What documents do I need for admission?", "required documents"),
    ("How do I reach the admission office?", "chingrighata"),
    ("Is the college AICTE approved?", "aicte"),
    ("Is there Agriculture engineering?", "agriculture engineering"),
    ("What is the admission email address?", "admission@ticollege.ac.in"),
    ("What is the admission helpline number?", "9836544416"),
    ("What are the office timings?", "working hours"),
    ("Where is the college located?", "sector v"),
    ("What is the address of the college?", "em-4/1"),
    
]

class RagTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.original_dir = rag.INDEX_DIR
        rag.INDEX_DIR = Path(cls.tmp)
        rag.build_index()

    @classmethod
    def tearDownClass(cls):
        rag.INDEX_DIR = cls.original_dir
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_chunks_are_sane(self):
        chunks = rag.load_chunks()
        self.assertGreaterEqual(len(chunks), 15)
        titles = [c["title"] for c in chunks]
        self.assertEqual(len(titles), len(set(titles)))
        for chunk in chunks:
            self.assertTrue(100 < len(chunk["text"]) < 1500, chunk["title"])

    def test_right_fact_is_retrieved(self):
        for question, phrase in CASES:
            with self.subTest(question=question):
                found = rag.search(question, n=3)
                joined = " ".join(item["text"] for item in found).lower()
                titles = [item["title"] for item in found]
                self.assertIn(phrase, joined, f"top 3 were {titles}")

    def test_retrieval_query(self):
        long_question = "Which sports are there at the college"
        self.assertEqual(rag.retrieval_query(["hostel"], long_question), long_question)
        self.assertEqual(
            rag.retrieval_query(["Tell me about the hostel"], "what about fees"),
            "Tell me about the hostel what about fees",
        )
        self.assertEqual(rag.retrieval_query([], "yes"), "yes")

    def test_followup_uses_previous_message(self):
        query = rag.retrieval_query(["Tell me about the hostel"], "what about its fees?")
        found = rag.search(query, n=3)
        text = " ".join(item["text"] for item in found).lower()
        self.assertIn("anti-ragging", text)   # only the Hostel chunk says this

if __name__ == "__main__":
    unittest.main(verbosity=2)