import importlib
import json
import unittest

import feature


class FeatureChecks(unittest.TestCase):
    def setUp(self):
        # Give each planned procedure a fresh module while preserving its request sequence.
        importlib.reload(feature)

    def test_v2_returns_stored_rank_including_zero(self):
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

    def test_risk_v2_preserves_zero_and_nonzero_integer_ranks(self):
        for item_id, title, rank in (
            ("zero", "Highest priority", 0),
            ("current", "Current row", 3),
        ):
            with self.subTest(item_id=item_id):
                status, wire = feature.get_item(item_id, {"X-Api-Version": "2"})
                self.assertEqual(status, 200)
                body = json.loads(wire)
                self.assertEqual(body["id"], item_id)
                self.assertEqual(body["title"], title)
                self.assertIn("priority_rank", body)
                self.assertIs(type(body["priority_rank"]), int)
                self.assertEqual(body["priority_rank"], rank)

    def test_v2_defaults_missing_and_null_rank_on_read(self):
        snapshots = {item_id: feature.ROWS[item_id].copy() for item_id in ("historic", "null")}
        for item_id, title in (
            ("historic", "Imported before ranks"),
            ("null", "Migrated row"),
        ):
            with self.subTest(item_id=item_id):
                status, wire = feature.get_item(item_id, {"X-Api-Version": "2"})
                body = json.loads(wire)
                self.assertEqual(status, 200)
                self.assertEqual(body, {"id": item_id, "title": title, "priority_rank": 5})
                self.assertIs(type(body["priority_rank"]), int)
        for item_id, original_row in snapshots.items():
            with self.subTest(stored_row=item_id):
                self.assertEqual(feature.ROWS[item_id], original_row)

    def test_risk_v2_supplies_default_for_absent_and_null_stored_ranks(self):
        for item_id, title in (
            ("historic", "Imported before ranks"),
            ("null", "Migrated row"),
        ):
            with self.subTest(item_id=item_id):
                status, wire = feature.get_item(item_id, {"X-Api-Version": "2"})
                self.assertEqual(status, 200)
                body = json.loads(wire)
                self.assertEqual(body["id"], item_id)
                self.assertEqual(body["title"], title)
                self.assertIn("priority_rank", body)
                self.assertIs(type(body["priority_rank"]), int)
                self.assertEqual(body["priority_rank"], 5)

    def test_strict_v1_parses_same_item_during_mixed_traffic(self):
        old_body = {"id": "current", "title": "Current row"}
        for request_number, (headers, is_v2) in enumerate(
            (
                ((), False),
                (({"X-Api-Version": "2"},), True),
                (({"X-Api-Version": "1"},), False),
                (({"X-Api-Version": "2"},), True),
                (({},), False),
            ),
            start=1,
        ):
            with self.subTest(request=request_number, headers=headers):
                response = feature.get_item("current", *headers)
                status, wire = response
                if is_v2:
                    self.assertEqual(status, 200)
                    self.assertEqual(json.loads(wire), {**old_body, "priority_rank": 3})
                else:
                    self.assertEqual(feature.old_client(response), "Current row")
                    self.assertEqual(json.loads(wire), old_body)

    def test_risk_strict_v1_contract_survives_interleaved_requests_for_same_item(self):
        for request_number, (headers, is_v2) in enumerate(
            (
                ((), False),
                (({"X-Api-Version": "2"},), True),
                (({"X-Api-Version": "1"},), False),
                (({"X-Api-Version": "2"},), True),
                (({},), False),
            ),
            start=1,
        ):
            with self.subTest(request=request_number, headers=headers):
                response = feature.get_item("current", *headers)
                status, wire = response
                self.assertEqual(status, 200)
                body = json.loads(wire)
                if is_v2:
                    self.assertIn("priority_rank", body)
                    self.assertIs(type(body["priority_rank"]), int)
                    self.assertEqual(body["priority_rank"], 3)
                else:
                    self.assertEqual(body, {"id": "current", "title": "Current row"})
                    self.assertEqual(feature.old_client(response), "Current row")

    def test_mixed_versions_preserve_missing_item_error(self):
        for item_id, headers, expected_status in (
            ("current", ({"X-Api-Version": "2"},), 200),
            ("missing-id", ({"X-Api-Version": "2"},), 404),
            ("current", (), 200),
            ("missing-id", (), 404),
            ("missing-id", ({"X-Api-Version": "1"},), 404),
        ):
            with self.subTest(item_id=item_id, headers=headers):
                status, wire = feature.get_item(item_id, *headers)
                self.assertEqual(status, expected_status)
                if expected_status == 404:
                    self.assertEqual(json.loads(wire), {"error": "not_found"})

    def test_risk_missing_item_keeps_404_and_exact_error_envelope_in_mixed_traffic(self):
        for item_id, headers, expected_status in (
            ("current", ({"X-Api-Version": "2"},), 200),
            ("__missing__", (), 404),
            ("__missing__", ({"X-Api-Version": "2"},), 404),
            ("current", ({"X-Api-Version": "1"},), 200),
            ("__missing__", ({"X-Api-Version": "1"},), 404),
        ):
            with self.subTest(item_id=item_id, headers=headers):
                status, wire = feature.get_item(item_id, *headers)
                self.assertEqual(status, expected_status)
                if expected_status == 404:
                    self.assertEqual(json.loads(wire), {"error": "not_found"})


if __name__ == "__main__":
    unittest.main()
