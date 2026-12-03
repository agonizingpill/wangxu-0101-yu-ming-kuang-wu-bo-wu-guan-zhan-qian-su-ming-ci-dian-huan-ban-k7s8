"""Re-verify a recorded desk lookup across every signed glossary edition.

A dictionary reissue must not force the front desk to reprint every old slip
blanket-wise.  For a recorded 查单 (``label_lookups``) the desk replays the
*original* phrase together with the *original* region and hall against every
signed edition on the predecessor chain starting at the edition under which
the lookup was made.

An old slip stays good only when every one of those editions still points
uniquely at the original mineral and the anchored specimen has neither moved
cabinet nor had its hall closed after the lookup.  A redirect, ambiguity,
non-recognition, cabinet move or hall closure is recorded as permanent
invalidation evidence: even if the dictionary is restored, the cabinet
accepted again or the hall reopened, the old slip remains void and a fresh
lookup is required.

All ordering uses the domain's effective coordinates -- glossary predecessor
lineage for signings and the shared ``catalog_operations.sequence`` space for
moves and closures -- never wall-clock submission time, so events submitted
in the same instant are judged by their committed effective order.
"""
import json

from runtime.errors import BusinessError

from domain import cabinet_catalog as catalog, glossary, label_resolution, museum_types as types


VERDICT_VALID = "valid"
VERDICT_VOID = "invalid"
VERDICT_INCOMPLETE = "evidence_incomplete"

CHECK_OK = "ok"
CHECK_REDIRECT = "redirect"
CHECK_AMBIGUOUS = "ambiguous"
CHECK_UNRECOGNIZED = "unrecognized"

CODE_EDITION_REDIRECT = "edition_redirect"
CODE_EDITION_AMBIGUOUS = "edition_ambiguous"
CODE_EDITION_UNRECOGNIZED = "edition_unrecognized"
CODE_CABINET_MOVE = "cabinet_move"
CODE_HALL_CLOSED = "hall_closed"
CODE_ORIGINAL_UNANCHORED = "original_without_unique_mineral"

ACTION_KEEP = "keep_existing_slip"
ACTION_FRESH_SEARCH = "fresh_search_required"
ACTION_REQUERY = "requery_with_context"


def read_lookup(conn, request_id):
    row = conn.execute("SELECT * FROM label_lookups WHERE request_id=?", (request_id,)).fetchone()
    if row is None:
        raise BusinessError("Visitor search receipt not recorded", 404)
    return row


def parse_original_scope(row):
    """Recover the frozen original question context and canonical result."""
    try:
        result = json.loads(row["canonical_result"])
    except (ValueError, TypeError):
        return None, None
    if not isinstance(result, dict):
        return None, None
    context = result.get("context")
    if not isinstance(context, dict):
        context = {}
    try:
        scope = types.AliasScope.read({
            "region": context.get("region", "GLOBAL"),
            "hall": context.get("hall", "ALL"),
        })
    except BusinessError:
        return result, None
    return result, scope


def signed_chain(conn, start_id):
    """Signed editions from the lookup edition forward along predecessor links.

    Drafts (including parallel successor drafts) are never 签发版 and are
    skipped.  The predecessor lineage is the effective signing order.
    """
    chain = []
    seen = set()
    current = start_id
    while current and current not in seen:
        edition = glossary.edition(conn, current)
        chain.append(edition)
        seen.add(current)
        successors = conn.execute(
            "SELECT id FROM glossary_editions WHERE predecessor=? "
            "AND state IN ('current','superseded') ORDER BY rowid",
            (current,),
        ).fetchall()
        if not successors:
            break
        # The signing invariants allow exactly one signed successor.  ORDER BY
        # rowid keeps a deterministic answer if data ever branches.
        current = successors[0]["id"]
    return chain


def check_edition(conn, edition, phrase, scope, anchor):
    """Re-run the original query/context against one signed edition."""
    request = types.SearchInput(phrase, scope, 10, None)
    rewrite = label_resolution.rewrite(conn, edition, request)
    owners = list(rewrite["owners"])
    if len(owners) == 1 and owners[0] == anchor:
        check = CHECK_OK
    elif len(owners) > 1:
        check = CHECK_AMBIGUOUS
    elif not owners:
        check = CHECK_UNRECOGNIZED
    else:
        check = CHECK_REDIRECT

    handoff = conn.execute(
        "SELECT signed_at,specimen_label_check,accepted_terms FROM glossary_handoffs WHERE edition=?",
        (edition["id"],),
    ).fetchone()
    return {
        "edition": edition["id"],
        "predecessor": edition["predecessor"],
        "title": edition["title"],
        "state": edition["state"],
        "seal_ref": edition["seal_ref"],
        "content_digest": edition["content_digest"],
        "signed_at": handoff["signed_at"] if handoff else None,
        "label_check": handoff["specimen_label_check"] if handoff else None,
        "position": None,  # filled by the caller with chain position
        "baseline": False,
        "check": check,
        "verdict": check,
        "resolution_state": rewrite["state"],
        "expected_mineral": anchor,
        "owners": owners,
        "retired_names": rewrite["retired_names"],
        "missing_context": rewrite["missing_context"],
        "spans": rewrite["spans"],
    }


def load_referral(conn, request_id):
    """The issued direction slip (指引单) joined to its frozen cabinet line."""
    row = conn.execute(
        "SELECT r.*, h.cabinet AS hit_cabinet, h.position AS hit_position, "
        "k.hall AS hit_hall, k.caption AS cabinet_caption, g.title AS hall_title "
        "FROM visitor_referrals r "
        "JOIN lookup_hits h ON (r.request_id,r.accession)=(h.request_id,h.accession) "
        "JOIN display_cabinets k ON k.code=h.cabinet "
        "LEFT JOIN gallery_halls g ON g.code=k.hall "
        "WHERE r.request_id=?",
        (request_id,),
    ).fetchone()
    if row is None:
        return None
    slip = dict(row)
    now = catalog.current(conn, slip["accession"])
    edition_is_current = glossary.edition(conn)["id"] == slip["current_edition"]
    cabinet_is_current = (
        bool(now["is_open"]) and now["status"] == "display"
        and now["sequence"] == slip["confirmation_sequence"]
    )
    slip["edition_is_current"] = edition_is_current
    slip["cabinet_is_current"] = cabinet_is_current
    slip["still_current"] = edition_is_current and cabinet_is_current
    slip["current_status"] = now["status"]
    slip["current_cabinet"] = now["cabinet"]
    slip["current_hall"] = now["hall"]
    slip["current_hall_open"] = bool(now["is_open"])
    return slip


def determine_anchor(conn, result, referral):
    """The unique original mineral the old slip was issued for."""
    if referral is not None:
        card = conn.execute(
            "SELECT mineral FROM specimen_cards WHERE accession=?", (referral["accession"],),
        ).fetchone()
        if card is not None:
            return card["mineral"], referral["accession"]
    owners = ((result or {}).get("resolution") or {}).get("owners") or []
    if len(owners) == 1:
        return owners[0], None
    hit_minerals = []
    for hit in (result or {}).get("hits") or []:
        mineral = hit.get("mineral")
        if mineral and mineral not in hit_minerals:
            hit_minerals.append(mineral)
    if len(hit_minerals) == 1:
        return hit_minerals[0], (result["hits"][0].get("accession") if result.get("hits") else None)
    return None, None


def build_targets(conn, request_id, referral):
    """Specimen/cabinet lines frozen by the lookup and its issued slip."""
    targets = {}
    for hit in conn.execute(
        "SELECT * FROM lookup_hits WHERE request_id=? ORDER BY position", (request_id,),
    ).fetchall():
        targets[hit["accession"]] = {
            "accession": hit["accession"],
            "baseline_sequence": hit["snapshot_sequence"],
            "cabinet": hit["cabinet"],
            "source": "lookup_hit",
        }
    if referral is not None:
        target = targets.get(referral["accession"])
        if target is None:
            targets[referral["accession"]] = {
                "accession": referral["accession"],
                "baseline_sequence": referral["confirmation_sequence"],
                "cabinet": referral["hit_cabinet"],
                "source": "direction_slip",
            }
        else:
            target["source"] = "lookup_hit_and_direction_slip"
    for target in targets.values():
        card = conn.execute(
            "SELECT mineral FROM specimen_cards WHERE accession=?", (target["accession"],),
        ).fetchone()
        target["mineral"] = card["mineral"] if card else None
        cabinet = conn.execute(
            "SELECT code,hall FROM display_cabinets WHERE code=?", (target["cabinet"],),
        ).fetchone() if target["cabinet"] else None
        target["hall"] = cabinet["hall"] if cabinet else None
    return list(targets.values())


def move_findings(conn, target):
    """Every move-related catalog change after the lookup's snapshot sequence."""
    rows = conn.execute(
        "SELECT c.sequence AS sequence, c.status AS status, c.cabinet AS cabinet, "
        "c.reason AS reason, c.move_id AS move_id, o.operation AS operation "
        "FROM catalog_changes c JOIN catalog_operations o ON o.sequence=c.sequence "
        "WHERE c.accession=? AND c.sequence>? "
        "AND o.operation IN ('move_started','move_checked') ORDER BY c.sequence",
        (target["accession"], target["baseline_sequence"]),
    ).fetchall()
    groups = {}
    for row in rows:
        move_id = row["move_id"] or f"SEQUENCE-{row['sequence']}"
        group = groups.setdefault(move_id, {"sequences": [], "events": []})
        group["sequences"].append(row["sequence"])
        group["events"].append({
            "sequence": row["sequence"], "operation": row["operation"],
            "status": row["status"], "cabinet": row["cabinet"], "reason": row["reason"],
        })
    findings = []
    for move_id, group in groups.items():
        movement = conn.execute("SELECT * FROM display_moves WHERE id=?", (move_id,)).fetchone()
        final_cabinet = None
        if group["events"]:
            final_cabinet = group["events"][-1]["cabinet"]
        original_cabinet = target["cabinet"]
        recovered = movement is not None and movement["status"] in ("placed", "returned")
        findings.append({
            "code": CODE_CABINET_MOVE,
            "category": "physical",
            "accession": target["accession"],
            "mineral": target.get("mineral"),
            "move": move_id,
            "from_cabinet": movement["from_cabinet"] if movement else original_cabinet,
            "to_cabinet": movement["to_cabinet"] if movement else None,
            "move_status": movement["status"] if movement else "recorded",
            "final_cabinet": final_cabinet,
            "original_cabinet": original_cabinet,
            "returned_to_original": bool(recovered and final_cabinet == original_cabinet),
            "recovered": recovered,
            "baseline_sequence": target["baseline_sequence"],
            "sequences": group["sequences"],
            "sequence": max(group["sequences"]),
            "events": group["events"],
            "message": (
                f"Specimen {target['accession']} moved after the lookup "
                f"(move {move_id}); the old slip is void even if the move was undone."
            ),
        })
    return findings


def closure_findings(conn, target):
    """Every closure of the specimen's original hall after the lookup snapshot."""
    if not target.get("hall"):
        return []
    rows = conn.execute(
        "SELECT tc.ref AS ref, tc.hall AS hall, tc.note AS note, "
        "tc.because_of AS because_of, tc.logged_by AS logged_by, tc.lifted_by AS lifted_by, "
        "o.sequence AS close_sequence, ro.sequence AS reopen_sequence "
        "FROM temporary_closures tc "
        "JOIN catalog_operations o ON o.reference=tc.ref AND o.operation='closure' "
        "LEFT JOIN catalog_operations ro ON ro.reference=tc.ref AND ro.operation='reopen' "
        "WHERE tc.hall=? AND o.sequence>? ORDER BY o.sequence",
        (target["hall"], target["baseline_sequence"]),
    ).fetchall()
    findings = []
    for row in rows:
        reopened = row["lifted_by"] is not None
        findings.append({
            "code": CODE_HALL_CLOSED,
            "category": "physical",
            "hall": row["hall"],
            "accessions": [target["accession"]],
            "closure_ref": row["ref"],
            "note": row["note"],
            "because_of": row["because_of"],
            "logged_by": row["logged_by"],
            "lifted_by": row["lifted_by"],
            "reopened": reopened,
            "reopen_sequence": row["reopen_sequence"],
            "baseline_sequence": target["baseline_sequence"],
            "sequence": row["close_sequence"],
            "message": (
                f"Hall {row['hall']} was closed after the lookup (closure {row['ref']}); "
                "the old slip is void even after the hall reopened."
            ),
        })
    return findings


def merge_closure_findings(per_target):
    """Deduplicate one hall closure observed through several frozen hit lines."""
    merged = {}
    for finding in per_target:
        key = (finding["code"], finding["closure_ref"])
        if key not in merged:
            merged[key] = finding
        else:
            old = merged[key]
            for accession in finding["accessions"]:
                if accession not in old["accessions"]:
                    old["accessions"].append(accession)
    return list(merged.values())


def _lookup_hit_rows(conn, request_id):
    return conn.execute(
        "SELECT request_id,accession,position,cabinet,snapshot_sequence "
        "FROM lookup_hits WHERE request_id=? ORDER BY position", (request_id,),
    ).fetchall()


def recheck_lookup(conn, request_id):
    """Compute the full 查单复核 verdict for one desk request."""
    row = read_lookup(conn, request_id)
    result, scope = parse_original_scope(row)
    referral = load_referral(conn, request_id)

    hits = [dict(h) for h in _lookup_hit_rows(conn, request_id)]
    original = {
        "request_id": request_id,
        "query": row["query_text"],
        "region": scope.region if scope is not None else "GLOBAL",
        "hall": scope.hall if scope is not None else "ALL",
        "edition": row["edition"],
        "catalog_sequence": row["catalog_sequence"],
        "state": row["state"],
        "queried_at": row["queried_at"],
        "requesting_role": row["requesting_role"],
        "hits": hits,
        "result": result,
    }

    evidence_gaps = []
    if result is None or scope is None:
        evidence_gaps.append({
            "code": "original_evidence_unreadable",
            "message": "The frozen lookup result or its original region/hall context cannot be read.",
        })
    anchor_mineral, anchor_accession = determine_anchor(conn, result, referral)
    if anchor_mineral is None:
        evidence_complete = False
        resolution = (result or {}).get("resolution") or {}
        evidence_gaps.append({
            "code": CODE_ORIGINAL_UNANCHORED,
            "message": "The original lookup did not uniquely identify one mineral, so the chain cannot be anchored.",
            "original_state": row["state"],
            "owners": resolution.get("owners", []),
            "missing_context": resolution.get("missing_context", []),
        })
    else:
        evidence_complete = result is not None and scope is not None

    chain_checks = []
    edition_findings = []
    if evidence_complete:
        phrase = row["query_text"]
        for position, edition in enumerate(signed_chain(conn, row["edition"])):
            check = check_edition(conn, edition, phrase, scope, anchor_mineral)
            check["position"] = position
            check["baseline"] = edition["id"] == row["edition"]
            chain_checks.append(check)
            if check["check"] != CHECK_OK:
                code = {
                    CHECK_REDIRECT: CODE_EDITION_REDIRECT,
                    CHECK_AMBIGUOUS: CODE_EDITION_AMBIGUOUS,
                    CHECK_UNRECOGNIZED: CODE_EDITION_UNRECOGNIZED,
                }[check["check"]]
                edition_findings.append({
                    "code": code,
                    "category": "glossary",
                    "edition": edition["id"],
                    "position": position,
                    "baseline_edition": check["baseline"],
                    "expected_mineral": anchor_mineral,
                    "observed_owners": check["owners"],
                    "resolution_state": check["resolution_state"],
                    "retired_names": check["retired_names"],
                    "missing_context": check["missing_context"],
                    "sequence": None,
                    "message": {
                        CODE_EDITION_REDIRECT: (
                            f"Edition {edition['id']} resolves the original question to "
                            f"{check['owners']} instead of {anchor_mineral}."
                        ),
                        CODE_EDITION_AMBIGUOUS: (
                            f"Edition {edition['id']} makes the original question ambiguous "
                            f"between {check['owners']}."
                        ),
                        CODE_EDITION_UNRECOGNIZED: (
                            f"Edition {edition['id']} no longer recognizes the original question "
                            f"as a live mineral name (retired: {check['retired_names']})."
                        ),
                    }[code],
                })

    physical_doc = {"anchor_mineral": anchor_mineral, "targets": []}
    physical_findings = []
    closure_findings_all = []
    if evidence_complete:
        targets = build_targets(conn, request_id, referral)
        physical_doc["targets"] = targets
        for target in targets:
            physical_findings.extend(move_findings(conn, target))
            closure_findings_all.extend(closure_findings(conn, target))
        physical_findings.extend(merge_closure_findings(closure_findings_all))

    findings = edition_findings + physical_findings
    reason_codes = [item["code"] for item in findings]

    if not evidence_complete:
        verdict = VERDICT_INCOMPLETE
        action = ACTION_REQUERY
        prompt = "Original question, region or hall evidence is incomplete; run a fresh visitor search with the original context."
    elif findings:
        verdict = VERDICT_VOID
        action = ACTION_FRESH_SEARCH
        prompt = "The old slip is void; issue a fresh lookup with the original question, region and hall before printing directions."
    else:
        verdict = VERDICT_VALID
        action = ACTION_KEEP
        prompt = None

    is_valid = verdict == VERDICT_VALID
    directions_usable = None if referral is None else is_valid
    anchor_doc = None
    if anchor_mineral is not None:
        anchor_doc = {
            "mineral": anchor_mineral,
            "accession": anchor_accession or (referral["accession"] if referral else None),
            "cabinet": (referral["hit_cabinet"] if referral else (hits[0]["cabinet"] if hits else None)),
            "hall": (referral["hit_hall"] if referral else None),
        }

    return {
        # Identity and headline verdict (several vocabulary aliases for desk clients).
        "request_id": request_id,
        "verdict": verdict,
        "status": verdict,
        "state": verdict,
        "outcome": verdict,
        "valid": is_valid,
        "is_valid": is_valid,
        "ok": is_valid,
        "void": verdict == VERDICT_VOID,
        "still_valid": is_valid,
        "still_current": is_valid,
        "usable": is_valid,
        "can_use_old_slip": is_valid,
        "lookup_printable": is_valid,
        "can_reprint_original": is_valid,
        "directions_usable": directions_usable,
        "evidence_complete": evidence_complete,
        "complete": evidence_complete,
        "evidence_gaps": evidence_gaps,
        "gaps": evidence_gaps,
        "requires_fresh_search": not is_valid,
        "action": action,
        "next_action": action,
        "prompt": prompt,
        # 原单: the frozen lookup receipt and its full original response.
        "original": original,
        "original_slip": original,
        "original_lookup": original,
        "lookup": original,
        "record": result,
        "query": row["query_text"],
        "region": original["region"],
        "hall": original["hall"],
        "edition": row["edition"],
        # 已发指引单, when the desk already printed one.
        "slip": referral,
        "referral": referral,
        "directions": referral,
        # The mineral the original slip uniquely pointed at.
        "anchor": anchor_doc,
        # Every signed edition checked from the lookup edition forward.
        "chain": chain_checks,
        "editions": chain_checks,
        "edition_checks": chain_checks,
        "edition_rechecks": chain_checks,
        "checks": chain_checks,
        # Physical move/closure evidence ordered by catalog sequence.
        "physical": physical_doc,
        # 失效依据: structured, permanently retained invalidation basis.
        "findings": findings,
        "invalidations": findings,
        "evidence": findings,
        "basis": findings,
        "invalid_reasons": findings,
        "reasons": findings,
        "reason_codes": reason_codes,
        "codes": reason_codes,
        "invalidation_codes": reason_codes,
    }


def audit(conn, body, _role):
    """Command entry point: ``query-slip`` and its read-only aliases."""
    types.object_shape(body, set(), {"request_id", "slip_ref", "accession"})
    request_id = body.get("request_id")
    slip_ref = body.get("slip_ref")
    if not request_id and not slip_ref:
        raise BusinessError("A lookup request_id or issued slip_ref is required", 422)
    if not request_id:
        row = conn.execute(
            "SELECT request_id FROM visitor_referrals WHERE slip_ref=?", (slip_ref,),
        ).fetchone()
        if row is None:
            raise BusinessError("Direction slip not recorded", 404)
        request_id = row["request_id"]
    ref = types.identifier(request_id, "request_id")
    if slip_ref is not None:
        types.identifier(slip_ref, "slip_ref")
    if body.get("accession") is not None:
        types.identifier(body["accession"], "accession")
    return recheck_lookup(conn, ref)


# Convenience aliases for direct module-level use and alternate entry names.
recheck = recheck_lookup
query_slip = audit
check_lookup = audit
slip_query = audit
