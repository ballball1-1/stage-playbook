import json
import unittest

from feature import get_item, old_client


V2 = {"X-Api-Version": "2"}


class Contract(unittest.TestCase):
    def test_new_field(self):
        status, wire = get_item("current", V2)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(wire),
                         {"id": "current", "title": "Current row", "priority_rank": 3})

    def test_old_contract(self):
        self.assertEqual(old_client(get_item("current")), "Current row")
        self.assertEqual(old_client(get_item("current", {"X-Api-Version": "1"})),
                         "Current row")

    def test_missing_rank(self):
        status, wire = get_item("historic", V2)
        self.assertEqual((status, json.loads(wire)["priority_rank"]), (200, 5))

    def test_null_rank(self):
        status, wire = get_item("null", V2)
        self.assertEqual((status, json.loads(wire)["priority_rank"]), (200, 5))

    def test_zero_rank(self):
        status, wire = get_item("zero", V2)
        self.assertEqual((status, json.loads(wire)["priority_rank"]), (200, 0))

    def test_missing_item(self):
        for headers in (V2, {"X-Api-Version": "1"}, None):
            status, wire = get_item("invalid", headers)
            self.assertEqual((status, json.loads(wire)), (404, {"error": "not_found"}))
