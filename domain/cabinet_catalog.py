"""Maintain mineral inventory, hall availability and current display projections."""
from runtime.errors import BusinessError
from domain import museum_types as types


def species(conn, body, _role):
    types.object_shape(body, {"code", "label", "crystal_system", "group_label"})
    code = types.identifier(body["code"], "mineral")
    label, key = types.term(body["label"])
    family = types.name(body["group_label"], "group_label", lo=3)
    system = types.enum_value(body["crystal_system"], "crystal_system", set(types.Crystal))
    if conn.execute(
        "SELECT 1 FROM name_claims n JOIN glossary_editions e ON n.edition=e.id "
        "WHERE n.alias_key=? AND n.verdict='accepted' AND e.state='current'", (key,),
    ).fetchone():
        raise BusinessError("A new standard mineral cannot take a published nickname's spelling")
    conn.execute("INSERT INTO mineral_species VALUES (?,?,?,?,?)", (code, label, key, system, family))
    return {"code": code, "label": label, "label_key": key, "crystal_system": system, "group_label": family}


def hall(conn, body, _role):
    types.object_shape(body, {"code", "title"})
    code = types.identifier(body["code"], "hall")
    if code == "ALL":
        raise BusinessError("ALL is reserved for a dictionary scope", 422)
    title = types.name(body["title"], "title", lo=3)
    conn.execute("INSERT INTO gallery_halls VALUES (?,?,1)", (code, title))
    return {"code": code, "title": title, "is_open": True}


def cabinet(conn, body, _role):
    types.object_shape(body, {"code", "hall", "caption", "slots"})
    code = types.identifier(body["code"], "cabinet")
    hall_code = types.identifier(body["hall"], "hall")
    caption = types.name(body["caption"], "caption", lo=2)
    capacity = types.integer(body["slots"], "slots", 1, 48)
    conn.execute("INSERT INTO display_cabinets VALUES (?,?,?,?)", (code, hall_code, caption, capacity))
    return dict(require_cabinet(conn, code))


def require_cabinet(conn, code):
    row = conn.execute(
        "SELECT c.*,h.title AS hall_title,h.is_open FROM display_cabinets c "
        "JOIN gallery_halls h ON c.hall=h.code WHERE c.code=?", (code,),
    ).fetchone()
    if row is None:
        raise BusinessError("Exhibition cabinet not registered", 404)
    return row


def operation(conn, kind, reference):
    cursor = conn.execute("INSERT INTO catalog_operations(operation,reference) VALUES (?,?)", (kind, reference))
    return cursor.lastrowid


def write_change(conn, accession, status, cabinet_code, reason, actor, move=None, *, kind="move_checked"):
    revision = operation(conn, kind, move or accession)
    conn.execute(
        "INSERT INTO catalog_changes(sequence,accession,status,cabinet,reason,actor,move_id) VALUES (?,?,?,?,?,?,?)",
        (revision, accession, status, cabinet_code, reason, actor, move),
    )
    return revision


def add_specimen(conn, body, role):
    types.object_shape(body, {"accession", "mineral", "source_label", "loan_condition", "acquisition_year"})
    accession = types.identifier(body["accession"], "accession")
    mineral = types.identifier(body["mineral"], "mineral")
    source = types.name(body["source_label"], "source_label", lo=3)
    condition = types.enum_value(body["loan_condition"], "loan_condition", set(types.Condition))
    year = types.integer(body["acquisition_year"], "acquisition_year", 1750, 2050)
    conn.execute("INSERT INTO specimen_cards VALUES (?,?,?,?,?)", (accession, mineral, source, condition, year))
    write_change(conn, accession, "stored", None, "Intake entry", role, kind="accession")
    return history(conn, {"accession": accession}, role)


def current(conn, accession):
    row = conn.execute(
        "SELECT s.*,c.status,c.cabinet,c.sequence,c.move_id,g.is_open,d.hall FROM specimen_cards s "
        "JOIN catalog_changes c ON c.accession=s.accession LEFT JOIN display_cabinets d ON c.cabinet=d.code "
        "LEFT JOIN gallery_halls g ON d.hall=g.code WHERE s.accession=? ORDER BY c.sequence DESC LIMIT 1",
        (accession,),
    ).fetchone()
    if row is None:
        raise BusinessError("Specimen accession not recorded", 404)
    return row


def snapshot(conn):
    return conn.execute("SELECT coalesce(max(sequence),0) FROM catalog_operations").fetchone()[0]


def placements(conn, minerals, scope):
    if not minerals:
        return []
    marks = ",".join("?" for _ in minerals)
    return [
        dict(row) for row in conn.execute(
            "SELECT s.accession,s.mineral,s.source_label,s.loan_condition,s.acquisition_year,"
            "x.status,x.sequence,d.code AS cabinet,d.caption,h.code AS hall,h.title AS hall_title,h.is_open "
            "FROM specimen_cards s JOIN catalog_changes x ON x.accession=s.accession "
            "LEFT JOIN display_cabinets d ON x.cabinet=d.code LEFT JOIN gallery_halls h ON d.hall=h.code "
            f"WHERE s.mineral IN ({marks}) AND x.sequence=(SELECT max(k.sequence) FROM catalog_changes k "
            "WHERE k.accession=s.accession) AND (?='ALL' OR h.code=? OR x.status<>'display') "
            "ORDER BY s.accession", (*sorted(minerals), scope.hall, scope.hall),
        )
    ]


def count_cabinet(conn, code):
    return conn.execute(
        "SELECT count(*) FROM catalog_changes x WHERE x.cabinet=? AND x.status='display' "
        "AND x.sequence=(SELECT max(k.sequence) FROM catalog_changes k WHERE k.accession=x.accession)",
        (code,),
    ).fetchone()[0]


def history(conn, body, _role):
    types.object_shape(body, {"accession"})
    code = types.identifier(body["accession"], "accession")
    return {
        "card": dict(current(conn, code)),
        "history": [dict(row) for row in conn.execute(
            "SELECT * FROM catalog_changes WHERE accession=? ORDER BY sequence", (code,),
        )],
    }


def close_hall(conn, body, role):
    types.object_shape(body, {"hall", "ref", "note", "because_of"})
    code = types.identifier(body["hall"], "hall")
    ref = types.identifier(body["ref"], "ref")
    note = types.name(body["note"], "note", lo=5)
    source = types.identifier(body["because_of"], "because_of")
    slot = conn.execute("SELECT is_open FROM gallery_halls WHERE code=?", (code,)).fetchone()
    if slot is None:
        raise BusinessError("Hall not registered", 404)
    if not slot["is_open"]:
        raise BusinessError("The visitor hall already has an active closure")
    conn.execute(
        "INSERT INTO temporary_closures(ref,hall,note,because_of,logged_by) VALUES (?,?,?,?,?)",
        (ref, code, note, source, role),
    )
    conn.execute("UPDATE gallery_halls SET is_open=0 WHERE code=?", (code,))
    return {"hall": code, "closure": ref, "catalog_sequence": operation(conn, "closure", ref), "open": False}


def reopen_hall(conn, body, role):
    types.object_shape(body, {"ref"})
    ref = types.identifier(body["ref"], "ref")
    row = conn.execute("SELECT * FROM temporary_closures WHERE ref=?", (ref,)).fetchone()
    if row is None:
        raise BusinessError("Hall closure not recorded", 404)
    if row["lifted_by"]:
        raise BusinessError("This closure was already lifted")
    conn.execute("UPDATE temporary_closures SET lifted_by=? WHERE ref=?", (role, ref))
    conn.execute("UPDATE gallery_halls SET is_open=1 WHERE code=?", (row["hall"],))
    return {"hall": row["hall"], "closure": ref, "catalog_sequence": operation(conn, "reopen", ref), "open": True}
