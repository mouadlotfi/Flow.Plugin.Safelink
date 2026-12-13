import unittest

from safelink_flow.logic import normalize_url


class NormalizeUrlTests(unittest.TestCase):
    def test_prepends_scheme_for_bare_host(self):
        self.assertEqual(
            normalize_url("example.com/?utm_source=x"),
            "https://example.com/?utm_source=x",
        )

    def test_strips_surrounding_space_and_quotes(self):
        self.assertEqual(
            normalize_url('  "https://a.com/x?fbclid=1"  '),
            "https://a.com/x?fbclid=1",
        )

    def test_keeps_existing_scheme(self):
        self.assertEqual(normalize_url("http://a.com/x"), "http://a.com/x")

    def test_accepts_localhost_with_port(self):
        self.assertEqual(
            normalize_url("localhost:8000/x"), "https://localhost:8000/x"
        )

    def test_rejects_text_with_spaces(self):
        self.assertIsNone(normalize_url("not a url"))

    def test_rejects_word_without_dot(self):
        self.assertIsNone(normalize_url("hello"))

    def test_rejects_non_http_scheme(self):
        self.assertIsNone(normalize_url("ftp://files.example.com/x"))

    def test_rejects_empty(self):
        self.assertIsNone(normalize_url("   "))


from safelink_flow.logic import count_removed


class CountRemovedTests(unittest.TestCase):
    def test_counts_dropped_parameters(self):
        self.assertEqual(
            count_removed("https://a.com/?utm_source=x&fbclid=abc", "https://a.com/"), 2
        )

    def test_counts_only_dropped_keys(self):
        self.assertEqual(
            count_removed("https://a.com/?utm_source=x&id=1", "https://a.com/?id=1"), 1
        )

    def test_zero_when_nothing_dropped(self):
        self.assertEqual(count_removed("https://a.com/x", "https://a.com/x"), 0)

    def test_duplicate_keys_count_each_value(self):
        self.assertEqual(
            count_removed("https://a.com/?a=1&a=2&b=3", "https://a.com/?b=3"), 2
        )


from safelink_flow.logic import RowSpec, build_specs, error_specs, hint_specs

VIDEO = {
    "original": "https://www.youtube.com/watch?v=dQw4w9WgXcQ&utm_source=x",
    "cleaned": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "service": "YouTube",
    "alternative": "https://invidious.tiekoetter.com/watch?v=dQw4w9WgXcQ",
    "isCustomFrontend": True,
}
PLAIN = {
    "original": "https://example.com/?utm_source=newsletter&fbclid=x",
    "cleaned": "https://example.com/",
    "service": None,
    "alternative": None,
    "isCustomFrontend": False,
}


class BuildSpecsTests(unittest.TestCase):
    def test_first_row_copies_the_cleaned_url(self):
        row = build_specs(VIDEO)[0]
        self.assertEqual(row.title, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        self.assertEqual(row.action, "copy")
        self.assertEqual(row.params, ("https://www.youtube.com/watch?v=dQw4w9WgXcQ",))
        self.assertEqual(row.score, 100)

    def test_alternative_row_copies_the_alternative(self):
        rows = build_specs(VIDEO)
        self.assertEqual(len(rows), 2)
        alternative = rows[1]
        self.assertEqual(alternative.action, "copy")
        self.assertEqual(
            alternative.title, "https://invidious.tiekoetter.com/watch?v=dQw4w9WgXcQ"
        )
        self.assertEqual(
            alternative.params, ("https://invidious.tiekoetter.com/watch?v=dQw4w9WgXcQ",)
        )
        self.assertIn("YouTube", alternative.subtitle)
        self.assertEqual(alternative.score, 95)

    def test_only_the_cleaned_row_when_service_unknown(self):
        rows = build_specs(PLAIN)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].title, "https://example.com/")

    def test_subtitle_counts_removed_parameters(self):
        self.assertIn("removed 2 tracking parameters", build_specs(PLAIN)[0].subtitle)

    def test_subtitle_says_already_clean(self):
        same = {"original": "https://a.com/x", "cleaned": "https://a.com/x",
                "service": None, "alternative": None}
        self.assertIn("already clean", build_specs(same)[0].subtitle)

    def test_singular_parameter_wording(self):
        one = {"original": "https://a.com/?utm_source=x", "cleaned": "https://a.com/",
               "service": None, "alternative": None}
        subtitle = build_specs(one)[0].subtitle
        self.assertIn("removed 1 tracking parameter", subtitle)
        self.assertNotIn("parameters", subtitle)

    def test_context_menu_offers_original_and_site(self):
        row = build_specs(PLAIN)[0]
        self.assertEqual(
            [child.title for child in row.context],
            ["Open cleaned URL", "Copy original URL", "Open Safelink"],
        )
        self.assertEqual(row.context[1].params, (PLAIN["original"],))
        # Opening lives in the context menu, not in a visible row.
        alt_context = build_specs(VIDEO)[1].context
        self.assertEqual(alt_context[0].action, "open")
        self.assertEqual(alt_context[0].params, (VIDEO["alternative"],))

    def test_hint_rows_explain_the_keyword(self):
        rows = hint_specs("")
        self.assertIn("sl", rows[0].subtitle)
        self.assertEqual(rows[1].action, "open")

    def test_error_row_opens_the_site(self):
        row = error_specs("Invalid URL format")[0]
        self.assertIn("Invalid URL format", row.title)
        self.assertEqual(row.action, "open")
        self.assertEqual(row.params[0], "https://safelink.mouadlotfi.com/")


from safelink_flow.logic import TTLCache


class TTLCacheTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.cache = TTLCache(ttl=60, max_entries=2, clock=lambda: self.now)

    def test_returns_stored_value(self):
        self.cache.put("k", {"cleaned": "x"})
        self.assertEqual(self.cache.get("k"), {"cleaned": "x"})

    def test_expires_after_ttl(self):
        self.cache.put("k", {"cleaned": "x"})
        self.now += 61
        self.assertIsNone(self.cache.get("k"))

    def test_evicts_oldest_entry(self):
        self.cache.put("a", {"n": 1})
        self.now += 1
        self.cache.put("b", {"n": 2})
        self.now += 1
        self.cache.put("c", {"n": 3})
        self.assertIsNone(self.cache.get("a"))
        self.assertEqual(self.cache.get("c"), {"n": 3})


from safelink_flow.logic import normalize_base


class NormalizeBaseTests(unittest.TestCase):
    def test_empty_falls_back_to_default(self):
        self.assertEqual(normalize_base(""), "https://safelink.mouadlotfi.com")

    def test_blank_falls_back_to_default(self):
        self.assertEqual(normalize_base("   "), "https://safelink.mouadlotfi.com")

    def test_strips_trailing_slash(self):
        self.assertEqual(
            normalize_base("https://safelink.example.com/"), "https://safelink.example.com"
        )

    def test_adds_scheme(self):
        self.assertEqual(
            normalize_base("safelink.example.com"), "https://safelink.example.com"
        )

    def test_keeps_http_and_port(self):
        self.assertEqual(normalize_base("http://localhost:8787"), "http://localhost:8787")

    def test_keeps_sub_path(self):
        self.assertEqual(
            normalize_base("  https://mirror.lan/safelink/  "), "https://mirror.lan/safelink"
        )

    def test_rejects_non_http_scheme(self):
        self.assertEqual(normalize_base("ftp://x.com"), "https://safelink.mouadlotfi.com")

    def test_rejects_junk(self):
        self.assertEqual(normalize_base("not a url"), "https://safelink.mouadlotfi.com")

    def test_custom_base_reaches_error_row_links(self):
        rows = error_specs("boom", base="https://mirror.lan/safelink")
        self.assertEqual(rows[0].params[0], "https://mirror.lan/safelink/")


if __name__ == "__main__":
    unittest.main()
