"""Record consistent search responses and confirm current display directions."""
from hashlib import sha256
import json

from runtime.dispatch import canonical
from runtime.errors import BusinessError

from domain import cabinet_catalog as catalog, glossary, museum_types as types, slip_recheck, visitor_search


def read_log(conn, ref):
    return conn.execute("SELECT * FROM label_lookups WHERE request_id=?", (ref,)).fetchone()


def run_lookup(conn, body, role):
    request = types.SearchInput.read(body, extra={"request_id"})
    if "request_id" not in body:
        raise BusinessError("A real visitor search needs a desk request number", 422)
    ref = types.identifier(body["request_id"], "request_id")
    checksum = sha256(canonical(body).encode()).hexdigest()
    previous = read_log(conn, ref)
    if previous:
        if previous["fingerprint"] != checksum or previous["requesting_role"] != role:
            raise BusinessError("Desk request number is attached to a different visitor lookup")
        return json.loads(previous["canonical_result"])
    release = visitor_search.check_release(conn, request)
    result = {"request_id": ref, "preview": False, **visitor_search.discovery(conn, release, request)}
    conn.execute(
        "INSERT INTO label_lookups(request_id,fingerprint,edition,catalog_sequence,state,query_text,"
        "canonical_result,requesting_role) VALUES (?,?,?,?,?,?,?,?)",
        (ref, checksum, release["id"], result["catalog_sequence"], result["state"], request.phrase,
         canonical(result), role),
    )
    for hit in result["hits"]:
        conn.execute(
            "INSERT INTO lookup_hits(request_id,accession,position,cabinet,snapshot_sequence) VALUES (?,?,?,?,?)",
            (ref, hit["accession"], hit["position"], hit["cabinet"], hit["catalog_sequence"]),
        )
    return result


def record(conn, body, _role):
    types.object_shape(body, {"request_id"})
    ref = types.identifier(body["request_id"], "request_id")
    row = read_log(conn, ref)
    if row is None:
        raise BusinessError("Visitor search receipt not recorded", 404)
    stored = json.loads(row["canonical_result"])
    referral = conn.execute("SELECT * FROM visitor_referrals WHERE request_id=?", (ref,)).fetchone()
    active = glossary.edition(conn)["id"]
    seq = catalog.snapshot(conn)
    return {
        "record": stored,
        "recorded_at": row["queried_at"],
        "current": {"edition": active, "catalog_sequence": seq},
        "requires_fresh_search": active != row["edition"] or seq != row["catalog_sequence"],
        "referral": dict(referral) if referral else None,
        # Full chain/evidence re-verification for the front-desk 查单 review.
        "recheck": slip_recheck.recheck_lookup(conn, ref),
    }


def confirm_hit(conn, body, role):
    types.object_shape(body, {"request_id", "accession", "slip_ref"})
    key = types.identifier(body["request_id"], "request_id")
    accession = types.identifier(body["accession"], "accession")
    slip = types.identifier(body["slip_ref"], "slip_ref")
    existing = conn.execute(
        "SELECT accession,slip_ref FROM visitor_referrals WHERE request_id=?", (key,),
    ).fetchone()
    if existing is not None:
        # A print whose response was lost to a timeout is retried with the same
        # request: replay the issued slip and never insert a second one.
        if existing["accession"] == accession and existing["slip_ref"] == slip:
            return directions(conn, {"request_id": key}, role)
        raise BusinessError(
            "This desk request already issued a direction slip with different lines",
            409, code="slip_already_issued",
        )
    audit = read_log(conn, key)
    if audit is None:
        raise BusinessError("Issue directions from a recorded visitor search", 404)
    if audit["edition"] != glossary.edition(conn)["id"]:
        raise BusinessError("Print current directions from a new search after glossary handoff", code="stale_edition")
    hit = conn.execute("SELECT * FROM lookup_hits WHERE request_id=? AND accession=?", (key, accession)).fetchone()
    if hit is None:
        raise BusinessError("Directions can only name a specimen listed by this lookup")
    now = catalog.current(conn, accession)
    if now["status"] != "display" or not now["is_open"] or now["sequence"] != hit["snapshot_sequence"]:
        raise BusinessError("The physical specimen or visitor hall no longer matches the search receipt",
                            code="stale_cabinet")
    conn.execute(
        "INSERT INTO visitor_referrals(request_id,accession,slip_ref,current_edition,confirmation_sequence,prepared_by) "
        "VALUES (?,?,?,?,?,?)", (key, accession, slip, audit["edition"], now["sequence"], role),
    )
    return directions(conn, {"request_id": key}, role)


def directions(conn, body, _role):
    types.object_shape(body, {"request_id"})
    key = types.identifier(body["request_id"], "request_id")
    slip = conn.execute(
        "SELECT r.*,h.cabinet,k.hall,k.caption FROM visitor_referrals r "
        "JOIN lookup_hits h ON (r.request_id,r.accession)=(h.request_id,h.accession) "
        "JOIN display_cabinets k ON k.code=h.cabinet WHERE r.request_id=?", (key,),
    ).fetchone()
    if slip is None:
        raise BusinessError("Cabinet directions slip not prepared", 404)
    now = catalog.current(conn, slip["accession"])
    edition_is_current = glossary.edition(conn)["id"] == slip["current_edition"]
    cabinet_is_current = bool(now["is_open"]) and now["status"] == "display" and now["sequence"] == slip["confirmation_sequence"]
    return {"slip": dict(slip), "still_current": edition_is_current and cabinet_is_current,
            "edition_is_current": edition_is_current, "cabinet_is_current": cabinet_is_current}


def desk_recent(conn, body, _role):
    types.object_shape(body, set(), {"limit", "edition", "state"})
    limit = types.integer(body.get("limit", 15), "limit", 1, 75)
    release = types.optional_id(body.get("edition"), "edition")
    state = body.get("state")
    if state is not None:
        types.enum_value(state, "state", {"hit", "ambiguous", "unlisted", "not_on_display"})
    rows = conn.execute(
        "SELECT request_id,edition,catalog_sequence,state,query_text,queried_at FROM label_lookups "
        "WHERE (? IS NULL OR edition=?) AND (? IS NULL OR state=?) ORDER BY rowid DESC LIMIT ?",
        (release, release, state, state, limit),
    ).fetchall()
    return {"records": [dict(row) for row in rows], "count": len(rows)}
