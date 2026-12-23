-- Add structured invoice & GST columns to vendor_bills.

ALTER TABLE vendor_bills ADD COLUMN category TEXT NOT NULL DEFAULT '';
ALTER TABLE vendor_bills ADD COLUMN ledger TEXT NOT NULL DEFAULT '';
ALTER TABLE vendor_bills ADD COLUMN supplier TEXT NOT NULL DEFAULT '';
ALTER TABLE vendor_bills ADD COLUMN invoice_no TEXT NOT NULL DEFAULT '';
ALTER TABLE vendor_bills ADD COLUMN invoice_date TEXT NOT NULL DEFAULT '';
ALTER TABLE vendor_bills ADD COLUMN purpose TEXT NOT NULL DEFAULT '';
ALTER TABLE vendor_bills ADD COLUMN subtotal REAL NOT NULL DEFAULT 0;
ALTER TABLE vendor_bills ADD COLUMN cgst_9 REAL NOT NULL DEFAULT 0;
ALTER TABLE vendor_bills ADD COLUMN sgst_9 REAL NOT NULL DEFAULT 0;
