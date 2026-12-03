"""Specimen cards, capacity projection and actual public hall cycles."""
from tests import GalleryTest


class CatalogTests(GalleryTest):
    def test_storage_cards_are_not_visitor_hits(self):
        self.command("register-specimen", {
            "accession": "JG-QNEW", "mineral": "MIN-QUARTZ", "source_label": "East teaching tray",
            "loan_condition": "education", "acquisition_year": 1999,
        }, "operator")
        result = self.command("search-preview", {"query": "quartz"})
        self.assertEqual([r["accession"] for r in result["hits"]], ["JG-Q17"])
        self.assertEqual(result["availability"]["stored"], 1)

    def test_count_current_cabinets_with_latest_sequence(self):
        before = self.command("browse-cabinets", {"hall": "NORTH-HALL"})
        self.place(self.move())
        afterward = self.command("browse-cabinets", {"hall": "NORTH-HALL"})
        self.assertGreater(afterward["catalog_sequence"], before["catalog_sequence"])
        self.assertEqual(
            {r["code"]: r["occupied_slots"] for r in afterward["cabinets"]},
            {"CAB-A12": 0, "CAB-A20": 1},
        )

    def test_closed_hall_is_excluded_even_when_specimen_intact(self):
        before = self.command("search-preview", {"query": "lamp crystal"}, "viewer")
        closure = self.command("close-hall", {
            "hall": "NORTH-HALL", "ref": "CLOSE-01", "note": "Display lamps off", "because_of": "WORK-19",
        }, "operator")
        view = self.command("search-preview", {"query": "lamp crystal"}, "viewer")
        self.assertFalse(closure["open"])
        self.assertGreater(view["catalog_sequence"], before["catalog_sequence"])
        self.assertEqual(view["state"], "not_on_display")
        self.assertEqual(view["availability"]["hall_closed"], 1)
        self.assertEqual(self.command("specimen-history", {"accession": "JG-F01"})["card"]["status"], "display")

    def test_closure_reopen_only_once(self):
        self.command("close-hall", {
            "hall": "STUDY", "ref": "LOCK-ST", "note": "Study table protected", "because_of": "TEACH-09",
        })
        self.rejected("reopen-hall", {"ref": "LOCK-ST"}, role="operator", status=403)
        self.assertTrue(self.command("reopen-hall", {"ref": "LOCK-ST"})["open"])
        self.rejected("reopen-hall", {"ref": "LOCK-ST"})
        self.assertEqual(self.command("search-preview", {"query": "Calcite"})["state"], "hit")

    def test_new_standard_cannot_reassign_signed_nickname(self):
        self.rejected("register-mineral", {
            "code": "COPY-CRYS", "label": "Lamp crystal", "crystal_system": "trigonal", "group_label": "Test group",
        })
        current = self.command("search-preview", {"query": "lamp crystal"})
        self.assertEqual(current["mineral_options"][0]["code"], "MIN-FLUORITE")
