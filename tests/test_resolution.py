"""Tokenization and visitor context rules under real dictionary versions."""
from tests import GalleryTest


class ResolutionTests(GalleryTest):
    def preview(self, phrase, **scope):
        return self.command("search-preview", {"query": phrase, **scope}, "viewer")

    def test_prefers_longest_claim_over_embedded_standard(self):
        self.draft()
        self.review(self.alias("quartz lantern"))
        self.sign()
        result = self.preview("Where is quartz lantern?")
        self.assertEqual(result["hits"][0]["accession"], "JG-F01")
        self.assertEqual(result["resolution"]["spans"][0]["pieces"], ["quartz", "lantern"])

    def test_never_guesses_owner_of_multi_region_term(self):
        ambiguous = self.preview("Glow Spar")
        self.assertEqual(ambiguous["state"], "ambiguous")
        self.assertEqual(ambiguous["resolution"]["missing_context"], ["region", "hall"])
        self.assertEqual({row["code"] for row in ambiguous["mineral_options"]}, {"MIN-FLUORITE", "MIN-QUARTZ"})
        self.assertFalse(ambiguous["hits"])

    def test_exact_caveat_uses_named_hall_for_visitor_slots(self):
        proper = self.preview("glow spar", region="COAST", hall="EAST-HALL")
        absent = self.preview("glow spar", region="RIDGE", hall="EAST-HALL")
        self.assertEqual(proper["hits"][0]["accession"], "JG-Q17")
        self.assertEqual(absent["state"], "unlisted")
        self.assertTrue(absent["resolution"]["spans"][0]["outside_context"])

    def test_chinese_names_are_found_in_unspaced_requests(self):
        query = self.preview("想看 钟 乳 石 在哪", hall="STUDY")
        self.assertEqual(query["hits"][0]["accession"], "JG-C08")
        self.assertEqual(query["resolution"]["spans"][0]["pieces"], ["钟", "乳", "石"])

    def test_roman_word_boundary_never_partially_shadows(self):
        uncited = self.preview("Quartzite")
        separate = self.preview("Quartz near the old sculpture")
        self.assertEqual(uncited["state"], "unlisted")
        self.assertEqual(separate["hits"][0]["mineral"], "MIN-QUARTZ")

    def test_retired_long_phrase_never_falls_back_to_live_short_word(self):
        self.draft()
        long = self.alias("quartz shadow")
        self.review(long)
        self.sign()
        self.command("open-glossary", {
            "edition": "GLOSS-D4", "title": "Restored forms", "predecessor": "GLOSS-D2",
        })
        self.review({**long, "edition": "GLOSS-D4"}, "removed")
        proof = self.command("check-handover", {"edition": "GLOSS-D4"})
        self.command("sign-handover", {
            "edition": "GLOSS-D4", "expected_current": "GLOSS-D2", "preview_digest": proof["preview_digest"],
            "seal_ref": "SEAL-D4", "label_check": "TAG-D4",
        })
        retired = self.preview("look for quartz shadow here")
        self.assertEqual(retired["state"], "unlisted")
        self.assertEqual(retired["resolution"]["retired_names"], ["quartz shadow"])

    def test_multiple_distinct_labels_require_visitor_resolution(self):
        query = self.preview("Quartz or Fluorite")
        self.assertEqual(query["state"], "ambiguous")
        self.assertEqual(query["resolution"]["missing_context"], ["mineral"])
        self.assertEqual(len(query["resolution"]["spans"]), 2)
