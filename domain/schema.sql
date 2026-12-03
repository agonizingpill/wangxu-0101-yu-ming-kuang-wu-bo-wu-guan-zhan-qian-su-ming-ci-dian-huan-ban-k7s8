CREATE TABLE mineral_species (
    code TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    label_key TEXT NOT NULL UNIQUE,
    crystal_system TEXT NOT NULL CHECK (crystal_system IN ('cubic','trigonal','orthorhombic','monoclinic','hexagonal','tetragonal','triclinic')),
    group_label TEXT NOT NULL
);

CREATE TABLE gallery_halls (
    code TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    is_open INTEGER NOT NULL CHECK (is_open IN (0,1))
);

CREATE TABLE display_cabinets (
    code TEXT PRIMARY KEY,
    hall TEXT NOT NULL REFERENCES gallery_halls(code),
    caption TEXT NOT NULL,
    available_slots INTEGER NOT NULL CHECK (available_slots BETWEEN 1 AND 48)
);

CREATE TABLE specimen_cards (
    accession TEXT PRIMARY KEY,
    mineral TEXT NOT NULL REFERENCES mineral_species(code),
    source_label TEXT NOT NULL,
    loan_condition TEXT NOT NULL CHECK (loan_condition IN ('permanent','borrowed','education')),
    acquisition_year INTEGER NOT NULL CHECK (acquisition_year BETWEEN 1750 AND 2050)
);

CREATE TABLE glossary_editions (
    id TEXT PRIMARY KEY,
    predecessor TEXT REFERENCES glossary_editions(id),
    title TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('draft','current','superseded')),
    seal_ref TEXT UNIQUE,
    sealed_by TEXT,
    content_digest TEXT,
    CHECK (
        (state='draft' AND seal_ref IS NULL AND content_digest IS NULL)
        OR (state IN ('current','superseded') AND seal_ref IS NOT NULL AND sealed_by IS NOT NULL AND length(content_digest)=64)
    )
);

CREATE UNIQUE INDEX one_current_glossary ON glossary_editions(state) WHERE state='current';

CREATE TABLE name_claims (
    edition TEXT NOT NULL REFERENCES glossary_editions(id),
    alias TEXT NOT NULL,
    alias_key TEXT NOT NULL,
    region TEXT NOT NULL,
    hall_scope TEXT NOT NULL,
    mineral TEXT NOT NULL REFERENCES mineral_species(code),
    source_ref TEXT NOT NULL,
    wording_note TEXT NOT NULL,
    verdict TEXT NOT NULL CHECK (verdict IN ('pending','accepted','rejected','removed')),
    checked_by TEXT,
    review_note TEXT,
    PRIMARY KEY (edition,alias_key,region,hall_scope,mineral)
);

CREATE TABLE glossary_handoffs (
    edition TEXT PRIMARY KEY REFERENCES glossary_editions(id),
    specimen_label_check TEXT NOT NULL UNIQUE,
    manifest TEXT NOT NULL,
    accepted_terms INTEGER NOT NULL CHECK (accepted_terms>=1),
    previous_digest TEXT,
    signed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
