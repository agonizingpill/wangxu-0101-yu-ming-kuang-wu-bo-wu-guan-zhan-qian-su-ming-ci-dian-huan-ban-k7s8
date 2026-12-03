"""Manifest reprint, compare and immutable successor control."""
from tests import GalleryTest


class PublicationTests(GalleryTest):
    def test_changed_physical_preview_invalidates_release(self):
        self.draft()
        old = self.command("check-handover", {"edition": "GLOSS-D2"})
        self.review(self.alias("sunny beam", "MIN-QUARTZ"))
        self.rejected("sign-handover", {
            "edition": "GLOSS-D2", "expected_current": "GLOSS-01", "seal_ref": "SEAL-STALE",
            "label_check": "LABEL-STALE", "preview_digest": old["preview_digest"],
        }, code="stale_manifest")
        revised = self.sign()
        self.assertIn("sunny beam", {term["alias"] for term in revised["handoff"]["manifest"]["terms"]})

    def test_parallel_draft_cannot_overwrite_successor(self):
        self.draft("GLOSS-D2")
        self.draft("GLOSS-D3")
        self.sign()
        self.rejected("preview-successor", {"query": "lamp crystal", "draft": "GLOSS-D3"})
        valid = self.command("edition-registry")["editions"]
        self.assertEqual([item["state"] for item in valid], ["draft", "current", "superseded"])

    def test_hash_links_to_prior_release(self):
        before = self.command("inspect-edition", {"edition": "GLOSS-01"})
        self.draft()
        after = self.sign()
        result = self.command("verify-handoff", {
            "edition": "GLOSS-D2", "content_digest": after["edition"]["content_digest"],
        })
        self.assertTrue(result["matches"])
        self.assertTrue(result["intact_chain"])
        self.assertEqual(after["handoff"]["previous_digest"], before["edition"]["content_digest"])

    def test_withdrawal_lists_only_corresponding_context(self):
        self.draft()
        self.review({
            "edition": "GLOSS-D2", "alias": "glow spar", "mineral": "MIN-QUARTZ",
            "region": "COAST", "hall": "EAST-HALL",
        }, "removed")
        delta = self.command("edition-delta", {"edition": "GLOSS-D2"})
        self.assertEqual([(a["alias"], a["region"]) for a in delta["removed"]], [("glow spar", "COAST")])
        self.assertFalse(delta["added"])
        self.sign()
        highland = self.command("search-preview", {"query": "glow spar", "region": "RIDGE", "hall": "NORTH-HALL"})
        coast = self.command("search-preview", {"query": "glow spar", "region": "COAST", "hall": "EAST-HALL"})
        self.assertEqual(highland["state"], "hit")
        self.assertEqual(coast["resolution"]["retired_names"], ["glow spar"])

    def test_reader_cannot_sign_handoff(self):
        self.draft()
        self.rejected("sign-handover", {"edition": "GLOSS-D2"}, role="viewer", code="forbidden", status=403)
        unchanged = self.command("search-preview", {"query": "fluorite"}, "viewer")
        self.assertEqual(unchanged["edition"], "GLOSS-01")
