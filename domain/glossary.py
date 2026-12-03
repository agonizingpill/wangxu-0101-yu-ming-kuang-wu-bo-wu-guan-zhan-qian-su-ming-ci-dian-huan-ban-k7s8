"""Review versioned names without letting one exact scope own two minerals."""
from collections import defaultdict
from dataclasses import dataclass

from runtime.errors import BusinessError
from domain import museum_types as types


@dataclass(frozen=True)
class ClaimKey:
    alias_key: str
    region: str
    hall: str
    mineral: str

    @classmethod
    def parse(cls, body: dict):
        _, key = types.term(body["alias"])
        scope = types.AliasScope.read(body)
        return cls(key, scope.region, scope.hall, types.identifier(body["mineral"], "mineral"))

    def params(self):
        return self.alias_key, self.region, self.hall, self.mineral


KEY_FILTER = "edition=? AND alias_key=? AND region=? AND hall_scope=? AND mineral=?"


def edition(conn, code=None):
    if code is None:
        row = conn.execute("SELECT * FROM glossary_editions WHERE state='current'").fetchone()
    else:
        row = conn.execute("SELECT * FROM glossary_editions WHERE id=?", (code,)).fetchone()
    if row is None:
        raise BusinessError("Glossary edition not found", 404)
    return row


def require_draft(conn, code):
    row = edition(conn, code)
    if row["state"] != "draft":
        raise BusinessError("Signed editions are immutable; open a successor draft")
    return row


def open_draft(conn, body, _role):
    types.object_shape(body, {"edition", "title", "predecessor"})
    code = types.identifier(body["edition"], "edition")
    predecessor = types.optional_id(body["predecessor"], "predecessor")
    title = types.name(body["title"], "title", lo=3, hi=120)
    if predecessor is not None and edition(conn, predecessor)["state"] != "current":
        raise BusinessError("A glossary successor must start from the current signed edition")
    if predecessor is None and conn.execute("SELECT 1 FROM glossary_editions WHERE state='current'").fetchone():
        raise BusinessError("Declare the current edition as predecessor")
    conn.execute(
        "INSERT INTO glossary_editions(id,predecessor,title,state) VALUES (?,?,?,'draft')",
        (code, predecessor, title),
    )
    if predecessor:
        conn.execute(
            "INSERT INTO name_claims(edition,alias,alias_key,region,hall_scope,mineral,source_ref,wording_note,"
            "verdict,checked_by,review_note) SELECT ?,alias,alias_key,region,hall_scope,mineral,source_ref,wording_note,"
            "'accepted',checked_by,review_note FROM name_claims WHERE edition=? AND verdict='accepted'",
            (code, predecessor),
        )
    return dict(edition(conn, code))


def propose(conn, body, _role):
    types.object_shape(body, {"edition", "alias", "mineral", "source_ref", "wording_note"}, {"region", "hall"})
    code = types.identifier(body["edition"], "edition")
    require_draft(conn, code)
    key = ClaimKey.parse(body)
    if key.hall != "ALL" and not conn.execute("SELECT 1 FROM gallery_halls WHERE code=?", (key.hall,)).fetchone():
        raise BusinessError("Alias scope refers to an unknown exhibition hall")
    if not conn.execute("SELECT 1 FROM mineral_species WHERE code=?", (key.mineral,)).fetchone():
        raise BusinessError("Alias needs an existing mineral identification", 404)
    label, _ = types.term(body["alias"])
    source = types.identifier(body["source_ref"], "source_ref")
    note = types.name(body["wording_note"], "wording_note", lo=5)
    existing = conn.execute(f"SELECT 1 FROM name_claims WHERE {KEY_FILTER}", (code, *key.params())).fetchone()
    if existing:
        raise BusinessError("A claim with the identical spelling, context and owner already exists")
    conn.execute(
        "INSERT INTO name_claims(edition,alias,alias_key,region,hall_scope,mineral,source_ref,wording_note,verdict) "
        "VALUES (?,?,?,?,?,?,?,?,'pending')",
        (code, label, *key.params(), source, note),
    )
    return get_claim(conn, code, key)


def get_claim(conn, code, key):
    row = conn.execute(f"SELECT * FROM name_claims WHERE {KEY_FILTER}", (code, *key.params())).fetchone()
    if row is None:
        raise BusinessError("Scoped alias claim not found", 404)
    return dict(row)


def review(conn, body, role):
    types.object_shape(body, {"edition", "alias", "mineral", "decision", "review_note"}, {"region", "hall"})
    code = types.identifier(body["edition"], "edition")
    require_draft(conn, code)
    key = ClaimKey.parse(body)
    current = get_claim(conn, code, key)
    decision = types.enum_value(body["decision"], "decision", {"accepted", "rejected", "removed"})
    note = types.name(body["review_note"], "review_note", lo=5)
    if decision == "removed" and current["verdict"] != "accepted":
        raise BusinessError("Only a previously accepted claim can be removed")
    if decision != "removed" and current["verdict"] not in {"pending", "rejected"}:
        raise BusinessError("Use removal to withdraw a previously accepted claim")
    conn.execute(
        f"UPDATE name_claims SET verdict=?,checked_by=?,review_note=? WHERE {KEY_FILTER}",
        (decision, role, note, code, *key.params()),
    )
    return get_claim(conn, code, key)


def claims(conn, code, *, accepted=False):
    condition = " AND verdict='accepted'" if accepted else ""
    return [
        dict(row) for row in conn.execute(
            f"SELECT * FROM name_claims WHERE edition=?{condition} ORDER BY alias_key,region,hall_scope,mineral",
            (code,),
        )
    ]


def collisions(conn, accepted):
    ownership = defaultdict(set)
    standards = {row["label_key"]: row["code"] for row in conn.execute("SELECT label_key,code FROM mineral_species")}
    errors = []
    for row in accepted:
        key = (row["alias_key"], row["region"], row["hall_scope"])
        ownership[key].add(row["mineral"])
        standard_owner = standards.get(row["alias_key"])
        if standard_owner is not None and standard_owner != row["mineral"]:
            errors.append({"alias": row["alias"], "reason": "reserved_standard", "owners": sorted(
                {standard_owner, row["mineral"]}
            )})
    errors.extend(
        {"alias": key[0], "scope": list(key[1:]), "reason": "shared_scope", "owners": sorted(owners)}
        for key, owners in sorted(ownership.items()) if len(owners) > 1
    )
    return errors
