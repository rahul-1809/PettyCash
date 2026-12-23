"""Vendor Bills service: isolated CRUD, filtering, caching, pagination, and Excel export."""

from __future__ import annotations

import base64
import calendar
import copy
import io
import json
import math
import re
import secrets
import threading
import time
import zipfile
from typing import Any, Dict, List, Optional

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from backend import database

_CACHE_LOCK = threading.Lock()
_LIST_CACHE: Dict[tuple, tuple[float, Dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 30.0

DEFAULT_PAYMENT_MODES = [
    "Cash",
    "UPI",
    "Credit Card",
    "Debit Card",
    "Bank Transfer",
    "Cheque",
    "Other",
]


def _marker() -> str:
    return database._placeholder()


def _invalidate_cache() -> None:
    with _CACHE_LOCK:
        _LIST_CACHE.clear()


def _resolve_month_bounds(
    month: Optional[str],
    start_date: Optional[str],
    end_date: Optional[str],
) -> tuple[str, str]:
    if month and month.strip():
        parts = month.strip().split("-")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            yr, mo = int(parts[0]), int(parts[1])
            if 1 <= mo <= 12:
                last_day = calendar.monthrange(yr, mo)[1]
                return f"{yr:04d}-{mo:02d}-01", f"{yr:04d}-{mo:02d}-{last_day:02d}"
    return (start_date or "").strip(), (end_date or "").strip()


def _compute_totals(data: Dict[str, Any]) -> tuple[float, float, float, float]:
    """Return (subtotal, cgst_9, sgst_9, total) with backwards compatibility for amount-only payloads."""
    raw_sub = data.get("subtotal")
    raw_cgst = data.get("cgst_9")
    raw_sgst = data.get("sgst_9")
    raw_amt = data.get("amount")

    has_breakdown = any(v is not None and v != "" for v in (raw_sub, raw_cgst, raw_sgst))
    if has_breakdown:
        subtotal = round(float(raw_sub or 0), 2)
        cgst_9 = round(float(raw_cgst or 0), 2)
        sgst_9 = round(float(raw_sgst or 0), 2)
        if subtotal == 0 and cgst_9 == 0 and sgst_9 == 0 and raw_amt:
            subtotal = round(float(raw_amt), 2)
        total = round(subtotal + cgst_9 + sgst_9, 2)
    else:
        total = round(float(raw_amt or 0), 2)
        subtotal = total
        cgst_9 = 0.0
        sgst_9 = 0.0

    if subtotal < 0 or cgst_9 < 0 or sgst_9 < 0:
        raise ValueError("Subtotal, CGST, and SGST cannot be negative.")
    if total <= 0:
        raise ValueError("Total amount must be greater than zero.")
    return subtotal, cgst_9, sgst_9, total


def _row_to_bill(row: Any) -> Dict[str, Any]:
    attachment = None
    raw_att = row["attachment_json"]
    if raw_att:
        try:
            attachment = json.loads(raw_att)
        except (TypeError, ValueError):
            attachment = None
    keys = set(row.keys()) if hasattr(row, "keys") else set()
    amt = round(float(row["amount"] or 0), 2)
    subtotal = round(float(row["subtotal"] or 0), 2) if "subtotal" in keys else amt
    cgst_9 = round(float(row["cgst_9"] or 0), 2) if "cgst_9" in keys else 0.0
    sgst_9 = round(float(row["sgst_9"] or 0), 2) if "sgst_9" in keys else 0.0
    if subtotal == 0 and cgst_9 == 0 and sgst_9 == 0 and amt > 0:
        subtotal = amt
    total = round(subtotal + cgst_9 + sgst_9, 2) if (subtotal or cgst_9 or sgst_9) else amt
    return {
        "id": row["id"],
        "date": row["bill_date"],
        "payment_mode": row["payment_mode"] or "",
        "amount": total,
        "total": total,
        "category": (row["category"] or "") if "category" in keys else "",
        "ledger": (row["ledger"] or "") if "ledger" in keys else "",
        "supplier": (row["supplier"] or "") if "supplier" in keys else "",
        "invoice_no": (row["invoice_no"] or "") if "invoice_no" in keys else "",
        "invoice_date": (row["invoice_date"] or "") if "invoice_date" in keys else "",
        "purpose": (row["purpose"] or "") if "purpose" in keys else "",
        "subtotal": subtotal,
        "cgst_9": cgst_9,
        "sgst_9": sgst_9,
        "vendor_name": row["vendor_name"] or "",
        "description": row["description"] or "",
        "attachment": attachment,
        "created_by": row["created_by"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_vendor_bills(
    month: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    payment_mode: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 25,
) -> Dict[str, Any]:
    """Return filtered vendor bills, mode breakdown, summary totals, and pagination metadata."""
    p_start, p_end = _resolve_month_bounds(month, start_date, end_date)
    norm_mode = (payment_mode or "").strip()
    if norm_mode.upper() == "ALL":
        norm_mode = ""
    norm_search = (search or "").strip()
    safe_page = max(1, int(page or 1))
    safe_page_size = max(1, min(500, int(page_size or 25)))
    cache_key = (p_start, p_end, norm_mode.lower(), norm_search.lower(), safe_page, safe_page_size)

    with _CACHE_LOCK:
        cached = _LIST_CACHE.get(cache_key)
        if cached and (time.monotonic() - cached[0]) < _CACHE_TTL_SECONDS:
            return copy.deepcopy(cached[1])

    marker = _marker()
    where_clauses: List[str] = []
    params: List[Any] = []

    if p_start:
        where_clauses.append(f"bill_date >= {marker}")
        params.append(p_start)
    if p_end:
        where_clauses.append(f"bill_date <= {marker}")
        params.append(p_end)
    if norm_mode:
        where_clauses.append(f"LOWER(payment_mode) = LOWER({marker})")
        params.append(norm_mode)
    if norm_search:
        like = f"%{norm_search}%"
        where_clauses.append(
            f"(LOWER(vendor_name) LIKE LOWER({marker}) OR LOWER(description) LIKE LOWER({marker}) "
            f"OR LOWER(payment_mode) LIKE LOWER({marker}) OR LOWER(supplier) LIKE LOWER({marker}) "
            f"OR LOWER(invoice_no) LIKE LOWER({marker}) OR LOWER(category) LIKE LOWER({marker}) "
            f"OR LOWER(ledger) LIKE LOWER({marker}) OR LOWER(purpose) LIKE LOWER({marker}))"
        )
        params.extend([like] * 8)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    with database.get_connection() as connection:
        rows = connection.execute(
            f"""
            SELECT * FROM vendor_bills
            {where_sql}
            ORDER BY bill_date DESC, created_at DESC
            """,
            tuple(params),
        ).fetchall()

        mode_rows = connection.execute(
            "SELECT DISTINCT payment_mode FROM vendor_bills"
        ).fetchall()

    bills = [_row_to_bill(r) for r in rows]
    total_amount = round(sum(b["amount"] for b in bills), 2)
    by_mode_map: Dict[str, Dict[str, Any]] = {}
    for b in bills:
        m = b["payment_mode"] or "Other"
        entry = by_mode_map.setdefault(m, {"mode": m, "count": 0, "amount": 0.0})
        entry["count"] += 1
        entry["amount"] = round(entry["amount"] + b["amount"], 2)

    by_mode = sorted(by_mode_map.values(), key=lambda x: (-x["amount"], x["mode"].lower()))
    available_modes = list(DEFAULT_PAYMENT_MODES)
    existing_lower = {m.lower() for m in available_modes}
    for r in sorted(mode_rows, key=lambda row: (row["payment_mode"] or "").lower()):
        pm = (r["payment_mode"] or "").strip()
        if pm and pm.lower() not in existing_lower:
            available_modes.append(pm)
            existing_lower.add(pm.lower())

    total_items = len(bills)
    total_pages = max(1, math.ceil(total_items / safe_page_size))
    result = {
        "bills": bills,
        "available_modes": available_modes,
        "start_date": p_start,
        "end_date": p_end,
        "summary": {
            "total_bills": total_items,
            "total_amount": total_amount,
            "by_mode": by_mode,
        },
        "pagination": {
            "total": total_items,
            "page": min(safe_page, total_pages),
            "page_size": safe_page_size,
            "total_pages": total_pages,
        },
    }

    with _CACHE_LOCK:
        _LIST_CACHE[cache_key] = (time.monotonic(), copy.deepcopy(result))

    return result


def create_vendor_bill(data: Dict[str, Any], actor_id: str) -> Dict[str, Any]:
    bill_date = (data.get("date") or "").strip()
    payment_mode = (data.get("payment_mode") or "").strip()
    if not bill_date:
        raise ValueError("Date is required.")
    if not payment_mode:
        raise ValueError("Mode of transaction is required.")
    subtotal, cgst_9, sgst_9, total = _compute_totals(data)

    category = (data.get("category") or "").strip()
    ledger = (data.get("ledger") or "").strip()
    supplier = (data.get("supplier") or "").strip()
    invoice_no = (data.get("invoice_no") or "").strip()
    invoice_date = (data.get("invoice_date") or "").strip()
    purpose = (data.get("purpose") or "").strip()
    vendor_name = (data.get("vendor_name") or "").strip() or supplier
    description = (data.get("description") or "").strip() or purpose
    attachment_json = json.dumps(data["attachment"]) if data.get("attachment") else None

    bill_id = f"vb_{secrets.token_hex(10)}"
    timestamp = database.now_iso()
    marker = _marker()

    with database.get_connection() as connection:
        connection.execute(
            f"""
            INSERT INTO vendor_bills (
                id, bill_date, payment_mode, amount, vendor_name, description,
                category, ledger, supplier, invoice_no, invoice_date, purpose,
                subtotal, cgst_9, sgst_9,
                attachment_json, created_by, created_at, updated_at
            ) VALUES (
                {marker}, {marker}, {marker}, {marker}, {marker}, {marker},
                {marker}, {marker}, {marker}, {marker}, {marker}, {marker},
                {marker}, {marker}, {marker},
                {marker}, {marker}, {marker}, {marker}
            )
            """,
            (
                bill_id,
                bill_date,
                payment_mode,
                total,
                vendor_name,
                description,
                category,
                ledger,
                supplier,
                invoice_no,
                invoice_date,
                purpose,
                subtotal,
                cgst_9,
                sgst_9,
                attachment_json,
                actor_id,
                timestamp,
                timestamp,
            ),
        )
        connection.commit()
        row = connection.execute(
            f"SELECT * FROM vendor_bills WHERE id = {marker}",
            (bill_id,),
        ).fetchone()

    _invalidate_cache()
    return _row_to_bill(row)


def update_vendor_bill(bill_id: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    bill_date = (data.get("date") or "").strip()
    payment_mode = (data.get("payment_mode") or "").strip()
    if not bill_date:
        raise ValueError("Date is required.")
    if not payment_mode:
        raise ValueError("Mode of transaction is required.")
    subtotal, cgst_9, sgst_9, total = _compute_totals(data)

    category = (data.get("category") or "").strip()
    ledger = (data.get("ledger") or "").strip()
    supplier = (data.get("supplier") or "").strip()
    invoice_no = (data.get("invoice_no") or "").strip()
    invoice_date = (data.get("invoice_date") or "").strip()
    purpose = (data.get("purpose") or "").strip()
    vendor_name = (data.get("vendor_name") or "").strip() or supplier
    description = (data.get("description") or "").strip() or purpose

    marker = _marker()
    timestamp = database.now_iso()

    with database.get_connection() as connection:
        existing = connection.execute(
            f"SELECT * FROM vendor_bills WHERE id = {marker}",
            (bill_id,),
        ).fetchone()
        if not existing:
            return None

        attachment_json = (
            json.dumps(data["attachment"])
            if "attachment" in data and data["attachment"] is not None
            else (None if "attachment" in data else existing["attachment_json"])
        )

        connection.execute(
            f"""
            UPDATE vendor_bills
            SET bill_date = {marker},
                payment_mode = {marker},
                amount = {marker},
                vendor_name = {marker},
                description = {marker},
                category = {marker},
                ledger = {marker},
                supplier = {marker},
                invoice_no = {marker},
                invoice_date = {marker},
                purpose = {marker},
                subtotal = {marker},
                cgst_9 = {marker},
                sgst_9 = {marker},
                attachment_json = {marker},
                updated_at = {marker}
            WHERE id = {marker}
            """,
            (
                bill_date,
                payment_mode,
                total,
                vendor_name,
                description,
                category,
                ledger,
                supplier,
                invoice_no,
                invoice_date,
                purpose,
                subtotal,
                cgst_9,
                sgst_9,
                attachment_json,
                timestamp,
                bill_id,
            ),
        )
        connection.commit()
        row = connection.execute(
            f"SELECT * FROM vendor_bills WHERE id = {marker}",
            (bill_id,),
        ).fetchone()

    _invalidate_cache()
    return _row_to_bill(row)


def delete_vendor_bill(bill_id: str) -> bool:
    marker = _marker()
    with database.get_connection() as connection:
        existing = connection.execute(
            f"SELECT id FROM vendor_bills WHERE id = {marker}",
            (bill_id,),
        ).fetchone()
        if not existing:
            return False
        connection.execute(
            f"DELETE FROM vendor_bills WHERE id = {marker}",
            (bill_id,),
        )
        connection.commit()
    _invalidate_cache()
    return True


def _fmt_dmy(val: Optional[str]) -> str:
    s = str(val or "").strip()
    if not s:
        return ""
    date_part = s.split("T")[0].split(" ")[0].strip()
    parts = date_part.split("-")
    if len(parts) == 3 and len(parts[0]) == 4:
        return f"{parts[2]}-{parts[1]}-{parts[0]}"
    return date_part


def generate_vendor_bills_excel(
    bills: List[Dict[str, Any]],
    start_date: str = "",
    end_date: str = "",
    hyperlink_map: Optional[Dict[int, str]] = None,
) -> io.BytesIO:
    """Generate a styled Excel workbook for Vendor Bills (with optional relative hyperlinks)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Vendor Bills"

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    total_fill = PatternFill(start_color="ECFDF5", end_color="ECFDF5", fill_type="solid")
    total_font = Font(color="065F46", bold=True, size=11)
    link_font = Font(color="2563EB", underline="single", size=11)

    title_text = "Vendor Bills Report"
    if start_date or end_date:
        title_text += f" ({_fmt_dmy(start_date) or 'Beginning'} to {_fmt_dmy(end_date) or 'Present'})"
    ws.merge_cells("A1:M1")
    ws["A1"] = title_text
    ws["A1"].font = Font(bold=True, size=14, color="0F172A")
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 26

    headers = [
        "Date",
        "Mode of Transaction",
        "Category",
        "Ledger",
        "Supplier",
        "Invoice No.",
        "Invoice Date",
        "Purpose",
        "Subtotal (INR)",
        "CGST 9% (INR)",
        "SGST 9% (INR)",
        "Total (INR)",
        "Attachment",
    ]
    numeric_cols = {9, 10, 11, 12}
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=3, column=col_idx, value=h)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(
            horizontal="right" if col_idx in numeric_cols else "left",
            vertical="center",
        )
    ws.row_dimensions[3].height = 22

    total_sub = 0.0
    total_cgst = 0.0
    total_sgst = 0.0
    total_amount = 0.0
    for bill_idx, b in enumerate(bills):
        row_idx = bill_idx + 4
        amt = round(float(b.get("total") or b.get("amount") or 0), 2)
        sub = round(float(b.get("subtotal") or amt), 2)
        cgst = round(float(b.get("cgst_9") or 0), 2)
        sgst = round(float(b.get("sgst_9") or 0), 2)
        total_sub += sub
        total_cgst += cgst
        total_sgst += sgst
        total_amount += amt

        ws.cell(row=row_idx, column=1, value=_fmt_dmy(b.get("date") or ""))
        ws.cell(row=row_idx, column=2, value=str(b.get("payment_mode") or ""))
        ws.cell(row=row_idx, column=3, value=str(b.get("category") or ""))
        ws.cell(row=row_idx, column=4, value=str(b.get("ledger") or ""))
        ws.cell(row=row_idx, column=5, value=str(b.get("supplier") or b.get("vendor_name") or ""))
        ws.cell(row=row_idx, column=6, value=str(b.get("invoice_no") or ""))
        ws.cell(row=row_idx, column=7, value=_fmt_dmy(b.get("invoice_date") or ""))
        ws.cell(row=row_idx, column=8, value=str(b.get("purpose") or b.get("description") or ""))
        for col_idx, val in ((9, sub), (10, cgst), (11, sgst), (12, amt)):
            c = ws.cell(row=row_idx, column=col_idx, value=val)
            c.number_format = "#,##0.00"
            c.alignment = Alignment(horizontal="right")
        att = b.get("attachment")
        att_cell = ws.cell(row=row_idx, column=13, value=att.get("name", "") if isinstance(att, dict) else "")
        if hyperlink_map and bill_idx in hyperlink_map:
            att_cell.hyperlink = hyperlink_map[bill_idx]
            att_cell.font = link_font

    total_row = len(bills) + 4
    for col_idx in range(1, 14):
        ws.cell(row=total_row, column=col_idx).fill = total_fill
    ws.cell(row=total_row, column=1, value="TOTAL").font = total_font
    for col_idx, val in ((9, total_sub), (10, total_cgst), (11, total_sgst), (12, total_amount)):
        c = ws.cell(row=total_row, column=col_idx, value=round(val, 2))
        c.font = total_font
        c.number_format = "#,##0.00"
        c.alignment = Alignment(horizontal="right")

    col_widths = [13, 20, 18, 30, 22, 14, 13, 30, 15, 14, 14, 16, 26]
    for col_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(col_idx)].width = width

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def generate_vendor_bills_zip_bundle(
    bills: List[Dict[str, Any]],
    start_date: str = "",
    end_date: str = "",
) -> io.BytesIO:
    """Create a ZIP bundle containing Vendor_Bills.xlsx with relative hyperlinks and all attachments."""
    hyperlink_map: Dict[int, str] = {}
    used_names: set[str] = set()
    attachment_files: List[tuple[str, bytes]] = []

    for idx, b in enumerate(bills):
        att = b.get("attachment")
        if not isinstance(att, dict) or not att.get("data"):
            continue
        raw_name = str(att.get("name") or f"attachment_{idx + 1}")
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name).strip("._") or f"attachment_{idx + 1}"
        # Ensure unique filename inside attachments/
        candidate = safe_name
        counter = 1
        stem, dot, ext = safe_name.rpartition(".")
        if not stem:
            stem, dot, ext = safe_name, "", ""
        while candidate.lower() in used_names:
            candidate = f"{stem}_{counter}{dot}{ext}"
            counter += 1
        used_names.add(candidate.lower())

        try:
            file_bytes = base64.b64decode(att["data"])
        except Exception:
            continue

        rel_path = f"attachments/{candidate}"
        hyperlink_map[idx] = rel_path
        attachment_files.append((rel_path, file_bytes))

    excel_buf = generate_vendor_bills_excel(
        bills=bills,
        start_date=start_date,
        end_date=end_date,
        hyperlink_map=hyperlink_map,
    )

    zip_buf = io.BytesIO()
    suffix = f"{_fmt_dmy(start_date) or 'All'}_to_{_fmt_dmy(end_date) or 'Current'}" if (start_date or end_date) else "All"
    xlsx_name = f"Vendor_Bills_{suffix}.xlsx".replace(" ", "_").replace("/", "-")

    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(xlsx_name, excel_buf.getvalue())
        for rel_path, file_bytes in attachment_files:
            zf.writestr(rel_path, file_bytes)

    zip_buf.seek(0)
    return zip_buf
