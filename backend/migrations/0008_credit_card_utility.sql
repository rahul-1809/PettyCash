-- Credit Card Utility tables (no sessions; persistent card list, settings, and entries).

CREATE TABLE IF NOT EXISTS credit_cards (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    created_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS credit_card_settings (
    id TEXT PRIMARY KEY,
    opening_balance TEXT NOT NULL DEFAULT '0',
    start_date TEXT NOT NULL DEFAULT '',
    end_date TEXT NOT NULL DEFAULT '',
    updated_by TEXT REFERENCES users(id),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS credit_card_entries (
    id TEXT PRIMARY KEY,
    card_id TEXT REFERENCES credit_cards(id) ON DELETE SET NULL,
    card_name TEXT NOT NULL DEFAULT '',
    entry_date TEXT NOT NULL,
    ledger TEXT NOT NULL DEFAULT 'Credit Card',
    memo TEXT NOT NULL DEFAULT '',
    receipt REAL NOT NULL DEFAULT 0,
    payment REAL NOT NULL DEFAULT 0,
    approved_by TEXT NOT NULL DEFAULT '',
    requested_by TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    project TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    attachment_json TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_credit_card_entries_card
    ON credit_card_entries(card_id, entry_date);
