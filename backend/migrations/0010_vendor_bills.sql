-- Vendor Bills table (isolated from Petty Cash Vault Balance and Reports).

CREATE TABLE IF NOT EXISTS vendor_bills (
    id TEXT PRIMARY KEY,
    bill_date TEXT NOT NULL,
    payment_mode TEXT NOT NULL,
    amount REAL NOT NULL,
    vendor_name TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    attachment_json TEXT,
    created_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_vendor_bills_date_mode
    ON vendor_bills(bill_date, payment_mode);
