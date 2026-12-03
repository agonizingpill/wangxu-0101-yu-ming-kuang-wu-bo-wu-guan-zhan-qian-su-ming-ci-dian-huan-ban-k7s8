"""On-floor holds, occupied shelves and different-desk approval."""
from tests import GalleryTest


class CustodyTests(GalleryTest):
    def test_started_transfer_temporarily_removes_hit(self):
        move = self.move()
        candidate = self.command("search-preview", {"query": "fluorite"})
        self.assertEqual(candidate["state"], "not_on_display")
        self.assertEqual(candidate["availability"]["held"], 1)
        settled = self.place(move)
        self.assertEqual(settled["cabinet"], "CAB-A20")
        trace = self.command("inspect-move", {"move": move["move"]})
        self.assertEqual([item["status"] for item in trace["placement_history"]], ["stored", "held", "display", "held", "display"])

    def test_double_transit_and_origin_mismatch_abort(self):
        self.move()
        self.rejected("start-move", {
            "move": "MOVE-Q2", "accession": "JG-F01", "from_cabinet": "CAB-A12",
            "to_cabinet": "CAB-E02", "receipt": "TAG-SECOND",
        }, role="operator")
        self.assertEqual(self.command("browse-cabinets")["hold_count"], 1)

    def test_vacant_slot_is_rechecked_when_second_move_arrives(self):
        first = self.move()
        second = self.move(key="MOVE-Q2", accession="JG-Q17", origin="CAB-E02", receipt="TAG-SECOND")
        self.place(first)
        self.rejected("check-move", {
            "move": second["move"], "receipt": second["receipt"], "decision": "place", "note": "Second cabinet drop",
        })
        restored = self.place(second, action="return")
        self.assertEqual(restored["cabinet"], "CAB-E02")

    def test_education_loan_stays_on_education_floor(self):
        self.rejected("start-move", {
            "move": "MOVE-SPEC", "accession": "JG-C08", "from_cabinet": "CAB-S07",
            "to_cabinet": "CAB-A20", "receipt": "TEACH-TAG",
        }, role="operator")
        self.assertEqual(self.command("search-preview", {"query": "calcite"})["hits"][0]["hall"], "STUDY")

    def test_same_desk_or_mismatched_foil_cannot_release(self):
        move = self.move()
        good = {"move": move["move"], "receipt": move["receipt"], "decision": "place", "note": "Actual receipt reviewed"}
        self.rejected("check-move", good, role="operator", status=403)
        self.rejected("check-move", {**good, "receipt": "WRONG-FOIL"})
        self.assertEqual(self.command("inspect-move", {"move": move["move"]})["movement"]["status"], "transit")
        self.assertEqual(self.place(move)["status"], "placed")

    def test_unavailable_origin_can_send_the_return_to_storage(self):
        move = self.move()
        self.command("close-hall", {
            "hall": "NORTH-HALL", "ref": "CLOSE-N01", "note": "Flooded cabinet aisle", "because_of": "LIGHT-A",
        }, "operator")
        self.rejected("check-move", {
            "move": move["move"], "receipt": move["receipt"], "decision": "return", "note": "Back at old cabinet",
        })
        self.assertIsNone(self.place(move, action="return", store=True)["cabinet"])
        self.assertEqual(self.command("search-preview", {"query": "fluorite"})["availability"]["stored"], 1)
