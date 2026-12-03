"""Chain-wide slip re-verification: edition replay, poison evidence, ordering,
idempotent print retries and the evidence-incomplete re-search prompt."""
from tests import GalleryTest


class SlipRecheckTests(GalleryTest):
    def locate_ctx(self, ref="FIND-001", query="lamp crystal", **scope):
        body = {"request_id": ref, "query": query}
        body.update(scope)
        return self.command("search", body, "viewer")

    def issue(self, request_id="FIND-001", accession="JG-F01", slip_ref="DIR-005"):
        return self.command("print-directions", {
            "request_id": request_id, "accession": accession, "slip_ref": slip_ref,
        }, "operator")

    def recheck(self, request_id="FIND-001", command="query-slip", role="operator", **extra):
        return self.command(command, {"request_id": request_id, **extra}, role)

    def sign_chain(self, code, expected_current, seal_ref):
        check = self.command("check-handover", {"edition": code})
        return self.command("sign-handover", {
            "edition": code, "expected_current": expected_current,
            "seal_ref": seal_ref, "label_check": f"LABEL-{seal_ref[5:]}",
            "preview_digest": check["preview_digest"],
        })

    def remove_claim(self, edition, alias, mineral, **scope):
        claim = {"edition": edition, "alias": alias, "mineral": mineral, **scope}
        return self.review({**claim}, "removed")

    def redirect_claim(self, edition, alias, mineral, **scope):
        claim = self.alias(alias, mineral=mineral, edition=edition, **scope)
        self.review(claim)
        return claim

    # -- The headline rule: unaffected editions no longer force reprints --------

    def test_unaffected_edition_keeps_old_lookup_and_directions_usable(self):
        self.locate_ctx()
        issued = self.issue()
        self.assertTrue(issued["still_current"])

        self.draft()  # GLOSS-D2 copies every accepted GLOSS-01 term unchanged
        self.sign()

        verdict = self.recheck()
        self.assertEqual(verdict["verdict"], "valid")
        self.assertTrue(verdict["valid"])
        self.assertTrue(verdict["still_valid"])
        self.assertTrue(verdict["lookup_printable"])
        self.assertTrue(verdict["directions_usable"])
        self.assertTrue(verdict["evidence_complete"])
        self.assertEqual(verdict["action"], "keep_existing_slip")
        self.assertEqual(verdict["findings"], [])
        self.assertEqual(verdict["reason_codes"], [])

        # The original question, region and hall are handed back verbatim.
        original = verdict["original"]
        self.assertEqual(original["request_id"], "FIND-001")
        self.assertEqual(original["query"], "lamp crystal")
        self.assertEqual((original["region"], original["hall"]), ("GLOBAL", "ALL"))
        self.assertEqual(original["edition"], "GLOSS-01")
        self.assertEqual(original["result"]["hits"][0]["cabinet"], "CAB-A12")
        self.assertEqual(verdict["slip"]["slip_ref"], "DIR-005")
        self.assertEqual(verdict["anchor"], {
            "mineral": "MIN-FLUORITE", "accession": "JG-F01",
            "cabinet": "CAB-A12", "hall": "NORTH-HALL",
        })
        self.assertEqual([(c["edition"], c["check"]) for c in verdict["chain"]],
                         [("GLOSS-01", "ok"), ("GLOSS-D2", "ok")])
        self.assertTrue(all(c["owners"] == ["MIN-FLUORITE"] for c in verdict["chain"]))

        # The strict live projection still reports the edition gap, while the
        # chain re-verification certifies the old slip as usable.
        strict = self.command("read-directions", {"request_id": "FIND-001"}, "viewer")
        self.assertFalse(strict["still_current"])

    def test_every_query_alias_reaches_the_same_audit(self):
        self.locate_ctx()
        self.issue()
        self.draft()
        self.sign()
        for name in ("query-slip", "read-slip", "query-lookup", "read-lookup",
                     "slip-recheck", "recheck-slip", "audit-slip", "lookup-evidence"):
            result = self.command(name, {"request_id": "FIND-001"}, "viewer")
            self.assertTrue(result["valid"], msg=name)
            self.assertEqual(result["original"]["query"], "lamp crystal", msg=name)

    def test_explicit_region_and_hall_are_replayed_per_edition(self):
        self.locate_ctx("FIND-CTX", "glow spar", region="RIDGE", hall="NORTH-HALL")
        self.issue("FIND-CTX", "JG-F01", "DIR-CTX")
        verdict = self.recheck("FIND-CTX")
        self.assertTrue(verdict["valid"])
        self.assertEqual((verdict["region"], verdict["hall"]), ("RIDGE", "NORTH-HALL"))
        self.assertEqual(verdict["chain"][0]["owners"], ["MIN-FLUORITE"])
        self.assertEqual(verdict["physical"]["targets"][0]["hall"], "NORTH-HALL")

    # -- Permanent poison: dictionary events, even after recovery ---------------

    def test_redirect_in_a_later_edition_voids_the_old_slip_forever(self):
        self.locate_ctx()
        self.issue()
        self.draft()
        self.remove_claim("GLOSS-D2", "lamp crystal", "MIN-FLUORITE")
        self.redirect_claim("GLOSS-D2", "lamp crystal", "MIN-QUARTZ")
        self.sign()

        verdict = self.recheck()
        self.assertEqual(verdict["verdict"], "invalid")
        self.assertFalse(verdict["valid"])
        self.assertFalse(verdict["directions_usable"])
        self.assertTrue(verdict["requires_fresh_search"])
        self.assertEqual(verdict["action"], "fresh_search_required")
        self.assertEqual(verdict["reason_codes"], ["edition_redirect"])
        finding = verdict["findings"][0]
        self.assertEqual(finding["code"], "edition_redirect")
        self.assertEqual(finding["edition"], "GLOSS-D2")
        self.assertEqual(finding["expected_mineral"], "MIN-FLUORITE")
        self.assertEqual(finding["observed_owners"], ["MIN-QUARTZ"])
        self.assertEqual(
            [(c["edition"], c["check"]) for c in verdict["chain"]],
            [("GLOSS-01", "ok"), ("GLOSS-D2", "redirect")],
        )

        # Restore the original ownership in a third edition: the historical
        # redirect remains in the evidence chain and the old slip stays void.
        self.command("open-glossary", {
            "edition": "GLOSS-D3", "title": "Restored labels", "predecessor": "GLOSS-D2",
        })
        self.remove_claim("GLOSS-D3", "lamp crystal", "MIN-QUARTZ")
        self.redirect_claim("GLOSS-D3", "lamp crystal", "MIN-FLUORITE")
        self.sign_chain("GLOSS-D3", "GLOSS-D2", "SEAL-C3")

        restored = self.recheck()
        self.assertEqual(restored["verdict"], "invalid")
        codes = [f["code"] for f in restored["findings"] if f["category"] == "glossary"]
        self.assertEqual(codes, ["edition_redirect"])
        self.assertEqual(
            [(c["edition"], c["check"]) for c in restored["chain"]],
            [("GLOSS-01", "ok"), ("GLOSS-D2", "redirect"), ("GLOSS-D3", "ok")],
        )

    def test_unrecognized_after_retirement_voids_even_if_name_returns(self):
        self.locate_ctx()
        self.issue()
        self.draft()
        self.remove_claim("GLOSS-D2", "lamp crystal", "MIN-FLUORITE")
        self.sign()

        verdict = self.recheck()
        self.assertEqual(verdict["reason_codes"], ["edition_unrecognized"])
        check = verdict["chain"][1]
        self.assertEqual(check["check"], "unrecognized")
        self.assertEqual(check["owners"], [])
        self.assertEqual(check["retired_names"], ["lamp crystal"])

        self.command("open-glossary", {
            "edition": "GLOSS-D3", "title": "Name restored", "predecessor": "GLOSS-D2",
        })
        self.redirect_claim("GLOSS-D3", "lamp crystal", "MIN-FLUORITE")
        self.sign_chain("GLOSS-D3", "GLOSS-D2", "SEAL-D3")

        again = self.recheck()
        self.assertEqual(again["verdict"], "invalid")
        self.assertIn("edition_unrecognized", again["reason_codes"])
        self.assertEqual(
            [c["check"] for c in again["chain"]], ["ok", "unrecognized", "ok"],
        )

    def test_ambiguity_introduced_by_later_edition_voids_the_slip(self):
        self.locate_ctx("FIND-AMB2", "lamp crystal glow spar", region="RIDGE", hall="NORTH-HALL")
        self.issue("FIND-AMB2", "JG-F01", "DIR-AMB")
        self.draft()
        self.remove_claim("GLOSS-D2", "glow spar", "MIN-FLUORITE",
                          region="RIDGE", hall="NORTH-HALL")
        self.redirect_claim("GLOSS-D2", "glow spar", "MIN-QUARTZ",
                            region="RIDGE", hall="NORTH-HALL")
        self.sign()

        verdict = self.recheck("FIND-AMB2")
        self.assertEqual(verdict["reason_codes"], ["edition_ambiguous"])
        ambiguous = [c for c in verdict["chain"] if c["edition"] == "GLOSS-D2"][0]
        self.assertEqual(ambiguous["check"], "ambiguous")
        self.assertEqual(set(ambiguous["owners"]), {"MIN-FLUORITE", "MIN-QUARTZ"})

    # -- Permanent physical poison: moves and closures, even after recovery ------

    def test_cabinet_move_voids_old_slip_even_after_moving_back(self):
        self.locate_ctx()
        self.issue()
        first = self.move()
        self.place(first)  # JG-F01 now displayed at CAB-A20

        verdict = self.recheck()
        self.assertEqual(verdict["reason_codes"], ["cabinet_move"])
        finding = verdict["findings"][0]
        self.assertEqual(finding["accession"], "JG-F01")
        self.assertEqual(finding["move"], "MOVE-Q1")
        self.assertEqual(finding["from_cabinet"], "CAB-A12")
        self.assertEqual(finding["to_cabinet"], "CAB-A20")
        self.assertGreater(finding["sequence"], 3)
        self.assertFalse(finding["returned_to_original"])

        back = self.move(key="MOVE-BACK", origin="CAB-A20", destination="CAB-A12",
                         receipt="TICKET-B2")
        self.place(back)

        recovered = self.recheck()
        self.assertEqual(recovered["verdict"], "invalid")
        moves = [f for f in recovered["findings"] if f["code"] == "cabinet_move"]
        self.assertEqual([m["move"] for m in moves], ["MOVE-Q1", "MOVE-BACK"])
        self.assertTrue(moves[1]["returned_to_original"])
        self.assertEqual(recovered["physical"]["targets"][0]["cabinet"], "CAB-A12")
        self.assertEqual(recovered["physical"]["targets"][0]["hall"], "NORTH-HALL")

    def test_transit_move_alone_is_already_invalidation_evidence(self):
        self.locate_ctx()
        self.issue()
        self.move()  # started but not yet checked: specimen is held in transit
        verdict = self.recheck()
        self.assertEqual(verdict["reason_codes"], ["cabinet_move"])
        self.assertEqual(verdict["findings"][0]["move_status"], "transit")

    def test_hall_closure_voids_old_slip_even_after_reopening(self):
        self.locate_ctx()
        self.issue()
        self.command("close-hall", {
            "hall": "NORTH-HALL", "ref": "CLOSE-01",
            "note": "Display lamps off for aisle works", "because_of": "WORK-19",
        }, "operator")

        closed = self.recheck()
        self.assertEqual(closed["reason_codes"], ["hall_closed"])
        finding = closed["findings"][0]
        self.assertEqual(finding["hall"], "NORTH-HALL")
        self.assertEqual(finding["closure_ref"], "CLOSE-01")
        self.assertFalse(finding["reopened"])
        self.assertGreater(finding["sequence"],
                           closed["physical"]["targets"][0]["baseline_sequence"])

        self.command("reopen-hall", {"ref": "CLOSE-01"})
        reopened = self.recheck()
        self.assertEqual(reopened["verdict"], "invalid")
        closure = [f for f in reopened["findings"] if f["code"] == "hall_closed"][0]
        self.assertTrue(closure["reopened"])
        self.assertIsNotNone(closure["reopen_sequence"])

    def test_unrelated_other_specimen_move_does_not_poison_this_slip(self):
        self.locate_ctx("FIND-F", "lamp crystal")
        self.issue("FIND-F", "JG-F01", "DIR-F")
        # Move a different specimen (JG-Q17, East hall) into a free North
        # cabinet.  The audited slip line concerns JG-F01 / CAB-A12 only.
        other = self.move(key="MOVE-Q17", accession="JG-Q17", origin="CAB-E02",
                          destination="CAB-A20", receipt="TICKET-Q17")
        self.place(other)
        verdict = self.recheck("FIND-F")
        self.assertTrue(verdict["valid"], msg=verdict["findings"])
        self.assertEqual(verdict["reason_codes"], [])
        self.assertEqual([t["accession"] for t in verdict["physical"]["targets"]], ["JG-F01"])

    # -- Effective ordering for simultaneous submissions ----------------------

    def test_events_are_judged_by_effective_sequence_not_submission_wall_clock(self):
        self.locate_ctx()
        self.issue()
        baseline = self.recheck()["physical"]["targets"][0]["baseline_sequence"]

        # Four mutations are submitted back-to-back (same-second timestamps);
        # the shared monotonic sequence/chain coordinates still order them.
        move = self.move()
        self.place(move)
        self.command("close-hall", {
            "hall": "NORTH-HALL", "ref": "CLOSE-RACE",
            "note": "Concurrent aisle maintenance", "because_of": "RACE-1",
        }, "operator")
        self.draft("GLOSS-RACE")
        self.sign_chain("GLOSS-RACE", "GLOSS-01", "SEAL-RACE")

        verdict = self.recheck()
        codes = verdict["reason_codes"]
        self.assertIn("cabinet_move", codes)
        self.assertIn("hall_closed", codes)
        # The unaffected draft signed without term changes adds no edition
        # finding; the physical evidence carries strictly ordered sequences.
        move_finding = [f for f in verdict["findings"] if f["code"] == "cabinet_move"][0]
        closure_finding = [f for f in verdict["findings"] if f["code"] == "hall_closed"][0]
        self.assertGreater(move_finding["sequence"], baseline)
        self.assertGreater(closure_finding["sequence"], baseline)
        self.assertGreater(closure_finding["sequence"], move_finding["sequence"])
        chain_ids = [c["edition"] for c in verdict["chain"]]
        self.assertEqual(chain_ids, ["GLOSS-01", "GLOSS-RACE"])
        self.assertEqual([c["check"] for c in verdict["chain"]], ["ok", "ok"])

    # -- Print timeout retries are idempotent -----------------------------------

    def test_print_timeout_retry_returns_the_same_slip_without_new_row(self):
        self.locate_ctx()
        first = self.issue()
        self.assertEqual(self.count("visitor_referrals"), 1)

        # The client timed out and retries the identical print request.
        retry = self.issue()
        self.assertEqual(self.count("visitor_referrals"), 1)
        self.assertEqual(retry["slip"]["slip_ref"], first["slip"]["slip_ref"])
        self.assertEqual(retry["slip"]["request_id"], "FIND-001")
        self.assertEqual(retry["slip"]["accession"], "JG-F01")

        # A retry that carries different direction lines is a conflict, not a
        # second slip.
        self.rejected("print-directions", {
            "request_id": "FIND-001", "accession": "JG-F01", "slip_ref": "DIR-DIFFERENT",
        }, role="operator", code="slip_already_issued", status=409)
        self.assertEqual(self.count("visitor_referrals"), 1)

    def test_keyed_print_retry_replays_stored_result(self):
        self.locate_ctx()
        body = {"request_id": "FIND-001", "accession": "JG-F01", "slip_ref": "DIR-KEY"}
        first = self.command("print-directions", body, "operator", key="PRINT-KEY-1")
        retry = self.command("print-directions", body, "operator", key="PRINT-KEY-1")
        self.assertEqual(retry, first)
        self.assertEqual(self.count("visitor_referrals"), 1)

    # -- The query interface always returns the original slip; incomplete
    # evidence prompts a fresh search -------------------------------------------

    def test_unknown_request_is_a_404(self):
        self.rejected("query-slip", {"request_id": "MISSING"}, role="operator", status=404)

    def test_ambiguous_original_has_no_unique_mineral_and_prompts_requery(self):
        self.command("search", {"request_id": "FIND-AMB", "query": "Glow Spar"}, "viewer")
        verdict = self.recheck("FIND-AMB")
        self.assertEqual(verdict["verdict"], "evidence_incomplete")
        self.assertFalse(verdict["evidence_complete"])
        self.assertFalse(verdict["valid"])
        self.assertEqual(verdict["action"], "requery_with_context")
        self.assertTrue(verdict["requires_fresh_search"])
        self.assertIn("re", verdict["prompt"].lower())
        self.assertEqual(
            [gap["code"] for gap in verdict["evidence_gaps"]],
            ["original_without_unique_mineral"],
        )
        # The original slip is still handed back with the clarification options.
        self.assertEqual(verdict["original"]["query"], "Glow Spar")
        self.assertEqual(
            verdict["original"]["result"]["resolution"]["missing_context"],
            ["region", "hall"],
        )
        self.assertIsNone(verdict["anchor"])

    def test_audit_accepts_slip_ref_as_alternative_key(self):
        self.locate_ctx()
        self.issue(slip_ref="DIR-ALT")
        result = self.command("query-slip", {"slip_ref": "DIR-ALT"}, "operator")
        self.assertEqual(result["request_id"], "FIND-001")
        self.assertTrue(result["valid"])

    def test_audit_is_available_to_all_desk_roles(self):
        self.locate_ctx()
        self.issue()
        for role in ("admin", "operator", "viewer"):
            result = self.command("query-slip", {"request_id": "FIND-001"}, role)
            self.assertTrue(result["valid"], msg=role)
