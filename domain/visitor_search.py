"""Resolve a visitor phrase against a version and find actually displayed specimens."""
from runtime.errors import BusinessError

from domain import cabinet_catalog as catalog, glossary, label_resolution, museum_types as types


def require_context(conn, scope):
    if scope.hall == "ALL":
        return
    if not conn.execute("SELECT 1 FROM gallery_halls WHERE code=?", (scope.hall,)).fetchone():
        raise BusinessError("Visitor hall filter is unknown", 404)


def title_for(conn, owners):
    return [
        dict(row) for key in owners for row in conn.execute(
            "SELECT code,label,crystal_system,group_label FROM mineral_species WHERE code=?", (key,),
        )
    ]


def position_key(row):
    # Keep local exhibition cards ahead of temporary loans with a stable tiebreaker.
    order = {"permanent": 0, "borrowed": 1, "education": 2}
    return order[row["loan_condition"]], row["hall"], row["cabinet"], row["accession"]


def discovery(conn, release, request):
    require_context(conn, request.context)
    rewrite = label_resolution.rewrite(conn, release, request)
    base = {
        "edition": release["id"],
        "edition_digest": release["content_digest"],
        "catalog_sequence": catalog.snapshot(conn),
        "context": {"region": request.context.region, "hall": request.context.hall},
        "resolution": rewrite,
        "mineral_options": title_for(conn, rewrite["owners"]),
        "hits": [],
        "availability": {"display": 0, "held": 0, "stored": 0, "hall_closed": 0},
    }
    if rewrite["state"] != "resolved":
        return {"state": rewrite["state"], **base}
    displayed = []
    for row in catalog.placements(conn, rewrite["owners"], request.context):
        state = row["status"]
        if state == "display" and not row["is_open"]:
            state = "hall_closed"
        base["availability"][state] += 1
        if state == "display":
            displayed.append(row)
    displayed.sort(key=position_key)
    for place, row in enumerate(displayed[:request.limit], 1):
        base["hits"].append({
            "position": place, "accession": row["accession"], "mineral": row["mineral"],
            "hall": row["hall"], "hall_title": row["hall_title"], "cabinet": row["cabinet"],
            "caption": row["caption"], "loan_condition": row["loan_condition"],
            "catalog_sequence": row["sequence"], "glossary_edition": release["id"],
        })
    return {
        "state": "hit" if displayed else "not_on_display",
        "more_in_rotation": max(0, len(displayed) - request.limit),
        **base,
    }


def check_release(conn, request):
    current = glossary.edition(conn)
    if request.expected_edition is not None and current["id"] != request.expected_edition:
        raise BusinessError("Current glossary changed; obtain a fresh visitor query", code="stale_edition")
    return current


def preview(conn, body, _role):
    request = types.SearchInput.read(body)
    return {"preview": True, **discovery(conn, check_release(conn, request), request)}


def preview_draft(conn, body, _role):
    request = types.SearchInput.read(body, extra={"draft"})
    if "draft" not in body:
        raise BusinessError("Specify the glossary draft to preview", 422)
    current = check_release(conn, request)
    draft = glossary.require_draft(conn, types.identifier(body["draft"], "draft"))
    if draft["predecessor"] != current["id"]:
        raise BusinessError("Successor draft no longer matches the current visitor dictionary")
    return {"preview": True, "current_edition": current["id"], **discovery(conn, draft, request)}


def compare_search(conn, body, _role):
    request = types.SearchInput.read(body, extra={"draft"})
    if "draft" not in body:
        raise BusinessError("Specify the successor to compare", 422)
    now = discovery(conn, check_release(conn, request), request)
    forthcoming = preview_draft(conn, body, _role)
    previous_owners = set(now["resolution"]["owners"])
    draft_owners = set(forthcoming["resolution"]["owners"])
    old_hits = {h["accession"] for h in now["hits"]}
    next_hits = {h["accession"] for h in forthcoming["hits"]}
    return {
        "current": now, "draft": forthcoming,
        "owners_added": sorted(draft_owners - previous_owners),
        "owners_removed": sorted(previous_owners - draft_owners),
        "display_consequences": {
            "added": sorted(next_hits - old_hits),
            "removed": sorted(old_hits - next_hits),
        },
    }
