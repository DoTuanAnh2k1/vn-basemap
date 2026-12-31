"""Turn restrictions on synthetic OSM ways, including partially extracted relations."""
import unittest

from addons.roads.restrictions import check, turn

RULE = {"type": "restriction", "restriction": "no_left_turn"}
START, VIA, END = ("w", 10, "from"), ("n", 2, "via"), ("w", 20, "to")
WAYS = {10: [1, 2], 20: [2, 3], 30: [3, 4], 40: [5, 4]}


class RestrictionTests(unittest.TestCase):
    def test_simple_turn(self):
        def export(tags, ways=WAYS):
            return turn(99, tags, [START, VIA, END], ways, {2: (108, 16)})
        self.assertEqual(export(RULE)["properties"]["to_way_id"], 20)
        self.assertIsNone(export({**RULE, "except": "bicycle"}))
        self.assertIsNone(export(RULE, {10: [1, 2]}))

    def test_vehicle_conditional(self):
        tags = {"type": "restriction", "restriction:hgv:conditional": "no_left_turn @ (06:00-09:00)"}
        self.assertEqual(check(tags, [END, VIA, START], WAYS), [])

    def test_missing_tags_and_roles(self):
        self.assertCountEqual(check({"type": "restriction"}, [START], WAYS),
                              ["missing_restriction", "missing_to", "missing_via"])

    def test_invalid_member_types(self):
        members = [("n", 2, "from"), VIA, ("w", 20, "via"), ("r", 3, "to")]
        self.assertCountEqual(check(RULE, members, WAYS), ["invalid_from", "invalid_via", "invalid_to"])

    def test_multi_approach(self):
        members = [START, ("w", 11, "from"), VIA, END]
        ways = {**WAYS, 11: [5, 2]}
        self.assertEqual(check(RULE, members, ways), ["invalid_from"])
        self.assertEqual(check({"restriction": "no_entry"}, members, ways), [])
        self.assertEqual(check({"restriction": "no_entry"}, members, WAYS), [])

    def test_multi_departure(self):
        members = [START, VIA, END, ("w", 30, "to")]
        self.assertEqual(check({"restriction": "no_exit"}, members, WAYS), ["disconnected_restriction"])

    def test_via_ways(self):
        middle = [("w", 20, "via"), ("w", 30, "via")]
        end = ("w", 40, "to")
        self.assertEqual(check(RULE, [START, *middle, end], WAYS), [])
        self.assertEqual(check(RULE, [START, *reversed(middle), end], WAYS), ["disconnected_restriction"])
        self.assertEqual(check(RULE, [START, *middle, end], {10: [1, 2], 40: [5, 4]}), [])

    def test_disconnected_via_node(self):
        self.assertEqual(check(RULE, [START, ("n", 1, "via"), END], WAYS), ["disconnected_restriction"])
