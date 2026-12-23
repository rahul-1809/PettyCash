"""Private supporting-file storage and access control."""

import base64
import hashlib
import hmac
import logging
import os
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger("petty_cash.app")

try:
    from backend import database
    from backend.audit_service import record_audit_event
    from backend.notification_service import create_notification
except ImportError:
    import database
    from audit_service import record_audit_event
    from notification_service import create_notification


MAX_FILE_BYTES = int(os.getenv("UPLOAD_MAX_BYTES", str(10 * 1024 * 1024)))
ALLOWED_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
SAFE_FILENAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]*$")


def storage_root() -> Path:
    root = Path(os.environ.get(
        "SUPPORTING_FILES_DIR",
        Path(database.DB_PATH).parent / "private_supporting_files",
    ))
    root.mkdir(parents=True, exist_ok=True)
    return root


def _r2_config() -> dict:
    return {
        "endpoint_url": os.getenv("R2_ENDPOINT_URL", "").strip(),
        "bucket_name": os.getenv("R2_BUCKET_NAME", "").strip(),
        "access_key_id": os.getenv("R2_ACCESS_KEY_ID", "").strip(),
        "secret_access_key": os.getenv("R2_SECRET_ACCESS_KEY", "").strip(),
    }


def _r2_enabled() -> bool:
    cfg = _r2_config()
    return all(cfg.values())


def _get_signing_secret() -> bytes:
    raw = (
        os.getenv("APP_SIGNING_SECRET")
        or os.getenv("DATABASE_URL")
        or database.DB_PATH
        or "pettycash-local-dev-secret"
    )
    return hashlib.sha256(f"pettycash-file-sig:{raw}".encode("utf-8")).digest()


def create_signed_file_params(file_id: str, ttl_seconds: int = 30 * 24 * 3600) -> str:
    """Create URL query params (exp & sig) for authenticated report hyperlinks."""
    exp = int(time.time()) + ttl_seconds
    payload = f"{file_id}:{exp}".encode("utf-8")
    sig = hmac.new(_get_signing_secret(), payload, hashlib.sha256).hexdigest()
    return f"exp={exp}&sig={sig}"


def verify_signed_file_params(
    file_id: str,
    exp: Optional[int],
    sig: Optional[str],
) -> bool:
    """Verify an HMAC-signed file download token and its expiry."""
    if not exp or not sig:
        return False
    try:
        exp_int = int(exp)
    except (TypeError, ValueError):
        return False
    if int(time.time()) > exp_int:
        return False
    payload = f"{file_id}:{exp_int}".encode("utf-8")
    expected = hmac.new(_get_signing_secret(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, str(sig))


def _get_r2_client():
    import boto3
    from botocore.config import Config

    cfg = _r2_config()
    return boto3.client(
        "s3",
        endpoint_url=cfg["endpoint_url"],
        aws_access_key_id=cfg["access_key_id"],
        aws_secret_access_key=cfg["secret_access_key"],
        region_name="auto",
        config=Config(signature_version="s3v4"),
    )


def read_supporting_bytes(
    storage_key: str,
    file_id: Optional[str] = None,
    inline_b64: Optional[str] = None,
) -> Optional[bytes]:
    """Read supporting file bytes from local disk cache, Cloudflare R2, or DB fallback."""
    path = storage_root() / storage_key
    if path.is_file():
        return path.read_bytes()

    file_bytes: Optional[bytes] = None
    if _r2_enabled():
        try:
            client = _get_r2_client()
            resp = client.get_object(Bucket=_r2_config()["bucket_name"], Key=storage_key)
            file_bytes = resp["Body"].read()
        except Exception as exc:
            logger.warning(f"R2 fetch failed for key '{storage_key}': {exc}")

    if not file_bytes and inline_b64:
        try:
            file_bytes = base64.b64decode(inline_b64)
        except Exception:
            file_bytes = None

    if not file_bytes and file_id:
        marker = database._placeholder()
        with database.get_connection() as conn:
            f_row = conn.execute(
                f"SELECT file_data FROM supporting_files WHERE id={marker}",
                (file_id,),
            ).fetchone()
            if f_row and f_row.get("file_data"):
                try:
                    file_bytes = base64.b64decode(f_row["file_data"])
                except Exception:
                    file_bytes = None

    if file_bytes:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(file_bytes)
    return file_bytes


def _validate_file(filename: str, content_type: str, content: bytes) -> str:
    name = Path(filename or "").name
    suffix = Path(name).suffix.lower()
    if not name or name != filename or ".." in name or not SAFE_FILENAME.fullmatch(name):
        raise ValueError("Filename is unsafe.")
    if suffix not in ALLOWED_TYPES:
        raise ValueError("Only PDF, PNG, and JPEG files are accepted.")
    if len(content) == 0:
        raise ValueError("Supporting file cannot be empty.")
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("Supporting file exceeds the 10 MB limit.")
    expected_type = ALLOWED_TYPES[suffix]
    if content_type and content_type.lower() != expected_type:
        raise ValueError("File content type does not match its extension.")
    signatures = {
        "application/pdf": content.startswith(b"%PDF-"),
        "image/png": content.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": content.startswith(b"\xff\xd8\xff"),
    }
    if not signatures[expected_type]:
        raise ValueError("File content could not be verified.")
    return name


def upload_supporting_file(
    request_id: str,
    uploader_id: str,
    filename: str,
    content_type: str,
    content: bytes,
    allow_any_requester: bool = False,
) -> dict:
    original_filename = _validate_file(filename, content_type, content)
    marker = database._placeholder()
    file_id = secrets.token_urlsafe(18)
    ext = Path(original_filename).suffix.lower()
    use_r2 = _r2_enabled()
    if use_r2:
        now_utc = datetime.now(timezone.utc)
        storage_key = f"receipts/{now_utc:%Y}/{now_utc:%m}/{request_id}/{file_id}{ext}"
    else:
        storage_key = f"{file_id}{ext}"
    checksum = hashlib.sha256(content).hexdigest()
    path = storage_root() / storage_key

    with database.get_connection() as connection:
        request = connection.execute(
            f"""
            SELECT id, requester_id, status
            FROM petty_cash_requests WHERE id={marker}
            """,
            (request_id,),
        ).fetchone()
        if not request:
            raise LookupError("Request not found.")
        if not allow_any_requester and request["requester_id"] != uploader_id:
            raise PermissionError("Only the requester can upload supporting files.")
        if request["status"] not in {"APPROVED", "SUPPORTING_UPLOADED", "POSTED"}:
            raise ValueError("Supporting files can only be uploaded after approval or posting.")
        timestamp = database.now_iso()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

        if use_r2:
            r2_client = _get_r2_client()
            r2_client.put_object(
                Bucket=_r2_config()["bucket_name"],
                Key=storage_key,
                Body=content,
                ContentType=ALLOWED_TYPES[ext],
            )
            b64_content = None
        else:
            b64_content = base64.b64encode(content).decode("ascii")
        try:
            connection.execute(
                f"""
                INSERT INTO supporting_files
                    (id, request_id, storage_key, original_filename, content_type,
                     size_bytes, checksum_sha256, uploaded_by, created_at, file_data)
                VALUES ({marker}, {marker}, {marker}, {marker}, {marker},
                        {marker}, {marker}, {marker}, {marker}, {marker})
                """,
                (
                    file_id,
                    request_id,
                    storage_key,
                    original_filename,
                    ALLOWED_TYPES[Path(original_filename).suffix.lower()],
                    len(content),
                    checksum,
                    uploader_id,
                    timestamp,
                    b64_content,
                ),
            )
            if request["status"] == "APPROVED":
                connection.execute(
                    f"""
                    UPDATE petty_cash_requests
                    SET status='SUPPORTING_UPLOADED', updated_at={marker}
                    WHERE id={marker}
                    """,
                    (timestamp, request_id),
                )
                connection.execute(
                    f"""
                    INSERT INTO request_status_history
                        (id, request_id, from_status, to_status, changed_by, reason, created_at)
                    VALUES ({marker}, {marker}, 'APPROVED', 'SUPPORTING_UPLOADED',
                            {marker}, NULL, {marker})
                    """,
                    (secrets.token_urlsafe(18), request_id, uploader_id, timestamp),
                )
            connection.execute(
                f"""
                INSERT INTO audit_events
                    (id, actor_user_id, action, entity_type, entity_id,
                     before_json, after_json, correlation_id, created_at)
                VALUES ({marker}, {marker}, 'SUPPORTING_FILE_UPLOADED',
                        'petty_cash_request', {marker}, {marker}, {marker}, {marker}, {marker})
                """,
                (
                    secrets.token_urlsafe(18),
                    uploader_id,
                    request_id,
                    None,
                    '{"filename": "' + original_filename.replace('"', "") + '"}',
                    file_id,
                    timestamp,
                ),
            )
            connection.commit()
        except Exception:
            path.unlink(missing_ok=True)
            if use_r2:
                try:
                    _get_r2_client().delete_object(
                        Bucket=_r2_config()["bucket_name"],
                        Key=storage_key,
                    )
                except Exception:
                    pass
            raise

    try:
        try:
            from backend.report_service import invalidate_report_cache
        except ImportError:
            from report_service import invalidate_report_cache
        invalidate_report_cache()
    except Exception:
        pass

    try:
        with database.get_connection() as conn:
            req_info = conn.execute(
                f"SELECT amount, purpose, assigned_finance_id FROM petty_cash_requests WHERE id={database._placeholder()}",
                (request_id,),
            ).fetchone()
            emp = conn.execute(
                f"SELECT username FROM users WHERE id={database._placeholder()}",
                (uploader_id,),
            ).fetchone()
        emp_name = emp["username"] if emp else "User"
        amt_str = f"₹{req_info['amount']}" if req_info else ""
        purpose_str = req_info["purpose"] if req_info else "Petty cash request"
        fin_id = req_info["assigned_finance_id"] if req_info else None
        if fin_id and fin_id != uploader_id:
            create_notification(
                fin_id,
                "VOUCHER_UPLOADED",
                f"Voucher uploaded by {emp_name}",
                f"Supporting voucher '{original_filename}' was attached by {emp_name} for {amt_str} ({purpose_str}).",
                "petty_cash_request",
                request_id,
            )
    except Exception:
        pass

    return {
        "id": file_id,
        "request_id": request_id,
        "original_filename": original_filename,
        "content_type": ALLOWED_TYPES[Path(original_filename).suffix.lower()],
        "size_bytes": len(content),
        "checksum_sha256": checksum,
    }


def list_supporting_files(request_id: str) -> list[dict]:
    marker = database._placeholder()
    with database.get_connection() as connection:
        rows = connection.execute(
            f"""
            SELECT id, request_id, original_filename, content_type, size_bytes,
                   checksum_sha256, uploaded_by, created_at
            FROM supporting_files WHERE request_id={marker}
            ORDER BY created_at ASC
            """,
            (request_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_supporting_file(
    file_id: str,
    requester_id: Optional[str] = None,
    role: Optional[str] = None,
    signed_valid: bool = False,
) -> tuple[dict, Path]:
    marker = database._placeholder()
    with database.get_connection() as connection:
        row = connection.execute(
            f"""
            SELECT f.*, r.requester_id, r.status AS request_status
            FROM supporting_files f
            JOIN petty_cash_requests r ON r.id=f.request_id
            WHERE f.id={marker}
            """,
            (file_id,),
        ).fetchone()
    if not row:
        raise LookupError("Supporting file not found.")
    row = dict(row)

    # Access control:
    # 1. Valid HMAC-signed report hyperlink (for Excel exports).
    # 2. Privileged roles (Admin, Director, Finance) can access any file.
    # 3. Requester can access their own file.
    # 4. Authenticated Managers can access files for approved/posted requests.
    if not signed_valid:
        if not requester_id:
            raise PermissionError("Authentication is required to access supporting files.")

        is_privileged = role in ("Admin", "Director", "Finance")
        is_owner = (row["requester_id"] == requester_id)
        is_manager_approved = (
            role == "Manager"
            and row["request_status"] in ("POSTED", "APPROVED", "SUPPORTING_UPLOADED")
        )

        if not is_privileged and not is_owner and not is_manager_approved:
            raise PermissionError("You cannot access this supporting file.")

    path = storage_root() / row["storage_key"]
    if not path.is_file():
        file_bytes = read_supporting_bytes(
            storage_key=row["storage_key"],
            file_id=file_id,
            inline_b64=row.get("file_data"),
        )
        if not file_bytes:
            raise FileNotFoundError("Supporting file is unavailable.")
    record_audit_event(
        actor_user_id=requester_id,
        action="SUPPORTING_FILE_DOWNLOADED",
        entity_type="supporting_file",
        entity_id=file_id,
        after={
            "filename": row["original_filename"],
            "request_id": row["request_id"],
            "source": "REPORT_SIGNED_LINK" if signed_valid and not requester_id else "DIRECT_DOWNLOAD",
        },
        correlation_id=file_id,
    )
    return dict(row), path
