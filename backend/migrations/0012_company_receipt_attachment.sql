-- Allow Finance to attach supporting documents/vouchers directly to company_receipts.

ALTER TABLE company_receipts ADD COLUMN attachment_json TEXT;
