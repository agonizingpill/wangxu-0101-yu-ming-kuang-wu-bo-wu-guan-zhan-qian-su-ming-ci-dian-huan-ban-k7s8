"""Match current specimen status to a witnessed physical cabinet move."""
from runtime.errors import BusinessError

from domain import cabinet_catalog as catalog, museum_types as types


def start(conn, body, role):
    types.object_shape(body, {"move", "accession", "from_cabinet", "to_cabinet", "receipt"})
    key = types.identifier(body["move"], "move")
    accession = types.identifier(body["accession"], "accession")
    origin = types.optional_id(body["from_cabinet"], "from_cabinet")
    target = types.optional_id(body["to_cabinet"], "to_cabinet")
    receipt = types.identifier(body["receipt"], "receipt")
    row = catalog.current(conn, accession)
    if row["status"] == "held" or row["cabinet"] != origin:
        raise BusinessError("Specimen is already in custody or no longer in the stated origin")
    if origin == target:
        raise BusinessError("Custody movement needs a different destination")
    if target:
        allowed_target(conn, row, target)
    conn.execute(
        "INSERT INTO display_moves(id,accession,from_cabinet,to_cabinet,room_receipt,status,opened_by) "
        "VALUES (?,?,?,?,?,'transit',?)", (key, accession, origin, target, receipt, role),
    )
    revision = catalog.write_change(
        conn, accession, "held", origin, "Physical movement begun", role, key, kind="move_started",
    )
    return {"move": key, "accession": accession, "catalog_sequence": revision, "status": "transit"}


def allowed_target(conn, specimen, cabinet):
    location = catalog.require_cabinet(conn, cabinet)
    if not location["is_open"]:
        raise BusinessError("A closed visitor hall cannot accept a new display placement")
    if catalog.count_cabinet(conn, cabinet) >= location["available_slots"]:
        raise BusinessError("Target display cabinet has no free specimen slots")
    if specimen["loan_condition"] == "education" and location["hall"] != "STUDY":
        raise BusinessError("Study specimens may be shown only in the education hall")
    return location


def find(conn, key):
    row = conn.execute("SELECT * FROM display_moves WHERE id=?", (key,)).fetchone()
    if row is None:
        raise BusinessError("Physical movement receipt not found", 404)
    return row


def approval_args(body):
    types.object_shape(body, {"move", "receipt", "decision", "note"}, {"return_to_storage"})
    note = types.name(body["note"], "note", lo=5)
    key = types.identifier(body["move"], "move")
    receipt = types.identifier(body["receipt"], "receipt")
    action = types.enum_value(body["decision"], "decision", {"place", "return"})
    held_in_storage = body.get("return_to_storage", False)
    if type(held_in_storage) is not bool or (held_in_storage and action != "return"):
        raise BusinessError("Storage fallback applies only to a returned transfer", 422)
    return key, receipt, action, note, held_in_storage


def check(conn, body, role):
    key, receipt, action, note, fallback = approval_args(body)
    move = find(conn, key)
    if move["status"] != "transit" or move["room_receipt"] != receipt:
        raise BusinessError("Verify the unsettled movement's original cabinet receipt")
    if move["opened_by"] == role:
        raise BusinessError("Physical release requires a different catalogue desk")
    source = catalog.current(conn, move["accession"])
    if source["move_id"] != key or source["status"] != "held":
        raise BusinessError("The held specimen must still be tied to this movement")
    if action == "place":
        cabinet = move["to_cabinet"]
    else:
        cabinet = None if fallback else move["from_cabinet"]
    if cabinet:
        allowed_target(conn, source, cabinet)
    state = "placed" if action == "place" else "returned"
    placed = "display" if cabinet else "stored"
    conn.execute("UPDATE display_moves SET status=?,approved_by=? WHERE id=?", (state, role, key))
    sequence = catalog.write_change(conn, move["accession"], placed, cabinet, note, role, key)
    return {"move": key, "status": state, "cabinet": cabinet, "catalog_sequence": sequence}


def inspect_move(conn, body, _role):
    types.object_shape(body, {"move"})
    key = types.identifier(body["move"], "move")
    movement = dict(find(conn, key))
    dossier = catalog.history(conn, {"accession": movement["accession"]}, _role)
    return {"movement": movement, "placement_history": dossier["history"]}


def browse(conn, body, _role):
    types.object_shape(body, set(), {"hall"})
    label = types.identifier(body.get("hall", "ALL"), "hall")
    if label != "ALL" and not conn.execute("SELECT 1 FROM gallery_halls WHERE code=?", (label,)).fetchone():
        raise BusinessError("Hall not registered", 404)
    cabinets = [
        dict(row) for row in conn.execute(
            "SELECT c.*,h.title,h.is_open FROM display_cabinets c JOIN gallery_halls h ON c.hall=h.code "
            "WHERE ?='ALL' OR c.hall=? ORDER BY c.hall,c.code", (label, label),
        )
    ]
    for cabinet in cabinets:
        cabinet["occupied_slots"] = catalog.count_cabinet(conn, cabinet["code"])
    return {
        "catalog_sequence": catalog.snapshot(conn),
        "cabinets": cabinets,
        "hold_count": conn.execute("SELECT count(*) FROM display_moves WHERE status='transit'").fetchone()[0],
    }
