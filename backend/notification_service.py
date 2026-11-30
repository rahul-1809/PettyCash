"""Notification persistence with independently configurable delivery channels."""

import json
import logging
import os
import queue
import secrets
import smtplib
import socket
import threading
import time
import urllib.error
import urllib.request
from email.message import EmailMessage
from typing import Iterable, Optional

logger = logging.getLogger("petty_cash.app")

try:
    from backend import database
except ImportError:
    import database

# ── Serialized Background Email Queue & Worker ──────────────────────────────
# Protects against Gmail SMTP concurrent connection limits (HTTP 421)
# and ensures retry with exponential backoff if temporary delivery fails.

_OUTBOX_WAKEUP = threading.Event()
_WORKER_STARTED = False
_WORKER_LOCK = threading.Lock()


def _process_outbox_batch() -> None:
    """Process due PENDING rows from email_outbox sequentially."""
    marker = database._placeholder()
    now_str = database.now_iso()
    try:
        with database.get_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT id, recipient_email, subject, body, attempts
                FROM email_outbox
                WHERE status = 'PENDING' AND next_retry_at <= {marker}
                ORDER BY created_at ASC
                LIMIT 20
                """,
                (now_str,),
            ).fetchall()
    except Exception:
        return

    for row in rows:
        outbox_id = row["id"]
        recipient = row["recipient_email"]
        subject = row["subject"]
        body = row["body"]
        attempts = int(row["attempts"] or 0) + 1

        resend_api_key = os.getenv("RESEND_API_KEY")
        host = os.getenv("SMTP_HOST")
        port_raw = os.getenv("SMTP_PORT", "587")
        port = int(port_raw) if port_raw and str(port_raw).isdigit() else 587
        username = os.getenv("SMTP_USERNAME")
        password = os.getenv("SMTP_PASSWORD")
        sender = os.getenv("SMTP_SENDER")

        if not resend_api_key and not all((host, username, password, sender)):
            logger.warning(f"Email service configuration incomplete; marking outbox {outbox_id} FAILED")
            with database.get_connection() as conn:
                conn.execute(
                    f"""
                    UPDATE email_outbox
                    SET status='FAILED', attempts={marker}, last_error={marker}, updated_at={marker}
                    WHERE id={marker}
                    """,
                    (attempts, "Email service configuration incomplete", database.now_iso(), outbox_id),
                )
                conn.commit()
            continue

        try:
            send_email(
                recipient=recipient,
                subject=subject,
                body=body,
                host=host,
                port=port,
                username=username,
                password=password,
                sender=sender,
            )
            with database.get_connection() as conn:
                conn.execute(
                    f"""
                    UPDATE email_outbox
                    SET status='SENT', attempts={marker}, last_error=NULL, updated_at={marker}
                    WHERE id={marker}
                    """,
                    (attempts, database.now_iso(), outbox_id),
                )
                conn.commit()
            logger.info(f"Dispatched outbox email {outbox_id} '{subject}' to {recipient}")
        except Exception as exc:
            max_retries = 3
            new_status = "FAILED" if attempts >= max_retries else "PENDING"
            from datetime import datetime, timedelta, timezone
            next_retry = (
                datetime.now(timezone.utc) + timedelta(seconds=2 ** attempts)
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
            with database.get_connection() as conn:
                conn.execute(
                    f"""
                    UPDATE email_outbox
                    SET status={marker}, attempts={marker}, last_error={marker},
                        next_retry_at={marker}, updated_at={marker}
                    WHERE id={marker}
                    """,
                    (new_status, attempts, str(exc)[:500], next_retry, database.now_iso(), outbox_id),
                )
                conn.commit()
            logger.warning(f"Outbox email {outbox_id} attempt {attempts}/{max_retries} failed: {exc}")
        time.sleep(0.5)


def _email_worker() -> None:
    """Sequential daemon worker that processes persistent email_outbox entries."""
    logger.info("PettyCash Email Worker thread started.")
    while True:
        try:
            _process_outbox_batch()
        except Exception as exc:
            logger.error(f"Unexpected error in email worker: {exc}", exc_info=True)
        _OUTBOX_WAKEUP.wait(timeout=10.0)
        _OUTBOX_WAKEUP.clear()


def _ensure_worker_started() -> None:
    global _WORKER_STARTED
    if not _WORKER_STARTED:
        with _WORKER_LOCK:
            if not _WORKER_STARTED:
                worker_thread = threading.Thread(target=_email_worker, daemon=True, name="pettycash-email-worker")
                worker_thread.start()
                _WORKER_STARTED = True


def _send_via_resend(recipient: str, subject: str, body: str) -> None:
    """Deliver email via Resend HTTPS API (Port 443) - works on Render Free tier."""
    api_key = os.getenv("RESEND_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("RESEND_API_KEY is not configured.")
    sender = os.getenv("RESEND_FROM") or os.getenv("SMTP_SENDER") or "PettyCash <onboarding@resend.dev>"
    url = "https://api.resend.com/emails"
    payload = json.dumps({
        "from": sender,
        "to": [recipient],
        "subject": subject,
        "text": body,
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "PettyCash-Pro/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status not in (200, 201):
                raise RuntimeError(f"Resend API error status {resp.status}")
            logger.info(f"Dispatched email '{subject}' to {recipient} via Resend HTTPS API")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Resend delivery failed: {err_body}") from exc
    except Exception as exc:
        raise RuntimeError(f"Resend HTTPS request failed: {exc}") from exc


def _send_email_with_retry(recipient_email: str, subject: str, body: str, max_retries: int = 3) -> bool:
    resend_api_key = os.getenv("RESEND_API_KEY")
    host = os.getenv("SMTP_HOST")
    port_raw = os.getenv("SMTP_PORT", "587")
    port = int(port_raw) if port_raw and str(port_raw).isdigit() else 587
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")
    sender = os.getenv("SMTP_SENDER")

    if not resend_api_key and not all((host, username, password, sender)):
        logger.warning(f"Email service configuration incomplete; skipping dispatch to {recipient_email}")
        return False

    for attempt in range(1, max_retries + 1):
        try:
            send_email(
                recipient=recipient_email,
                subject=subject,
                body=body,
                host=host,
                port=port,
                username=username,
                password=password,
                sender=sender,
            )
            logger.info(f"Successfully dispatched email '{subject}' to {recipient_email} (attempt {attempt})")
            return True
        except Exception as exc:
            logger.warning(f"Email delivery attempt {attempt}/{max_retries} failed for {recipient_email}: {exc}")
            if attempt < max_retries:
                time.sleep(2 ** attempt)
            else:
                logger.error(f"Exhausted all {max_retries} retries sending email to {recipient_email}: {exc}", exc_info=True)
    return False


def enqueue_email(recipient_email: str, subject: str, body: str) -> None:
    """Persist an email in email_outbox and wake the background delivery worker."""
    if not recipient_email or not recipient_email.strip():
        return
    outbox_id = f"outbox-{secrets.token_urlsafe(14)}"
    now_str = database.now_iso()
    marker = database._placeholder()
    try:
        with database.get_connection() as conn:
            conn.execute(
                f"""
                INSERT INTO email_outbox
                    (id, recipient_email, subject, body, status, attempts,
                     next_retry_at, created_at, updated_at)
                VALUES ({marker}, {marker}, {marker}, {marker}, 'PENDING', 0,
                        {marker}, {marker}, {marker})
                """,
                (outbox_id, recipient_email.strip(), subject, body, now_str, now_str, now_str),
            )
            conn.commit()
    except Exception as exc:
        logger.warning(f"Failed to persist email to outbox: {exc}")
    _ensure_worker_started()
    _OUTBOX_WAKEUP.set()


def send_test_email(recipient_email: str, recipient_name: str = "User") -> None:
    """Synchronously send a test email to verify credentials and delivery routing."""
    resend_api_key = os.getenv("RESEND_API_KEY")
    host = os.getenv("SMTP_HOST")
    port_raw = os.getenv("SMTP_PORT", "587")
    port = int(port_raw) if port_raw and str(port_raw).isdigit() else 587
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")
    sender = os.getenv("SMTP_SENDER")

    if not resend_api_key and not all((host, username, password, sender)):
        raise RuntimeError(
            "Email service configuration is incomplete. "
            "Set RESEND_API_KEY (recommended for Render HTTPS delivery) or configure SMTP_HOST, SMTP_PORT, SMTP_USERNAME, and SMTP_PASSWORD."
        )

    channel_name = "Resend HTTPS API (Port 443)" if resend_api_key else f"SMTP ({host}:{port})"
    app_url = os.getenv("APP_BASE_URL", "https://pettycash.ajassociate.online").rstrip("/")
    subject = "PettyCash Pro - Notification Delivery Test"
    body = (
        f"Hello {recipient_name},\n\n"
        f"This is a confirmation test email from PettyCash Pro.\n"
        f"Your transactional email notification channel is actively connected and functioning properly via {channel_name}.\n\n"
        f"System URL: {app_url}\n\n"
        f"---\nPettyCash Notification System"
    )
    send_email(
        recipient=recipient_email,
        subject=subject,
        body=body,
        host=host,
        port=port,
        username=username,
        password=password,
        sender=sender,
    )


def ensure_preferences(user_id: str) -> None:
    marker = database._placeholder()
    with database.get_connection() as connection:
        connection.execute(
            f"""
            INSERT INTO notification_preferences
                (user_id, in_app_enabled, email_enabled, updated_at)
            VALUES ({marker}, {marker}, {marker}, {marker})
            ON CONFLICT (user_id) DO NOTHING
            """,
            (user_id, 1, 1, database.now_iso()),
        )
        connection.commit()


def create_notification(
    user_id: str,
    event_type: str,
    title: str,
    message: str,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
) -> dict:
    """Create in-app notification and reliably enqueue email delivery if enabled."""
    ensure_preferences(user_id)
    notification_id = secrets.token_urlsafe(18)
    marker = database._placeholder()

    recipient_email = None
    recipient_name = "User"
    email_enabled = True

    with database.get_connection() as connection:
        connection.execute(
            f"""
            INSERT INTO notifications
                (id, user_id, event_type, title, message, entity_type, entity_id, created_at)
            VALUES ({marker}, {marker}, {marker}, {marker}, {marker}, {marker}, {marker}, {marker})
            """,
            (
                notification_id,
                user_id,
                event_type,
                title,
                message,
                entity_type,
                entity_id,
                database.now_iso(),
            ),
        )
        user_row = connection.execute(
            f"""
            SELECT u.email, u.username, np.email_enabled
            FROM users u
            LEFT JOIN notification_preferences np ON np.user_id = u.id
            WHERE u.id = {marker}
            """,
            (user_id,),
        ).fetchone()
        if user_row:
            recipient_email = user_row["email"]
            recipient_name = user_row["username"] or "User"
            if user_row["email_enabled"] is not None:
                email_enabled = bool(user_row["email_enabled"])
        connection.commit()

    # Deliver via background queue if email is configured and enabled by user
    if not os.getenv("PYTEST_CURRENT_TEST") and not os.getenv("TESTING"):
        if recipient_email and email_enabled:
            app_url = os.getenv("APP_BASE_URL", "https://pettycash.ajassociate.online").rstrip("/")
            body = (
                f"Hello {recipient_name},\n\n"
                f"{message}\n\n"
                f"Log in to PettyCash Pro to view and take action: {app_url}\n\n"
                f"---\nPettyCash Notification System"
            )
            enqueue_email(recipient_email, f"PettyCash: {title}", body)
        elif not email_enabled:
            logger.info(f"Notification email skipped for user {user_id}: email_enabled is 0 in preferences")

    return {"id": notification_id, "user_id": user_id, "event_type": event_type}


def list_notifications(
    user_id: str,
    unread_only: bool = False,
    limit: Optional[int] = None,
    offset: int = 0,
) -> list[dict]:
    marker = database._placeholder()
    clause = "AND read_at IS NULL" if unread_only else ""
    pagination_clause = ""
    params = [user_id]
    if limit is not None and limit > 0:
        pagination_clause = f"LIMIT {marker} OFFSET {marker}"
        params.extend([limit, max(0, offset)])
    with database.get_connection() as connection:
        rows = connection.execute(
            f"""
            SELECT id, event_type, title, message, entity_type, entity_id, read_at, created_at
            FROM notifications
            WHERE user_id={marker} {clause}
            ORDER BY created_at DESC
            {pagination_clause}
            """,
            tuple(params),
        ).fetchall()
    return [dict(row) for row in rows]


def mark_notification_read(user_id: str, notification_id: str) -> bool:
    marker = database._placeholder()
    with database.get_connection() as connection:
        cursor = connection.execute(
            f"""
            UPDATE notifications SET read_at={marker}
            WHERE id={marker} AND user_id={marker} AND read_at IS NULL
            """,
            (database.now_iso(), notification_id, user_id),
        )
        connection.commit()
        return cursor.rowcount == 1


def mark_notification_unread(user_id: str, notification_id: str) -> bool:
    marker = database._placeholder()
    with database.get_connection() as connection:
        cursor = connection.execute(
            f"""
            UPDATE notifications SET read_at=NULL
            WHERE id={marker} AND user_id={marker} AND read_at IS NOT NULL
            """,
            (notification_id, user_id),
        )
        connection.commit()
        return cursor.rowcount == 1


def mark_all_notifications_read(user_id: str) -> int:
    marker = database._placeholder()
    with database.get_connection() as connection:
        cursor = connection.execute(
            f"""
            UPDATE notifications SET read_at={marker}
            WHERE user_id={marker} AND read_at IS NULL
            """,
            (database.now_iso(), user_id),
        )
        connection.commit()
        return cursor.rowcount


def get_preferences(user_id: str) -> dict:
    ensure_preferences(user_id)
    marker = database._placeholder()
    with database.get_connection() as connection:
        row = connection.execute(
            f"""
            SELECT user_id, in_app_enabled, email_enabled, updated_at
            FROM notification_preferences WHERE user_id={marker}
            """,
            (user_id,),
        ).fetchone()
    return dict(row)


def update_preferences(user_id: str, in_app_enabled: bool, email_enabled: bool) -> dict:
    ensure_preferences(user_id)
    marker = database._placeholder()
    with database.get_connection() as connection:
        connection.execute(
            f"""
            UPDATE notification_preferences
            SET in_app_enabled={marker}, email_enabled={marker}, updated_at={marker}
            WHERE user_id={marker}
            """,
            (int(in_app_enabled), int(email_enabled), database.now_iso(), user_id),
        )
        connection.commit()
    return get_preferences(user_id)


def send_email(
    recipient: str,
    subject: str,
    body: str,
    host: Optional[str] = None,
    port: Optional[int] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    sender: Optional[str] = None,
) -> None:
    # 1. Primary priority: If RESEND_API_KEY is provided, deliver over HTTPS port 443
    # (Bypasses Render Free tier outbound SMTP port blocks completely)
    if os.getenv("RESEND_API_KEY"):
        _send_via_resend(recipient, subject, body)
        return

    # 2. SMTP Delivery
    host = host or os.getenv("SMTP_HOST")
    port = port or int(os.getenv("SMTP_PORT", "587"))
    username = username or os.getenv("SMTP_USERNAME")
    password = password or os.getenv("SMTP_PASSWORD")
    sender = sender or os.getenv("SMTP_SENDER")

    if not all((host, username, password, sender)):
        raise RuntimeError(
            "Email service is not configured. "
            "Please configure RESEND_API_KEY (recommended for Render HTTPS delivery) "
            "or set SMTP_HOST, SMTP_PORT, SMTP_USERNAME, and SMTP_PASSWORD."
        )

    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)

    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=20) as smtp:
                smtp.login(username, password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=20) as smtp:
                smtp.starttls()
                smtp.login(username, password)
                smtp.send_message(message)
    except OSError as exc:
        if getattr(exc, "errno", None) == 101 or "unreachable" in str(exc).lower():
            raise RuntimeError(
                "Outbound SMTP is unreachable ([Errno 101] Network is unreachable). "
                "Cloud platforms like Render Free tier block outbound SMTP ports (25, 465, 587). "
                "To resolve on Render Free tier, set 'RESEND_API_KEY' in Render Environment Variables to send via HTTPS (Port 443), "
                "or upgrade your Render service to a paid plan."
            ) from exc
        raise
