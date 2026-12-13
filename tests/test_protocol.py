"""End-to-end: spawn run.py the way Flow does and speak JSON-RPC V2 to it."""
import json
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tests.stubapi import StubAPI

ROOT = Path(__file__).resolve().parents[1]

VIDEO = {
    "original": "https://www.youtube.com/watch?v=dQw4w9WgXcQ&utm_source=x",
    "cleaned": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "service": "YouTube",
    "alternative": "https://invidious.tiekoetter.com/watch?v=dQw4w9WgXcQ",
    "isCustomFrontend": True,
}


def _query_object(text: str) -> dict:
    return {
        "originalQuery": "sl " + text,
        "trimmedQuery": "sl " + text,
        "search": text,
        "searchTerms": text.split(),
        "actionKeyword": "sl",
        "isReQuery": False,
        "isHomeQuery": not text,
    }


class ProtocolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        StubAPI.reset(VIDEO)
        cls.stub = StubAPI().start()
        env = dict(os.environ)
        env["SAFELINK_API_BASE"] = cls.stub.base_url
        env["PYTHONIOENCODING"] = "utf-8"
        cls.proc = subprocess.Popen(
            [sys.executable, str(ROOT / "run.py")],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
        cls.pool = ThreadPoolExecutor(max_workers=1)
        cls._id = 0

    @classmethod
    def tearDownClass(cls):
        try:
            cls.call("close", [])
        except Exception:
            pass
        cls.proc.wait(timeout=5)
        cls.pool.shutdown()
        cls.stub.stop()

    @classmethod
    def call(cls, method: str, params: list) -> dict:
        cls._id += 1
        cls.proc.stdin.write(
            json.dumps({"jsonrpc": "2.0", "id": cls._id, "method": method, "params": params}) + "\n"
        )
        cls.proc.stdin.flush()
        line = cls.pool.submit(cls.proc.stdout.readline).result(timeout=20)
        assert line, "plugin closed stdout; stderr:\n" + cls.proc.stderr.read()
        return json.loads(line)

    def setUp(self):
        StubAPI.reset(VIDEO)

    def rows(self, text: str) -> list:
        return self.call("query", [_query_object(text), {}])["result"]["result"]

    def test_initialize_returns_empty_object(self):
        self.assertEqual(self.call("initialize", [{"api": None}]).get("result"), {})

    def test_cleaned_url_row_copies_on_enter(self):
        row = self.rows("https://www.youtube.com/watch?v=dQw4w9WgXcQ")[0]
        self.assertEqual(row["Title"], VIDEO["cleaned"])
        self.assertEqual(row["JsonRPCAction"]["Method"], "Flow.Launcher.CopyToClipboard")
        self.assertEqual(row["JsonRPCAction"]["Parameters"][0], VIDEO["cleaned"])
        self.assertEqual(row["Score"], 100)

    def test_alternative_row_copies_the_alternative(self):
        rows = self.rows("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["Title"], VIDEO["alternative"])
        self.assertEqual(rows[1]["JsonRPCAction"]["Method"], "Flow.Launcher.CopyToClipboard")
        self.assertEqual(rows[1]["JsonRPCAction"]["Parameters"][0], VIDEO["alternative"])

    def test_non_url_text_shows_hints_without_calling_api(self):
        rows = self.rows("hello there")
        self.assertIn("Safelink", rows[0]["Title"])
        self.assertEqual(StubAPI.seen(), [])

    def test_second_identical_query_hits_the_cache(self):
        # Distinct URL: earlier tests already warmed the cache for the dQw4w9WgXcQ URL.
        url = "https://www.youtube.com/watch?v=cacheprobe"
        self.rows(url)
        self.rows(url)
        self.assertEqual(len(StubAPI.seen()), 1)

    def rows_with_settings(self, text: str, settings: dict) -> list:
        return self.call("query", [_query_object(text), settings])["result"]["result"]

    def test_settings_api_base_is_used(self):
        rows = self.rows_with_settings(
            "https://vimeo.com/123", {"api_base": self.stub.base_url}
        )
        self.assertEqual(rows[0]["Title"], VIDEO["cleaned"])

    def test_settings_api_base_wins_over_cached_default(self):
        # Same URL the other tests cached under the stub base: a different base in
        # settings must miss that cache entry and hit its own (dead) endpoint.
        rows = self.rows_with_settings(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ", {"api_base": "http://127.0.0.1:9"}
        )
        self.assertIn("Safelink:", rows[0]["Title"])

    def test_api_error_becomes_a_friendly_row(self):
        StubAPI.reset({"error": "Invalid URL format"}, status=400)
        rows = self.rows("https://a.com/x")
        self.assertIn("Invalid URL format", rows[0]["Title"])


if __name__ == "__main__":
    unittest.main()
