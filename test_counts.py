import json
import unittest

from examples.opencode.summarize import summarize


class CounterTests(unittest.TestCase):
    def test_ignores_startup_and_counts_categories(self):
        ok = dict(path="/v1/chat/completions", status=200, result="chat")
        failed = dict(path="/v1/chat/completions", status=404, result="model_mismatch")
        unrelated = dict(path="/v1/responses", status=200, result="responses")
        lines = [dict(base_url="http://127.0.0.1:8099/v1"), ok, failed, unrelated, ok]
        self.assertEqual(summarize(map(json.dumps, lines)), {"chat": 2, "model mismatch": 1, "other": 1})

    def test_unknown_values_never_appear_in_keys(self):
        self.assertEqual(summarize(['{"result":"unexpected text"}']), {"other": 1})

    def test_malformed_input_does_not_echo_content(self):
        for bad in ["malformed", "[]", "null"]:
            with self.assertRaisesRegex(ValueError, "^Expected"):
                summarize([bad])

    def test_empty(self):
        self.assertEqual(summarize(["\n"]), {})


if __name__ == "__main__":
    unittest.main()
