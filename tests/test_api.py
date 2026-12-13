import os
import unittest
from unittest import mock

from safelink_flow.logic import SafelinkError, fetch_alt
from tests.stubapi import StubAPI

VIDEO = {
    "original": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "cleaned": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "service": "YouTube",
    "alternative": "https://invidious.tiekoetter.com/watch?v=dQw4w9WgXcQ",
    "isCustomFrontend": True,
}


class FetchAltTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stub = StubAPI().start()

    @classmethod
    def tearDownClass(cls):
        cls.stub.stop()

    def setUp(self):
        StubAPI.reset(VIDEO)
        self.env = mock.patch.dict(os.environ, {"SAFELINK_API_BASE": self.stub.base_url})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_returns_parsed_payload(self):
        self.assertEqual(fetch_alt("https://www.youtube.com/watch?v=dQw4w9WgXcQ"), VIDEO)

    def test_calls_api_alt_with_encoded_url(self):
        fetch_alt("https://a.com/?x=1&y=2")
        self.assertEqual(
            StubAPI.seen()[0],
            "/api/alt?url=https%3A%2F%2Fa.com%2F%3Fx%3D1%26y%3D2",
        )

    def test_surfaces_api_error_message(self):
        StubAPI.reset({"error": "Invalid URL format"}, status=400)
        with self.assertRaises(SafelinkError) as ctx:
            fetch_alt("https://a.com/x")
        self.assertEqual(str(ctx.exception), "Invalid URL format")

    def test_reports_http_status_when_body_has_no_error_key(self):
        StubAPI.reset({"unreachable": True}, status=500)
        with self.assertRaises(SafelinkError) as ctx:
            fetch_alt("https://a.com/x")
        self.assertEqual(str(ctx.exception), "HTTP 500")

    def test_reports_unreachable_service(self):
        with mock.patch.dict(os.environ, {"SAFELINK_API_BASE": "http://127.0.0.1:9"}):
            with self.assertRaises(SafelinkError) as ctx:
                fetch_alt("https://a.com/x", timeout=2.0)
        self.assertEqual(str(ctx.exception), "service unreachable")

    def test_reports_timeout(self):
        StubAPI.reset(VIDEO, delay=1.5)
        with self.assertRaises(SafelinkError) as ctx:
            fetch_alt("https://a.com/x", timeout=0.3)
        self.assertEqual(str(ctx.exception), "timed out")


    def test_explicit_base_wins_over_env(self):
        with mock.patch.dict(os.environ, {"SAFELINK_API_BASE": "http://127.0.0.1:9"}):
            self.assertEqual(fetch_alt("https://a.com/x", base=self.stub.base_url), VIDEO)


if __name__ == "__main__":
    unittest.main()
