CREATE TABLE label_lookups (
    request_id TEXT PRIMARY KEY,
    fingerprint TEXT NOT NULL CHECK (length(fingerprint)=64),
    edition TEXT NOT NULL REFERENCES glossary_editions(id),
    catalog_sequence INTEGER NOT NULL CHECK (catalog_sequence>=0),
    state TEXT NOT NULL CHECK (state IN ('hit','ambiguous','unlisted','not_on_display')),
    query_text TEXT NOT NULL,
    canonical_result TEXT NOT NULL,
    requesting_role TEXT NOT NULL,
    queried_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);

CREATE TABLE lookup_hits (
    request_id TEXT NOT NULL REFERENCES label_lookups(request_id),
    accession TEXT NOT NULL REFERENCES specimen_cards(accession),
    position INTEGER NOT NULL CHECK (position>0),
    cabinet TEXT NOT NULL REFERENCES display_cabinets(code),
    snapshot_sequence INTEGER NOT NULL REFERENCES catalog_changes(sequence),
    PRIMARY KEY (request_id,position),
    UNIQUE (request_id,accession)
);

CREATE TABLE visitor_referrals (
    request_id TEXT PRIMARY KEY REFERENCES label_lookups(request_id),
    accession TEXT NOT NULL REFERENCES specimen_cards(accession),
    slip_ref TEXT NOT NULL UNIQUE,
    current_edition TEXT NOT NULL REFERENCES glossary_editions(id),
    confirmation_sequence INTEGER NOT NULL REFERENCES catalog_changes(sequence),
    prepared_by TEXT NOT NULL
);
