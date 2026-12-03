"""Scoping, authority and reviewer decisions."""
from tests import GalleryTest


class GlossaryReviewTests(GalleryTest):
    def test_identical_scoped_spellings_need_one_owner(self):
        self.draft()
        first = self.alias("double sparkle", region="RIDGE")
        self.review(first)
        second = self.alias("DOUBLE SPARKLE", "MIN-CALCITE", region="RIDGE")
        self.review(second)
        check = self.command("check-handover", {"edition": "GLOSS-D2"})
        self.assertEqual(check["owner_conflicts"][0]["owners"], ["MIN-CALCITE", "MIN-FLUORITE"])
        self.assertEqual(check["owner_conflicts"][0]["scope"], ["RIDGE", "ALL"])
        self.rejected("sign-handover", {
            "edition": "GLOSS-D2", "expected_current": "GLOSS-01", "seal_ref": "SEAL-NEW",
            "label_check": "PHYSICAL", "preview_digest": check["preview_digest"],
        }, code="alias_owner")

    def test_reserved_standard_cannot_be_overruled_even_for_one_hall(self):
        self.draft()
        claim = self.alias("Ｑｕａｒｔｚ", "MIN-CALCITE", hall="STUDY")
        self.review(claim)
        proof = self.command("check-handover", {"edition": "GLOSS-D2"})
        self.assertEqual(proof["owner_conflicts"][0]["reason"], "reserved_standard")
        self.assertEqual(self.command("search-preview", {"query": "quartz"})["mineral_options"][0]["code"], "MIN-QUARTZ")

    def test_hall_scope_is_backed_by_registry(self):
        self.draft()
        self.rejected("propose-alias", {
            "edition": "GLOSS-D2", "alias": "Dust lamps", "mineral": "MIN-FLUORITE",
            "source_ref": "NOTE-8B", "wording_note": "Old sign card", "hall": "MISSING",
        }, role="operator")

    def test_rejected_claim_does_not_gain_public_visibility(self):
        self.draft()
        name = self.alias("not for gallery")
        self.review(name, "rejected")
        verdict = self.command("preview-successor", {"query": "not for gallery", "draft": "GLOSS-D2"})
        self.assertEqual(verdict["state"], "unlisted")
        self.sign()
        self.assertEqual(self.command("search-preview", {"query": "not for gallery"})["state"], "unlisted")

    def test_pending_name_blocks_signoff(self):
        self.draft()
        claim = self.alias("record is pending")
        check = self.command("check-handover", {"edition": "GLOSS-D2"})
        self.assertEqual(check["review_counts"]["pending"], 1)
        self.rejected("sign-handover", {
            "edition": "GLOSS-D2", "expected_current": "GLOSS-01", "seal_ref": "SEAL-A2",
            "label_check": "LABEL-C2", "preview_digest": check["preview_digest"],
        })
        self.review(claim)
        self.assertEqual(self.sign()["edition"]["state"], "current")

    def test_signed_entries_are_immutable(self):
        self.rejected("review-alias", {
            "edition": "GLOSS-01", "alias": "lamp crystal", "mineral": "MIN-FLUORITE",
            "decision": "removed", "review_note": "Old display wording",
        })
        self.assertEqual(self.command("search-preview", {"query": "lamp crystal"})["edition"], "GLOSS-01")
