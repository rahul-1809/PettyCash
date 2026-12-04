-- Store explicit Approved By and Requested By display names on synced/edited report items.

ALTER TABLE petty_cash_requests ADD COLUMN approved_by_name TEXT;
ALTER TABLE petty_cash_requests ADD COLUMN requested_by_name TEXT;

ALTER TABLE company_receipts ADD COLUMN approved_by_name TEXT;
ALTER TABLE company_receipts ADD COLUMN requested_by_name TEXT;
