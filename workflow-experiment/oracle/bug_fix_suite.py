import unittest

from bug_fix import FilterView, Transport


class Contract(unittest.TestCase):
    def setUp(self):
        self.transport = Transport()
        self.view = FilterView(self.transport)

    def test_stale_success(self):
        old = self.view.select("A")
        current = self.view.select("B")
        self.transport.resolve(current, ["B"])
        self.transport.resolve(old, ["A"])
        self.assertEqual(self.view.items, ["B"])

    def test_same_key_again(self):
        old = self.view.select("A")
        self.view.select("B")
        current = self.view.select("A")
        self.transport.resolve(current, ["fresh"])
        self.transport.resolve(old, ["old"])
        self.assertEqual(self.view.items, ["fresh"])

    def test_stale_error(self):
        old = self.view.select("A")
        current = self.view.select("B")
        self.transport.reject(old, "old error")
        self.assertEqual((self.view.error, self.view.loading), (None, True))
        self.transport.resolve(current, ["B"])
        self.assertEqual(self.view.items, ["B"])

    def test_current_failure(self):
        request = self.view.select("B")
        self.transport.reject(request, "current error")
        self.assertEqual((self.view.error, self.view.loading), ("current error", False))

    def test_retry_filter(self):
        request = self.view.select("B")
        self.transport.reject(request, "retry me")
        retry = self.view.retry()
        self.assertNotEqual(request, retry)
        self.assertEqual(self.transport.pending[retry][0], "B")
        self.assertEqual(self.view.error, None)
        self.transport.resolve(retry, ["works"])
        self.assertEqual((self.view.items, self.view.loading), (["works"], False))
