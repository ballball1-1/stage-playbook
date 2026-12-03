import unittest

from bug_fix import FilterView, Transport


class FilterViewChecks(unittest.TestCase):
    def setUp(self):
        self.transport = Transport()
        self.view = FilterView(self.transport)

    def assert_view_state(self, items, error, loading):
        self.assertEqual(
            (self.view.items, self.view.error, self.view.loading),
            (items, error, loading),
        )

    def test_late_a_success_preserves_visible_b(self):
        request_a = self.view.select("A")
        request_b = self.view.select("B")

        self.transport.resolve(request_b, ["b-new"])
        self.assertEqual(self.view.items, ["b-new"], "after B succeeds")

        self.transport.resolve(request_a, ["a-old"])
        self.assertEqual(self.view.items, ["b-new"], "after late A succeeds")

    def test_returning_to_same_filter_keeps_request_order(self):
        first_a = self.view.select("A")
        request_b = self.view.select("B")
        second_a = self.view.select("A")

        self.transport.resolve(second_a, ["a-current"])
        with self.subTest(completion="second A succeeds"):
            self.assert_view_state(["a-current"], None, False)

        self.transport.resolve(first_a, ["a-old"])
        with self.subTest(completion="first A succeeds late"):
            self.assert_view_state(["a-current"], None, False)

        self.transport.resolve(request_b, ["b-old"])
        with self.subTest(completion="B succeeds late"):
            self.assert_view_state(["a-current"], None, False)

    def test_stale_failure_while_latest_request_loads(self):
        request_a = self.view.select("A")
        request_b = self.view.select("B")

        self.transport.reject(request_a, "A failed")
        with self.subTest(completion="stale A fails while B is pending"):
            self.assert_view_state([], None, True)

        self.transport.resolve(request_b, ["b-live"])
        with self.subTest(completion="current B succeeds"):
            self.assert_view_state(["b-live"], None, False)

    def test_current_failure_survives_late_success_and_failure(self):
        request_a = self.view.select("A")
        request_b = self.view.select("B")
        request_c = self.view.select("C")

        self.transport.reject(request_c, "C failed")
        with self.subTest(completion="current C fails"):
            self.assert_view_state([], "C failed", False)

        self.transport.resolve(request_a, ["a-old"])
        with self.subTest(completion="stale A succeeds"):
            self.assert_view_state([], "C failed", False)

        self.transport.reject(request_b, "B failed")
        with self.subTest(completion="stale B fails"):
            self.assert_view_state([], "C failed", False)

    def test_retry_issues_fresh_request_for_current_filter(self):
        request_a = self.view.select("A")
        self.transport.resolve(request_a, ["a-data"])
        request_b = self.view.select("B")
        self.transport.reject(request_b, "B failed")
        self.assertEqual(self.view.error, "B failed")
        self.assertFalse(self.view.loading)

        retry = self.view.retry()
        self.assertNotEqual(retry, request_b)
        self.assertEqual(self.transport.pending[retry][0], "B")
        self.assertIsNone(self.view.error)
        self.assertTrue(self.view.loading)

        self.transport.resolve(retry, ["b-retry"])
        self.assert_view_state(["b-retry"], None, False)


if __name__ == "__main__":
    unittest.main()
