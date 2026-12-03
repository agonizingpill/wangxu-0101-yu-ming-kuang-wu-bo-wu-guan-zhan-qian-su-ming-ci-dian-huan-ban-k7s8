"""Dry run, consistent replay and re-check against physical evidence."""
from tests import GalleryTest


class VisitorDeskTests(GalleryTest):
    def locate(self, ref="FIND-001", query="lamp crystal", **extra):
        return self.command("search", {"request_id": ref, "query": query, **extra}, "viewer")

    def directions(self, request_id="FIND-001", accession="JG-F01"):
        return self.command("print-directions", {
            "request_id": request_id, "accession": accession, "slip_ref": "DIR-005",
        }, "operator")

    def test_preview_does_not_create_a_visit_receipt(self):
        self.assertEqual(self.count("label_lookups"), 0)
        preview = self.command("search-preview", {"query": "lamp crystal"}, "viewer")
        self.assertTrue(preview["preview"])
        self.assertEqual(self.count("label_lookups"), 0)
        action = self.locate()
        self.assertEqual(action["hits"], preview["hits"])
        self.assertEqual(self.count("lookup_hits"), 1)

    def test_original_request_replays_original_location(self):
        opening = self.locate()
        self.place(self.move())
        replay = self.locate()
        self.assertEqual(replay, opening)
        self.assertEqual(self.locate("FIND-002")["hits"][0]["cabinet"], "CAB-A20")
        record = self.command("read-search", {"request_id": "FIND-001"}, "operator")
        self.assertTrue(record["requires_fresh_search"])

    def test_same_receipt_number_cannot_mean_different_phrase(self):
        self.locate()
        self.rejected("search", {"request_id": "FIND-001", "query": "calcite"}, role="viewer")
        self.assertEqual(self.count("label_lookups"), 1)

    def test_old_edition_rejects_new_search_with_asserted_version(self):
        self.draft()
        self.sign()
        self.rejected("search", {
            "request_id": "FIND-021", "query": "calcite", "expected_edition": "GLOSS-01",
        }, role="viewer", code="stale_edition")
        self.assertEqual(self.count("label_lookups"), 0)

    def test_held_specimen_cannot_print_old_directions(self):
        self.locate()
        self.move()
        self.rejected("print-directions", {
            "request_id": "FIND-001", "accession": "JG-F01", "slip_ref": "DIR-317",
        }, role="operator", code="stale_cabinet")
        self.assertEqual(self.count("visitor_referrals"), 0)

    def test_historical_directions_preserved_but_visibly_stale(self):
        self.locate()
        issued = self.directions()
        self.assertTrue(issued["still_current"])
        self.draft()
        self.sign()
        archived = self.command("read-directions", {"request_id": "FIND-001"}, "viewer")
        self.assertFalse(archived["still_current"])
        self.assertEqual(archived["slip"], issued["slip"])

    def test_outside_receipt_accession_is_refused(self):
        self.locate()
        self.rejected("print-directions", {
            "request_id": "FIND-001", "accession": "JG-Q17", "slip_ref": "DIR-Q17",
        }, role="operator")
        self.assertEqual(self.count("visitor_referrals"), 0)
