import json
import unittest
from copy import deepcopy

import feature


def baseline_old_client(response):
    status, wire = response
    body = json.loads(wire)
    if status != 200 or set(body) != {"id", "title"}:
        raise ValueError((status, body))
    return body["title"]


class FeatureChecks(unittest.TestCase):
    def test_v2_returns_current_and_zero_ranks_as_integers(self):
        for item_id, title, rank in (
            ("current", "Current row", 3),
            ("zero", "Highest priority", 0),
        ):
            with self.subTest(item_id=item_id):
                status, wire = feature.get_item(item_id, {"X-Api-Version": "2"})
                body = json.loads(wire)
                self.assertEqual(status, 200)
                self.assertEqual(body, {"id": item_id, "title": title, "priority_rank": rank})
                self.assertIs(type(body["priority_rank"]), int)

    def test_v2_defaults_missing_and_null_rank_at_read_time(self):
        historic_before = deepcopy(feature.ROWS["historic"])
        null_before = deepcopy(feature.ROWS["null"])
        for item_id, title in (
            ("historic", "Imported before ranks"),
            ("null", "Migrated row"),
        ):
            with self.subTest(item_id=item_id, check="response"):
                status, wire = feature.get_item(item_id, {"X-Api-Version": "2"})
                body = json.loads(wire)
                self.assertEqual(status, 200)
                self.assertEqual(body, {"id": item_id, "title": title, "priority_rank": 5})
                self.assertIs(type(body["priority_rank"]), int)

        with self.subTest(item_id="historic", check="storage"):
            self.assertEqual(feature.ROWS["historic"], historic_before)
            self.assertNotIn("rank", feature.ROWS["historic"])
        with self.subTest(item_id="null", check="storage"):
            self.assertEqual(feature.ROWS["null"], null_before)
            self.assertIsNone(feature.ROWS["null"]["rank"])

    def test_strict_v1_survives_alternating_same_item_requests(self):
        requests = (
            (),
            ({"X-Api-Version": "2"},),
            ({"X-Api-Version": "1"},),
            ({"X-Api-Version": "2"},),
            ({},),
            (),
        )
        expected = {"id": "current", "title": "Current row"}
        for step, args in enumerate(requests, 1):
            with self.subTest(step=step, args=args):
                response = feature.get_item("current", *args)
                status, wire = response
                body = json.loads(wire)
                self.assertEqual(status, 200)
                if step in (2, 4):
                    self.assertEqual({key: body[key] for key in expected}, expected)
                else:
                    self.assertEqual(body, expected)
                    self.assertEqual(baseline_old_client(response), "Current row")

    def test_mixed_traffic_keeps_missing_item_status_and_envelope(self):
        requests = (
            ("current", (), 200),
            ("missing-item", ({"X-Api-Version": "2"},), 404),
            ("current", ({"X-Api-Version": "2"},), 200),
            ("missing-item", ({"X-Api-Version": "1"},), 404),
            ("historic", ({"X-Api-Version": "2"},), 200),
            ("missing-item", (), 404),
        )
        for step, (item_id, args, expected_status) in enumerate(requests, 1):
            with self.subTest(step=step, item_id=item_id, args=args):
                status, wire = feature.get_item(item_id, *args)
                body = json.loads(wire)
                self.assertEqual(status, expected_status)
                if expected_status == 404:
                    self.assertEqual(body, {"error": "not_found"})
                else:
                    self.assertEqual(body["id"], item_id)


if __name__ == "__main__":
    unittest.main(verbosity=2)
