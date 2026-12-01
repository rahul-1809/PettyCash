"""Credit Card Utility service: persistent cards, entries, Excel import, and summary calculation."""

from __future__ import annotations

import json
import secrets
from typing import Any, Dict, List, Optional

from backend import database
from backend.excel_service import parse_petty_cash_file, recalculate_summary


def _marker() -> str:
    return database._placeholder()


def _row_to_card(row: Any) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
    }


def _row_to_entry(row: Any) -> Dict[str, Any]:
    attachment = None
    raw_att = row["attachment_json"]
    if raw_att:
        try:
            attachment = json.loads(raw_att)
        except (TypeError, ValueError):
            attachment = None
    return {
        "id": row["id"],
        "card_id": row["card_id"] or "",
        "card": row["card_name"] or "",
        "date": row["entry_date"],
        "ledger": row["ledger"] or "Credit Card",
        "memo": row["memo"] or "",
        "receipt": float(row["receipt"] or 0),
        "payment": float(row["payment"] or 0),
        "approved_by": row["approved_by"] or "",
        "requested_by": row["requested_by"] or "",
        "category": row["category"] or "",
        "project": row["project"] or "",
        "notes": row["notes"] or "",
        "attachment": attachment,
    }


def list_credit_cards() -> List[Dict[str, Any]]:
    """Return all configured credit cards ordered alphabetically."""
    with database.get_connection() as connection:
        rows = connection.execute(
            "SELECT id, name, created_by, created_at FROM credit_cards ORDER BY LOWER(name) ASC"
        ).fetchall()
    return [_row_to_card(r) for r in rows]


def create_credit_card(name: str, actor_id: str) -> Dict[str, Any]:
    """Create a new credit card with just a name (case-insensitive unique)."""
    cleaned = (name or "").strip()
    if not cleaned:
        raise ValueError("Credit card name is required.")
    if len(cleaned) > 80:
        raise ValueError("Credit card name must be 80 characters or fewer.")

    marker = _marker()
    timestamp = database.now_iso()
    card_id = f"cc_{secrets.token_hex(8)}"

    with database.get_connection() as connection:
        existing = connection.execute(
            f"SELECT id FROM credit_cards WHERE LOWER(name) = LOWER({marker})",
            (cleaned,),
        ).fetchone()
        if existing:
            raise ValueError(f"Credit card '{cleaned}' already exists.")

        connection.execute(
            f"""
            INSERT INTO credit_cards (id, name, created_by, created_at)
            VALUES ({marker}, {marker}, {marker}, {marker})
            """,
            (card_id, cleaned, actor_id, timestamp),
        )
        connection.commit()

    return {
        "id": card_id,
        "name": cleaned,
        "created_by": actor_id,
        "created_at": timestamp,
    }


def delete_credit_card(card_id: str) -> bool:
    """Delete a credit card by ID while preserving existing entry labels."""
    marker = _marker()
    with database.get_connection() as connection:
        existing = connection.execute(
            f"SELECT id FROM credit_cards WHERE id = {marker}",
            (card_id,),
        ).fetchone()
        if not existing:
            return False
        connection.execute(
            f"UPDATE credit_card_entries SET card_id = NULL WHERE card_id = {marker}",
            (card_id,),
        )
        connection.execute(
            f"DELETE FROM credit_cards WHERE id = {marker}",
            (card_id,),
        )
        connection.commit()
    return True


def _resolve_card(
    connection: Any,
    card_id: Optional[str],
    card_name: Optional[str] = None,
) -> tuple[Optional[str], str]:
    """Resolve (card_id, card_name) from credit_cards."""
    marker = _marker()
    if card_id:
        row = connection.execute(
            f"SELECT id, name FROM credit_cards WHERE id = {marker}",
            (card_id,),
        ).fetchone()
        if row:
            return row["id"], row["name"]
    if card_name and card_name.strip():
        row = connection.execute(
            f"SELECT id, name FROM credit_cards WHERE LOWER(name) = LOWER({marker})",
            (card_name.strip(),),
        ).fetchone()
        if row:
            return row["id"], row["name"]
        return None, card_name.strip()
    return None, ""


def get_credit_card_workspace(card_id: Optional[str] = None) -> Dict[str, Any]:
    """Return cards, settings, filtered entries with running balance, and summary."""
    marker = _marker()
    with database.get_connection() as connection:
        cards = [
            _row_to_card(r)
            for r in connection.execute(
                "SELECT id, name, created_by, created_at FROM credit_cards ORDER BY LOWER(name) ASC"
            ).fetchall()
        ]
        settings_row = connection.execute(
            "SELECT opening_balance, start_date, end_date FROM credit_card_settings WHERE id = 'default'"
        ).fetchone()

        opening_balance = float(settings_row["opening_balance"]) if settings_row else 0.0
        start_date = settings_row["start_date"] if settings_row else ""
        end_date = settings_row["end_date"] if settings_row else ""

        if card_id and card_id != "ALL":
            entry_rows = connection.execute(
                f"""
                SELECT * FROM credit_card_entries
                WHERE card_id = {marker}
                ORDER BY entry_date ASC, sort_order ASC, created_at ASC
                """,
                (card_id,),
            ).fetchall()
        else:
            entry_rows = connection.execute(
                """
                SELECT * FROM credit_card_entries
                ORDER BY entry_date ASC, sort_order ASC, created_at ASC
                """
            ).fetchall()

    card_name_by_id = {c["id"]: c["name"] for c in cards}
    entries: List[Dict[str, Any]] = []
    running = opening_balance
    for row in entry_rows:
        item = _row_to_entry(row)
        if item["card_id"] and item["card_id"] in card_name_by_id:
            item["card"] = card_name_by_id[item["card_id"]]
        running += float(item["receipt"]) - float(item["payment"])
        item["balance"] = round(running, 2)
        entries.append(item)

    summary = recalculate_summary(
        opening_balance=opening_balance,
        start_date=start_date,
        end_date=end_date,
        transactions=entries,
    )

    return {
        "cards": cards,
        "opening_balance": opening_balance,
        "start_date": start_date,
        "end_date": end_date,
        "transactions": entries,
        "summary": summary,
    }


def update_credit_card_settings(
    opening_balance: float,
    start_date: str,
    end_date: str,
    actor_id: str,
) -> Dict[str, Any]:
    """Persist opening balance and date range settings for Credit Card Utility."""
    marker = _marker()
    timestamp = database.now_iso()
    with database.get_connection() as connection:
        existing = connection.execute(
            "SELECT id FROM credit_card_settings WHERE id = 'default'"
        ).fetchone()
        if existing:
            connection.execute(
                f"""
                UPDATE credit_card_settings
                SET opening_balance = {marker}, start_date = {marker}, end_date = {marker},
                    updated_by = {marker}, updated_at = {marker}
                WHERE id = 'default'
                """,
                (str(float(opening_balance)), start_date or "", end_date or "", actor_id, timestamp),
            )
        else:
            connection.execute(
                f"""
                INSERT INTO credit_card_settings (id, opening_balance, start_date, end_date, updated_by, updated_at)
                VALUES ('default', {marker}, {marker}, {marker}, {marker}, {marker})
                """,
                (str(float(opening_balance)), start_date or "", end_date or "", actor_id, timestamp),
            )
        connection.commit()

    return {
        "opening_balance": float(opening_balance),
        "start_date": start_date or "",
        "end_date": end_date or "",
    }


def create_credit_card_entry(data: Dict[str, Any], actor_id: str) -> Dict[str, Any]:
    """Insert a new credit card entry."""
    marker = _marker()
    timestamp = database.now_iso()
    entry_id = f"cce_{secrets.token_hex(10)}"

    with database.get_connection() as connection:
        resolved_card_id, resolved_card_name = _resolve_card(
            connection,
            data.get("card_id"),
            data.get("card"),
        )
        max_row = connection.execute(
            "SELECT COALESCE(MAX(sort_order), 0) AS max_sort FROM credit_card_entries"
        ).fetchone()
        next_sort = int(max_row["max_sort"] or 0) + 1
        attachment_json = json.dumps(data["attachment"]) if data.get("attachment") else None

        connection.execute(
            f"""
            INSERT INTO credit_card_entries (
                id, card_id, card_name, entry_date, ledger, memo, receipt, payment,
                approved_by, requested_by, category, project, notes, attachment_json,
                sort_order, created_by, created_at, updated_at
            ) VALUES (
                {marker}, {marker}, {marker}, {marker}, {marker}, {marker}, {marker}, {marker},
                {marker}, {marker}, {marker}, {marker}, {marker}, {marker},
                {marker}, {marker}, {marker}, {marker}
            )
            """,
            (
                entry_id,
                resolved_card_id,
                resolved_card_name,
                str(data.get("date") or ""),
                str(data.get("ledger") or "Credit Card"),
                str(data.get("memo") or ""),
                float(data.get("receipt") or 0),
                float(data.get("payment") or 0),
                str(data.get("approved_by") or ""),
                str(data.get("requested_by") or ""),
                str(data.get("category") or ""),
                str(data.get("project") or ""),
                str(data.get("notes") or ""),
                attachment_json,
                next_sort,
                actor_id,
                timestamp,
                timestamp,
            ),
        )
        connection.commit()
        row = connection.execute(
            f"SELECT * FROM credit_card_entries WHERE id = {marker}",
            (entry_id,),
        ).fetchone()

    return _row_to_entry(row)


def update_credit_card_entry(entry_id: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Update an existing credit card entry."""
    marker = _marker()
    timestamp = database.now_iso()

    with database.get_connection() as connection:
        existing = connection.execute(
            f"SELECT * FROM credit_card_entries WHERE id = {marker}",
            (entry_id,),
        ).fetchone()
        if not existing:
            return None

        resolved_card_id, resolved_card_name = _resolve_card(
            connection,
            data.get("card_id"),
            data.get("card"),
        )
        attachment_json = (
            json.dumps(data["attachment"])
            if "attachment" in data and data["attachment"] is not None
            else (None if "attachment" in data else existing["attachment_json"])
        )

        connection.execute(
            f"""
            UPDATE credit_card_entries
            SET card_id = {marker},
                card_name = {marker},
                entry_date = {marker},
                ledger = {marker},
                memo = {marker},
                receipt = {marker},
                payment = {marker},
                approved_by = {marker},
                requested_by = {marker},
                category = {marker},
                project = {marker},
                notes = {marker},
                attachment_json = {marker},
                updated_at = {marker}
            WHERE id = {marker}
            """,
            (
                resolved_card_id,
                resolved_card_name,
                str(data.get("date") or existing["entry_date"]),
                str(data.get("ledger") or "Credit Card"),
                str(data.get("memo") or ""),
                float(data.get("receipt") or 0),
                float(data.get("payment") or 0),
                str(data.get("approved_by") or ""),
                str(data.get("requested_by") or ""),
                str(data.get("category") or ""),
                str(data.get("project") or ""),
                str(data.get("notes") or ""),
                attachment_json,
                timestamp,
                entry_id,
            ),
        )
        connection.commit()
        row = connection.execute(
            f"SELECT * FROM credit_card_entries WHERE id = {marker}",
            (entry_id,),
        ).fetchone()

    return _row_to_entry(row)


def delete_credit_card_entry(entry_id: str) -> bool:
    """Delete a credit card entry."""
    marker = _marker()
    with database.get_connection() as connection:
        existing = connection.execute(
            f"SELECT id FROM credit_card_entries WHERE id = {marker}",
            (entry_id,),
        ).fetchone()
        if not existing:
            return False
        connection.execute(
            f"DELETE FROM credit_card_entries WHERE id = {marker}",
            (entry_id,),
        )
        connection.commit()
    return True


def import_credit_card_excel(
    content: bytes,
    card_id: Optional[str],
    actor_id: str,
) -> Dict[str, Any]:
    """Parse an uploaded Excel workbook and append its rows into credit_card_entries."""
    parsed = parse_petty_cash_file(content)
    txs = parsed.get("transactions") or []
    marker = _marker()
    timestamp = database.now_iso()

    with database.get_connection() as connection:
        existing_count = connection.execute(
            "SELECT COUNT(*) AS cnt FROM credit_card_entries"
        ).fetchone()["cnt"]
        resolved_card_id, resolved_card_name = _resolve_card(connection, card_id, None)
        max_row = connection.execute(
            "SELECT COALESCE(MAX(sort_order), 0) AS max_sort FROM credit_card_entries"
        ).fetchone()
        sort_order = int(max_row["max_sort"] or 0)

        for tx in txs:
            sort_order += 1
            entry_id = f"cce_{secrets.token_hex(10)}"
            row_card_id = resolved_card_id
            row_card_name = resolved_card_name
            if not row_card_id and tx.get("card"):
                row_card_id, row_card_name = _resolve_card(connection, None, str(tx.get("card")))

            connection.execute(
                f"""
                INSERT INTO credit_card_entries (
                    id, card_id, card_name, entry_date, ledger, memo, receipt, payment,
                    approved_by, requested_by, category, project, notes, attachment_json,
                    sort_order, created_by, created_at, updated_at
                ) VALUES (
                    {marker}, {marker}, {marker}, {marker}, {marker}, {marker}, {marker}, {marker},
                    {marker}, {marker}, {marker}, {marker}, {marker}, NULL,
                    {marker}, {marker}, {marker}, {marker}
                )
                """,
                (
                    entry_id,
                    row_card_id,
                    row_card_name,
                    str(tx.get("date") or ""),
                    str(tx.get("ledger") or "Credit Card"),
                    str(tx.get("memo") or ""),
                    float(tx.get("receipt") or 0),
                    float(tx.get("payment") or 0),
                    str(tx.get("approved_by") or ""),
                    str(tx.get("requested_by") or ""),
                    str(tx.get("category") or ""),
                    str(tx.get("project") or ""),
                    str(tx.get("notes") or ""),
                    sort_order,
                    actor_id,
                    timestamp,
                    timestamp,
                ),
            )

        if existing_count == 0 and (
            parsed.get("opening_balance") or parsed.get("start_date") or parsed.get("end_date")
        ):
            connection.execute(
                f"""
                INSERT INTO credit_card_settings (id, opening_balance, start_date, end_date, updated_by, updated_at)
                VALUES ('default', {marker}, {marker}, {marker}, {marker}, {marker})
                ON CONFLICT (id) DO UPDATE SET
                    opening_balance = excluded.opening_balance,
                    start_date = excluded.start_date,
                    end_date = excluded.end_date,
                    updated_by = excluded.updated_by,
                    updated_at = excluded.updated_at
                """,
                (
                    str(float(parsed.get("opening_balance") or 0)),
                    str(parsed.get("start_date") or ""),
                    str(parsed.get("end_date") or ""),
                    actor_id,
                    timestamp,
                ),
            )
        connection.commit()

    return {"imported_count": len(txs)}
