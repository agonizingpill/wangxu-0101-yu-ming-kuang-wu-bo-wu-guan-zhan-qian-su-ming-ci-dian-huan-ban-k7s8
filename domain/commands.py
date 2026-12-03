"""Transport-independent operations available at the three museum desks."""
from domain import cabinet_catalog, custody_moves, glossary, handover, visitor_ledger, visitor_search

PUBLIC = {"admin", "operator", "viewer"}
STAFF = {"admin", "operator"}
ADMIN = {"admin"}
OPERATOR = {"operator"}

OPERATIONS = {
    "register-mineral": (cabinet_catalog.species, ADMIN),
    "register-hall": (cabinet_catalog.hall, ADMIN),
    "register-cabinet": (cabinet_catalog.cabinet, ADMIN),
    "register-specimen": (cabinet_catalog.add_specimen, STAFF),
    "specimen-history": (cabinet_catalog.history, STAFF),
    "browse-cabinets": (custody_moves.browse, PUBLIC),
    "start-move": (custody_moves.start, OPERATOR),
    "check-move": (custody_moves.check, ADMIN),
    "inspect-move": (custody_moves.inspect_move, STAFF),
    "close-hall": (cabinet_catalog.close_hall, STAFF),
    "reopen-hall": (cabinet_catalog.reopen_hall, ADMIN),
    "open-glossary": (glossary.open_draft, ADMIN),
    "propose-alias": (glossary.propose, OPERATOR),
    "review-alias": (glossary.review, ADMIN),
    "inspect-edition": (handover.checkout, STAFF),
    "edition-delta": (handover.compare, STAFF),
    "edition-registry": (handover.registry, STAFF),
    "verify-handoff": (handover.verify_handoff, STAFF),
    "check-handover": (handover.handover_check, STAFF),
    "sign-handover": (handover.sign, ADMIN),
    "search-preview": (visitor_search.preview, PUBLIC),
    "preview-successor": (visitor_search.preview_draft, STAFF),
    "compare-visitor-impact": (visitor_search.compare_search, STAFF),
    "search": (visitor_ledger.run_lookup, PUBLIC),
    "read-search": (visitor_ledger.record, STAFF),
    "recent-searches": (visitor_ledger.desk_recent, STAFF),
    "print-directions": (visitor_ledger.confirm_hit, STAFF),
    "read-directions": (visitor_ledger.directions, PUBLIC),
}

NO_REPLAY = {
    "browse-cabinets", "specimen-history", "inspect-move", "inspect-edition", "edition-delta", "check-handover",
    "verify-handoff", "edition-registry", "search-preview", "preview-successor", "compare-visitor-impact", "read-search", "recent-searches", "read-directions",
}
