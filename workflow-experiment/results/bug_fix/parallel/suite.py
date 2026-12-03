import unittest

from bug_fix import FilterView, Transport


class BugFixChecks(unittest.TestCase):
    def setUp(self):
        self.transport = Transport()
        self.view = FilterView(self.transport)

    def test_late_a_success_preserves_b_results(self):
        request_a = self.view.select('A')
        request_b = self.view.select('B')
        self.transport.resolve(request_b, ['B result'])
        self.assertEqual(self.view.items, ['B result'])
        self.assertIsNone(self.view.error)
        self.assertIs(self.view.loading, False)

        self.transport.resolve(request_a, ['A result'])
        self.assertEqual(self.view.items, ['B result'])
        self.assertIsNone(self.view.error)
        self.assertIs(self.view.loading, False)

    def test_older_request_for_same_filter_cannot_publish(self):
        first_a = self.view.select('A')
        request_b = self.view.select('B')
        last_a = self.view.select('A')
        self.transport.resolve(last_a, ['new A'])
        self.assertEqual(self.view.items, ['new A'])

        with self.subTest(completion='first A'):
            self.transport.resolve(first_a, ['old A'])
            self.assertEqual(self.view.items, ['new A'])
        with self.subTest(completion='B'):
            self.transport.resolve(request_b, ['old B'])
            self.assertEqual(self.view.items, ['new A'])

    def test_risk_late_a_cannot_replace_completed_b(self):
        request_a = self.view.select('A')
        request_b = self.view.select('B')
        self.transport.resolve(request_b, ['B result'])
        self.assertEqual(
            (self.view.items, self.view.error, self.view.loading),
            (['B result'], None, False),
        )

        self.transport.resolve(request_a, ['late A'])
        self.assertEqual(
            (self.view.items, self.view.error, self.view.loading),
            (['B result'], None, False),
        )

    def test_risk_returning_to_a_does_not_revive_first_a(self):
        first_a = self.view.select('A')
        request_b = self.view.select('B')
        second_a = self.view.select('A')
        self.transport.resolve(second_a, ['second A'])
        expected = (['second A'], None, False)
        self.assertEqual((self.view.items, self.view.error, self.view.loading), expected)

        with self.subTest(completion='first A'):
            self.transport.resolve(first_a, ['first A'])
            self.assertEqual((self.view.items, self.view.error, self.view.loading), expected)
        with self.subTest(completion='B'):
            self.transport.reject(request_b, 'stale B')
            self.assertEqual((self.view.items, self.view.error, self.view.loading), expected)

    def test_stale_failure_does_not_end_current_loading(self):
        request_a = self.view.select('A')
        request_b = self.view.select('B')
        self.transport.reject(request_a, 'A failed')
        self.assertEqual(self.view.items, [])
        self.assertIsNone(self.view.error)
        self.assertIs(self.view.loading, True)

        self.transport.resolve(request_b, ['B result'])
        self.assertEqual(self.view.items, ['B result'])
        self.assertIsNone(self.view.error)
        self.assertIs(self.view.loading, False)

    def test_stale_success_preserves_current_failure(self):
        request_a = self.view.select('A')
        request_b = self.view.select('B')
        self.transport.reject(request_b, 'B failed')
        self.assertEqual(self.view.items, [])
        self.assertEqual(self.view.error, 'B failed')
        self.assertIs(self.view.loading, False)

        self.transport.resolve(request_a, ['A result'])
        self.assertEqual(self.view.items, [])
        self.assertEqual(self.view.error, 'B failed')
        self.assertIs(self.view.loading, False)

    def test_risk_stale_failure_cannot_settle_pending_current_request(self):
        request_a = self.view.select('A')
        request_b = self.view.select('B')
        self.transport.reject(request_a, 'A failed')
        self.assertIsNone(self.view.error)
        self.assertIs(self.view.loading, True)

        self.transport.reject(request_b, 'B failed')
        self.assertEqual(self.view.error, 'B failed')
        self.assertIs(self.view.loading, False)

    def test_risk_stale_success_cannot_erase_current_failure(self):
        request_a = self.view.select('A')
        request_b = self.view.select('B')
        self.transport.reject(request_b, 'B failed')
        self.assertEqual(self.view.error, 'B failed')
        self.assertIs(self.view.loading, False)
        previous_items = list(self.view.items)

        self.transport.resolve(request_a, ['late A'])
        self.assertEqual(self.view.items, previous_items)
        self.assertEqual(self.view.error, 'B failed')
        self.assertIs(self.view.loading, False)

    def test_retry_issues_fresh_current_filter_request(self):
        request_a = self.view.select('A')
        request_b = self.view.select('B')
        self.transport.reject(request_b, 'B failed')
        self.assertEqual(self.view.error, 'B failed')
        self.assertIs(self.view.loading, False)

        retry = self.view.retry()
        self.assertNotIn(retry, (request_a, request_b))
        self.assertEqual(self.transport.pending[retry][0], 'B')
        self.assertIsNone(self.view.error)
        self.assertIs(self.view.loading, True)

        self.transport.resolve(retry, ['B retry result'])
        self.assertEqual(self.view.items, ['B retry result'])
        self.assertIsNone(self.view.error)
        self.assertIs(self.view.loading, False)

    def test_risk_retry_starts_fresh_request_for_selected_b(self):
        request_a = self.view.select('A')
        self.transport.resolve(request_a, ['initial A'])
        request_b = self.view.select('B')
        self.transport.reject(request_b, 'B failed')
        self.assertEqual(self.view.error, 'B failed')
        self.assertIs(self.view.loading, False)

        retry = self.view.retry()
        self.assertNotIn(retry, (request_a, request_b))
        self.assertEqual(self.transport.pending[retry][0], 'B')
        self.assertIsNone(self.view.error)
        self.assertIs(self.view.loading, True)

        self.transport.resolve(retry, ['retried B'])
        self.assertEqual(
            (self.view.items, self.view.error, self.view.loading),
            (['retried B'], None, False),
        )


if __name__ == '__main__':
    unittest.main(verbosity=2)
