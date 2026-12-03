CREATE TABLE display_moves (
    id TEXT PRIMARY KEY,
    accession TEXT NOT NULL REFERENCES specimen_cards(accession),
    from_cabinet TEXT REFERENCES display_cabinets(code),
    to_cabinet TEXT REFERENCES display_cabinets(code),
    room_receipt TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('transit','placed','returned')),
    opened_by TEXT NOT NULL,
    approved_by TEXT,
    CHECK (from_cabinet IS NOT to_cabinet)
);
CREATE UNIQUE INDEX unresolved_moves ON display_moves(accession) WHERE status='transit';

CREATE TABLE catalog_operations (
    sequence INTEGER PRIMARY KEY,
    operation TEXT NOT NULL CHECK(operation IN ('accession','move_started','move_checked','closure','reopen')),
    reference TEXT NOT NULL
);

CREATE TABLE catalog_changes (
    sequence INTEGER PRIMARY KEY REFERENCES catalog_operations(sequence),
    accession TEXT NOT NULL REFERENCES specimen_cards(accession),
    status TEXT NOT NULL CHECK (status IN ('display','stored','held')),
    cabinet TEXT REFERENCES display_cabinets(code),
    reason TEXT NOT NULL,
    actor TEXT NOT NULL,
    move_id TEXT REFERENCES display_moves(id),
    CHECK (status != 'display' OR cabinet IS NOT NULL)
);
CREATE INDEX latest_accession_status ON catalog_changes(accession,sequence DESC);

CREATE TABLE temporary_closures (
    ref TEXT PRIMARY KEY,
    hall TEXT NOT NULL REFERENCES gallery_halls(code),
    note TEXT NOT NULL,
    because_of TEXT NOT NULL,
    lifted_by TEXT,
    logged_by TEXT NOT NULL
);
CREATE UNIQUE INDEX one_active_hall_closure ON temporary_closures(hall) WHERE lifted_by IS NULL;
