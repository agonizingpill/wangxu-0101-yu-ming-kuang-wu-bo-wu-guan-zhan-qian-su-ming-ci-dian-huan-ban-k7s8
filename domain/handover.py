"""Freeze the visitor label manifest and calculate precise differences from its predecessor."""
from collections import Counter
from hashlib import sha256
import json

from runtime.errors import BusinessError
from domain import glossary, museum_types as types
from runtime.dispatch import canonical


def condensed_alias(row):
    return {
        "alias": row["alias"], "alias_key": row["alias_key"], "region": row["region"],
        "hall": row["hall_scope"], "mineral": row["mineral"], "source_ref": row["source_ref"],
        "wording_note": row["wording_note"], "review_note": row["review_note"],
    }


def manifest(conn, edition):
    terms = [condensed_alias(row) for row in glossary.claims(conn, edition["id"], accepted=True)]
    return {
        "edition": edition["id"],
        "predecessor": edition["predecessor"],
        "display_title": edition["title"],
        "terms": terms,
    }


def digest(body):
    return sha256(canonical(body).encode()).hexdigest()


def identity(term):
    return (term["alias_key"], term["region"], term["hall"], term["mineral"])


def calculate_delta(prior, current):
    left = {identity(term): term for term in prior["terms"]}
    right = {identity(term): term for term in current["terms"]}
    common = sorted(left.keys() & right.keys())
    return {
        "added": [right[key] for key in sorted(right.keys() - left.keys())],
        "removed": [left[key] for key in sorted(left.keys() - right.keys())],
        "changed": [
            {"before": left[key], "after": right[key]} for key in common if left[key] != right[key]
        ],
    }


def checkout(conn, body, _role):
    types.object_shape(body, {"edition"})
    code = types.identifier(body["edition"], "edition")
    row = glossary.edition(conn, code)
    snapshot = manifest(conn, row)
    trace = conn.execute("SELECT * FROM glossary_handoffs WHERE edition=?", (code,)).fetchone()
    if trace:
        check = dict(trace)
        check["manifest"] = json.loads(check["manifest"])
        return {"edition": dict(row), "handoff": check}
    accepted = glossary.claims(conn, code, accepted=True)
    raw = glossary.claims(conn, code)
    return {
        "edition": dict(row),
        "preview": snapshot,
        "review_counts": dict(Counter(item["verdict"] for item in raw)),
        "owner_conflicts": glossary.collisions(conn, accepted),
    }


def compare(conn, body, _role):
    types.object_shape(body, {"edition"})
    row = glossary.edition(conn, types.identifier(body["edition"], "edition"))
    current = manifest(conn, row)
    before = (
        manifest(conn, glossary.edition(conn, row["predecessor"]))
        if row["predecessor"] else {"terms": []}
    )
    return {"edition": row["id"], "predecessor": row["predecessor"], **calculate_delta(before, current)}


def sign(conn, body, role):
    types.object_shape(
        body, {"edition", "expected_current", "seal_ref", "label_check", "preview_digest"},
    )
    code = types.identifier(body["edition"], "edition")
    expected = types.optional_id(body["expected_current"], "expected_current")
    seal = types.identifier(body["seal_ref"], "seal_ref")
    label_check = types.identifier(body["label_check"], "label_check")
    row = glossary.require_draft(conn, code)
    current = conn.execute("SELECT id,content_digest FROM glossary_editions WHERE state='current'").fetchone()
    if (current["id"] if current else None) != expected or row["predecessor"] != expected:
        raise BusinessError("Glossary handoff started from a superseded edition", code="stale_glossary")
    all_rows = glossary.claims(conn, code)
    if any(item["verdict"] == "pending" for item in all_rows):
        raise BusinessError("Review every proposed name before signing the printed dictionary")
    accepted = [item for item in all_rows if item["verdict"] == "accepted"]
    errors = glossary.collisions(conn, accepted)
    if errors:
        raise BusinessError("Conflicting synonym ownership in the accepted glossary", code="alias_owner")
    if not accepted:
        raise BusinessError("At least one approved alias is required for a glossary handoff")
    snapshot = manifest(conn, row)
    fingerprint = digest(snapshot)
    if body["preview_digest"] != fingerprint:
        raise BusinessError("The glossary changed after physical label review", code="stale_manifest")
    if current:
        conn.execute("UPDATE glossary_editions SET state='superseded' WHERE id=?", (current["id"],))
    conn.execute(
        "UPDATE glossary_editions SET state='current',seal_ref=?,sealed_by=?,content_digest=? WHERE id=?",
        (seal, role, fingerprint, code),
    )
    conn.execute(
        "INSERT INTO glossary_handoffs(edition,specimen_label_check,manifest,accepted_terms,previous_digest)"
        " VALUES(?,?,?,?,?)",
        (code, label_check, canonical(snapshot), len(accepted), current["content_digest"] if current else None),
    )
    return checkout(conn, {"edition": code}, role)


def handover_check(conn, body, _role):
    types.object_shape(body, {"edition"})
    explanation = checkout(conn, body, _role)
    row = explanation["edition"]
    if row["state"] != "draft":
        raise BusinessError("Check a draft before preparing its physical handover")
    return {
        "edition": row["id"],
        "manifest": explanation["preview"],
        "preview_digest": digest(explanation["preview"]),
        "owner_conflicts": explanation["owner_conflicts"],
        "review_counts": explanation["review_counts"],
    }


def registry(conn, body, _role):
    """Read traceable edition ancestry for a curator's label reprint."""
    types.object_shape(body, set(), {"limit"})
    limit = types.integer(body.get("limit", 12), "limit", 1, 100)
    rows = conn.execute(
        "SELECT e.id,e.predecessor,e.title,e.state,e.seal_ref,e.content_digest,h.signed_at,h.accepted_terms "
        "FROM glossary_editions e LEFT JOIN glossary_handoffs h ON e.id=h.edition "
        "ORDER BY e.rowid DESC LIMIT ?", (limit,),
    ).fetchall()
    return {"editions": [dict(row) for row in rows]}


def verify_handoff(conn, body, _role):
    """Compare a printed label digest with the signed manifest and predecessor link."""
    types.object_shape(body, {"edition", "content_digest"})
    code = types.identifier(body["edition"], "edition")
    row = glossary.edition(conn, code)
    if row["state"] == "draft":
        raise BusinessError("Unsealed drafts have no signed label manifest")
    signed = checkout(conn, {"edition": code}, _role)["handoff"]
    submitted = types.name(body["content_digest"], "content_digest", lo=64, hi=64)
    predecessor = glossary.edition(conn, row["predecessor"]) if row["predecessor"] else None
    previous_digest = predecessor["content_digest"] if predecessor else None
    structurally_intact = (
        digest(signed["manifest"]) == row["content_digest"] and signed["previous_digest"] == previous_digest
    )
    return {
        "edition": code, "state": row["state"], "seal_ref": row["seal_ref"],
        "label_check": signed["specimen_label_check"], "matches": submitted == row["content_digest"],
        "intact_chain": structurally_intact, "current": row["state"] == "current",
    }
