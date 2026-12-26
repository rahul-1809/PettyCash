import os
import re
import base64
import secrets
import threading
from decimal import Decimal
from typing import List, Dict, Any, Optional

try:
    from pathlib import Path
    from dotenv import load_dotenv
    _env_path = Path(__file__).resolve().parent.parent / ".env"
    load_dotenv(dotenv_path=_env_path, override=False)
except ImportError:
    pass

from fastapi import Depends, FastAPI, UploadFile, File, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator

try:
    from backend import database
    from backend.excel_service import (
        parse_petty_cash_file, recalculate_summary, generate_styled_excel,
        generate_drilldown_excel, generate_session_zip_bundle,
    )
    from backend.database import (
        init_db, list_sessions, create_session, get_session, update_session,
        rename_session, delete_session, list_project_categories,
        add_project_category, add_project_categories,
    )
    from backend.auth_service import (
        authenticate_user,
        change_password,
        create_onboarding_token,
        create_session as create_auth_session,
        get_authenticated_user,
        revoke_session,
        set_password_with_token,
    )
    from backend.notification_service import (
        get_preferences,
        list_notifications,
        mark_notification_read,
        mark_notification_unread,
        mark_all_notifications_read,
        update_preferences,
        send_email,
        send_test_email,
        enqueue_email,
    )
    from backend.user_service import (
        create_assignment,
        create_bootstrap_admin,
        create_finance_assignment,
        deactivate_user,
        delete_finance_assignment,
        delete_user,
        list_assignments,
        list_finance_assignments,
        list_users,
        provision_user,
        reactivate_user,
        review_assignment,
    )
    from backend.request_service import (
        create_draft,
        get_request,
        list_requests,
        manager_decision,
        submit_request,
        update_draft,
    )
    from backend.posting_service import create_finance_direct_expense, post_request, return_for_correction
    from backend.supporting_service import (
        get_supporting_file,
        list_supporting_files,
        upload_supporting_file,
        verify_signed_file_params,
    )
    from backend.receipt_service import create_company_receipt, list_company_receipts
    from backend.domain_repository import (
        create_cash_account,
        create_master_record,
        list_cash_accounts,
        list_master_records,
        set_master_record_active,
        delete_master_record,
    )
    from backend.audit_service import list_audit_events, get_audit_event, record_audit_event
    from backend.financial_control_service import (
        create_financial_period,
        close_financial_period,
        reopen_financial_period,
        list_financial_periods,
        reverse_posted_request,
        reverse_company_receipt,
        create_balance_adjustment,
        list_adjustments,
        validate_date_not_in_closed_period,
    )
    from backend.legacy_ledger_service import (
        import_session_to_legacy,
        create_legacy_session,
        list_legacy_sessions,
        get_legacy_session,
        update_legacy_session,
        delete_legacy_session,
    )
    from backend.report_service import (
        get_monthly_report_data,
        generate_monthly_excel,
        generate_monthly_zip_bundle,
        generate_legacy_12col_excel,
        update_report_entry,
        delete_report_entry,
        sync_session_to_reports,
    )
    from backend.credit_card_service import (
        list_credit_cards,
        create_credit_card,
        delete_credit_card,
        get_credit_card_workspace,
        update_credit_card_settings,
        create_credit_card_entry,
        update_credit_card_entry,
        delete_credit_card_entry,
        import_credit_card_excel,
    )
    from backend.vendor_bills_service import (
        list_vendor_bills,
        create_vendor_bill,
        update_vendor_bill,
        delete_vendor_bill,
        generate_vendor_bills_excel,
        generate_vendor_bills_zip_bundle,
    )
    from backend.observability import (
        CorrelationIdMiddleware,
        RateLimitMiddleware,
        setup_observability,
        global_error_tracker,
        global_metrics_collector,
        get_correlation_id,
    )
    from backend.operations_service import (
        get_liveness,
        get_readiness,
        get_business_metrics,
        create_database_backup,
        list_backups,
        get_backup_file,
        verify_database_backup,
        restore_database_backup,
        execute_deployment_rollback,
        evaluate_alert_rules,
        simulate_alert_scenario,
        acknowledge_alert,
        start_weekly_backup_scheduler,
    )
except ImportError:
    import database
    from excel_service import (
        parse_petty_cash_file, recalculate_summary, generate_styled_excel,
        generate_drilldown_excel, generate_session_zip_bundle,
    )
    from database import (
        init_db, list_sessions, create_session, get_session, update_session,
        rename_session, delete_session, list_project_categories,
        add_project_category, add_project_categories,
    )
    from auth_service import (
        authenticate_user,
        change_password,
        create_session as create_auth_session,
        get_authenticated_user,
        revoke_session,
        set_password_with_token,
    )
    from notification_service import (
        get_preferences,
        list_notifications,
        mark_notification_read,
        mark_notification_unread,
        mark_all_notifications_read,
        update_preferences,
        send_email,
        send_test_email,
        enqueue_email,
    )
    from user_service import (
        create_assignment,
        create_bootstrap_admin,
        create_finance_assignment,
        deactivate_user,
        delete_finance_assignment,
        delete_user,
        list_assignments,
        list_finance_assignments,
        list_users,
        provision_user,
        reactivate_user,
        review_assignment,
    )
    from request_service import (
        create_draft,
        get_request,
        list_requests,
        manager_decision,
        submit_request,
        update_draft,
    )
    from posting_service import create_finance_direct_expense, post_request, return_for_correction
    from supporting_service import (
        get_supporting_file,
        list_supporting_files,
        upload_supporting_file,
        verify_signed_file_params,
    )
    from receipt_service import create_company_receipt, list_company_receipts
    from domain_repository import (
        create_cash_account,
        create_master_record,
        list_cash_accounts,
        list_master_records,
        set_master_record_active,
        delete_master_record,
    )
    from audit_service import list_audit_events, get_audit_event, record_audit_event
    from financial_control_service import (
        create_financial_period,
        close_financial_period,
        reopen_financial_period,
        list_financial_periods,
        reverse_posted_request,
        reverse_company_receipt,
        create_balance_adjustment,
        list_adjustments,
        validate_date_not_in_closed_period,
    )
    from legacy_ledger_service import (
        import_session_to_legacy,
        create_legacy_session,
        list_legacy_sessions,
        get_legacy_session,
        update_legacy_session,
        delete_legacy_session,
    )
    from report_service import (
        get_monthly_report_data,
        generate_monthly_excel,
        generate_monthly_zip_bundle,
        generate_legacy_12col_excel,
        update_report_entry,
        delete_report_entry,
        sync_session_to_reports,
    )
    from credit_card_service import (
        list_credit_cards,
        create_credit_card,
        delete_credit_card,
        get_credit_card_workspace,
        update_credit_card_settings,
        create_credit_card_entry,
        update_credit_card_entry,
        delete_credit_card_entry,
        import_credit_card_excel,
    )
    from vendor_bills_service import (
        list_vendor_bills,
        create_vendor_bill,
        update_vendor_bill,
        delete_vendor_bill,
        generate_vendor_bills_excel,
        generate_vendor_bills_zip_bundle,
    )
    from observability import (
        CorrelationIdMiddleware,
        RateLimitMiddleware,
        setup_observability,
        global_error_tracker,
        global_metrics_collector,
        get_correlation_id,
    )
    from operations_service import (
        get_liveness,
        get_readiness,
        get_business_metrics,
        create_database_backup,
        list_backups,
        get_backup_file,
        verify_database_backup,
        restore_database_backup,
        execute_deployment_rollback,
        evaluate_alert_rules,
        simulate_alert_scenario,
        acknowledge_alert,
        start_weekly_backup_scheduler,
    )

OPENAPI_TAGS = [
    {
        "name": "Health Probes",
        "description": "Liveness and readiness probes for orchestrators and infrastructure health checks.",
    },
    {
        "name": "Operations & Observability",
        "description": "Operational management, metrics aggregation, error tracking, database backups, and alerting.",
    },
    {
        "name": "Authentication",
        "description": "Bootstrap administrative user, login, session token authentication, and password updates.",
    },
    {
        "name": "Users & Assignments",
        "description": "User provisioning, role assignment, and manager-to-employee review hierarchy.",
    },
    {
        "name": "Notification Preferences",
        "description": "In-app and email alert preferences per user.",
    },
    {
        "name": "Projects, Ledgers & Categories",
        "description": "Master financial catalog: projects, ledger heads, and expenditure categories.",
    },
    {
        "name": "Cash Balance & Accounts",
        "description": "Petty cash vault balance and reserve threshold management.",
    },
    {
        "name": "Company Receipts",
        "description": "Direct entry of company cash infusions and top-ups.",
    },
    {
        "name": "Requests & Approvals",
        "description": "Petty cash disbursement requests, submissions, and manager approvals.",
    },
    {
        "name": "Supporting Files",
        "description": "Receipts and vouchers storage, validation, and retrieval.",
    },
    {
        "name": "Posting & Accounting",
        "description": "Finance posting to official ledger and return-for-correction flows.",
    },
    {
        "name": "Financial Controls & Periods",
        "description": "Accounting period closure, adjustments, and audited two-way reversals.",
    },
    {
        "name": "Audit Events",
        "description": "Append-only, immutable audit trail for governance and compliance.",
    },
    {
        "name": "Reports & Exports",
        "description": "12-column standardized monthly reports, Excel workbooks, and ZIP evidence bundles.",
    },
    {
        "name": "Legacy Ledger",
        "description": "Isolated compatibility workspace for importing legacy sheets.",
    },
    {
        "name": "Spreadsheet Sessions",
        "description": "Direct spreadsheet upload, interactive session recalculation, and legacy exports.",
    },
]

_is_prod = os.getenv("APP_ENV", "").lower() == "production"

app = FastAPI(
    title="Petty Cash Management API",
    version="1.0.0",
    description="Enterprise-grade Petty Cash Management System API with strict financial controls, automated workflows, and production observability.",
    openapi_tags=OPENAPI_TAGS,
    docs_url=None if _is_prod else "/docs",
    redoc_url=None if _is_prod else "/redoc",
    openapi_url=None if _is_prod else "/openapi.json",
)

# Initialize structured logging
setup_observability(os.getenv("LOG_LEVEL", "INFO"))

# Initialize SQLite DB on startup
init_db()

if _is_prod or os.getenv("ENABLE_BACKUP_SCHEDULER") == "1":
    start_weekly_backup_scheduler()

# Correlation ID, request tracing, and rate limiting middleware
app.add_middleware(CorrelationIdMiddleware)
app.add_middleware(RateLimitMiddleware)

# Enable CORS for local development and deployment (F-08: strict origins in production)
_raw_origins = os.getenv(
    "ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:8000,http://localhost:5173"
)
_parsed_origins = [orig.strip() for orig in _raw_origins.split(",") if orig.strip()]
if _is_prod:
    _parsed_origins = [
        o for o in _parsed_origins
        if o != "*" and "localhost" not in o and "127.0.0.1" not in o
    ]
    if not _parsed_origins:
        _parsed_origins = ["https://pettycash.rgroup.site"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_parsed_origins or ["https://pettycash.rgroup.site"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Correlation-ID"],
)

DEFAULT_EXCEL_FILENAME = "RTEAM -Petty Cash Sheet -  01.10.2026-06.11.2026.xlsx"
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_EXCEL_PATH = os.path.join(BASE_DIR, DEFAULT_EXCEL_FILENAME)
auth_scheme = HTTPBearer(auto_error=False)


# ─── Pydantic Models ────────────────────────────────────────────────────────

class TransactionItem(BaseModel):
    id: Optional[str] = None
    date: Optional[str] = ""
    month: Optional[str] = ""
    ledger: Optional[str] = ""
    memo: Optional[str] = ""
    receipt: Optional[float] = 0.0
    payment: Optional[float] = 0.0
    balance: Optional[float] = 0.0
    approved: Optional[str] = ""
    approved_by: Optional[str] = ""
    requested_by: Optional[str] = ""
    card: Optional[str] = ""
    card_id: Optional[str] = ""
    category: Optional[str] = ""
    project: Optional[str] = ""
    status: Optional[str] = "NA"
    supportings: List[dict] = Field(default_factory=list)
    notes: Optional[str] = ""
    synced_to_reports: Optional[bool] = False


class RecalculateRequest(BaseModel):
    opening_balance: float
    start_date: str
    end_date: str
    transactions: List[TransactionItem]


class SaveSessionRequest(BaseModel):
    name: Optional[str] = None          # If provided at create time
    opening_balance: float
    start_date: str
    end_date: str
    transactions: List[TransactionItem]
    source_excel_base64: Optional[str] = None
    source_excel_filename: Optional[str] = None


class RenameSessionRequest(BaseModel):
    name: str


class DrilldownExportRequest(BaseModel):
    project: str
    type: str  # 'receipt' | 'payment'
    transactions: List[TransactionItem]


class CreditCardCreateRequest(BaseModel):
    name: str


class CreditCardSettingsRequest(BaseModel):
    opening_balance: float = 0.0
    start_date: str = ""
    end_date: str = ""


class CreditCardEntryRequest(BaseModel):
    card_id: Optional[str] = None
    card: Optional[str] = ""
    date: str
    ledger: str = "Credit Card"
    memo: str = ""
    receipt: float = 0.0
    payment: float = 0.0
    approved_by: str = ""
    requested_by: str = ""
    category: str = ""
    project: str = ""
    notes: str = ""
    attachment: Optional[Dict[str, Any]] = None


class BootstrapAdminRequest(BaseModel):
    username: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class SetPasswordRequest(BaseModel):
    token: str
    password: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class ProvisionUserRequest(BaseModel):
    username: str
    email: str
    role: str


class AssignmentRequest(BaseModel):
    manager_id: str
    employee_id: str


class FinanceAssignmentRequest(BaseModel):
    finance_user_id: str
    manager_id: str


class AssignmentReviewRequest(BaseModel):
    decision: str
    reason: Optional[str] = None


class NotificationPreferencesRequest(BaseModel):
    in_app_enabled: bool
    email_enabled: bool


class PettyCashRequestCreate(BaseModel):
    project_id: str
    ledger_id: str
    category: str
    request_date: str
    amount: Decimal = Field(..., gt=0, lt=100_000_000)
    purpose: str = Field(..., min_length=1, max_length=500)
    notes: Optional[str] = Field(None, max_length=2000)
    approving_manager_id: Optional[str] = None

    @field_validator("amount", mode="after")
    @classmethod
    def check_amount_precision(cls, v: Decimal) -> Decimal:
        if round(v, 2) != v:
            raise ValueError("Amount cannot have more than 2 decimal places.")
        return v


class FinanceDirectExpenseRequest(BaseModel):
    project_id: str
    ledger_id: str
    category: str
    effective_date: str
    amount: Decimal = Field(..., gt=0, lt=100_000_000)
    purpose: str = Field(..., min_length=1, max_length=500)
    notes: Optional[str] = Field(None, max_length=2000)
    cash_account_id: Optional[str] = "system-main-cash"
    approved_by: Optional[str] = None
    requested_by: Optional[str] = None

    @field_validator("amount", mode="after")
    @classmethod
    def check_amount_precision(cls, v: Decimal) -> Decimal:
        if round(v, 2) != v:
            raise ValueError("Amount cannot have more than 2 decimal places.")
        return v


class PettyCashRequestUpdate(BaseModel):
    project_id: Optional[str] = None
    ledger_id: Optional[str] = None
    category: Optional[str] = None
    request_date: Optional[str] = None
    amount: Optional[Decimal] = Field(None, gt=0, lt=100_000_000)
    purpose: Optional[str] = Field(None, min_length=1, max_length=500)
    notes: Optional[str] = Field(None, max_length=2000)
    approving_manager_id: Optional[str] = None

    @field_validator("amount", mode="after")
    @classmethod
    def check_amount_precision(cls, v: Optional[Decimal]) -> Optional[Decimal]:
        if v is not None and round(v, 2) != v:
            raise ValueError("Amount cannot have more than 2 decimal places.")
        return v


class RequestDecision(BaseModel):
    reason: Optional[str] = Field(None, max_length=1000)


class PostingRequest(BaseModel):
    effective_date: str


class MasterDataRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)


class MasterDataStatusRequest(BaseModel):
    is_active: bool


class CashAccountRequest(BaseModel):
    opening_balance: Decimal = Field(..., gt=-100_000_000, lt=100_000_000)

    @field_validator("opening_balance", mode="after")
    @classmethod
    def check_precision(cls, v: Decimal) -> Decimal:
        if round(v, 2) != v:
            raise ValueError("Amount cannot have more than 2 decimal places.")
        return v


class CompanyReceiptRequest(BaseModel):
    amount: Decimal = Field(..., gt=0, lt=100_000_000)
    receipt_date: Optional[str] = None
    date: Optional[str] = None
    description: str = Field(..., min_length=1, max_length=500)
    ledger_id: Optional[str] = None
    category: Optional[str] = None
    project_id: Optional[str] = None
    idempotency_key: Optional[str] = None
    approved_by: Optional[str] = None
    requested_by: Optional[str] = None

    @field_validator("amount", mode="after")
    @classmethod
    def check_amount_precision(cls, v: Decimal) -> Decimal:
        if round(v, 2) != v:
            raise ValueError("Amount cannot have more than 2 decimal places.")
        return v


class FinancialPeriodCreate(BaseModel):
    period_start: str
    period_end: str


class ReversalRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=1000)
    effective_date: Optional[str] = None


class BalanceAdjustmentRequest(BaseModel):
    amount: Decimal = Field(..., gt=0, lt=100_000_000)
    effective_date: str
    reason: str = Field(..., min_length=1, max_length=1000)
    direction: str = "INFLOW"
    cash_account_id: Optional[str] = "system-main-cash"

    @field_validator("amount", mode="after")
    @classmethod
    def check_amount_precision(cls, v: Decimal) -> Decimal:
        if round(v, 2) != v:
            raise ValueError("Amount cannot have more than 2 decimal places.")
        return v


class LegacySessionUpdateRequest(BaseModel):
    transactions: list
    opening_balance: Optional[float] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    name: Optional[str] = None


class BackupVerifyRequest(BaseModel):
    backup_id: str = Field(..., description="Backup filename or relative path to verify")


class BackupRestoreRequest(BaseModel):
    backup_id: str = Field(..., description="Backup filename or relative path to restore from")
    target_db_path: Optional[str] = Field(None, description="Optional target database path")


class DeploymentRollbackRequest(BaseModel):
    target_version: str = Field(..., description="Target release version to roll back to")
    backup_id: Optional[str] = Field(None, description="Optional specific backup ID to restore")


class AlertTestRequest(BaseModel):
    scenario: str = Field(
        ...,
        description="Scenario to simulate: queue_backlog, failed_postings, auth_failures, backup_failures",
    )


class AlertAcknowledgeRequest(BaseModel):
    rule_id: str = Field(..., description="Alert rule identifier to acknowledge")


from fastapi.openapi.utils import get_openapi


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title="Petty Cash Management API",
        version="1.0.0",
        description="Enterprise-grade Petty Cash Management System API with strict financial controls, automated workflows, and production observability.",
        routes=app.routes,
        tags=OPENAPI_TAGS,
    )
    schema["components"] = schema.get("components", {})
    schema["components"]["securitySchemes"] = {
        "BearerAuth": {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "Token",
            "description": "Session Bearer token obtained from `/api/auth/login`.",
        }
    }
    app.openapi_schema = schema
    return app.openapi_schema


app.openapi = custom_openapi


def current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(auth_scheme),
) -> dict:
    raw_token = None
    if credentials:
        raw_token = credentials.credentials
    elif request.cookies.get("pettycash_auth_token"):
        raw_token = request.cookies.get("pettycash_auth_token")
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    user = get_authenticated_user(raw_token)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired session.")
    return {**user, "_token": raw_token}


def optional_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(auth_scheme),
) -> Optional[dict]:
    raw_token = None
    if credentials:
        raw_token = credentials.credentials
    elif request.cookies.get("pettycash_auth_token"):
        raw_token = request.cookies.get("pettycash_auth_token")
    if not raw_token:
        return None
    user = get_authenticated_user(raw_token)
    if not user:
        return None
    return {**user, "_token": raw_token}


def require_roles(*roles: str):
    normalized_roles = {"Director" if r == "Admin" else r for r in roles}

    def dependency(user: dict = Depends(current_user)) -> dict:
        user_role = "Director" if user["role"] == "Admin" else user["role"]
        if user_role not in normalized_roles:
            record_audit_event(
                actor_user_id=user["id"],
                action="AUTH_ACCESS_DENIED",
                entity_type="rbac",
                after={"required_roles": sorted(normalized_roles), "user_role": user["role"]},
            )
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions.")
        return user

    return dependency


# ─── Authentication, Users, Assignments, Notifications ─────────────────────

@app.get("/api/auth/bootstrap-status", tags=["Authentication"], summary="Check if initial Director bootstrap is required")
def check_bootstrap_status():
    marker = database._placeholder()
    with database.get_connection() as connection:
        admin_row = connection.execute(
            """
            SELECT u.id FROM users u
            JOIN roles r ON r.id=u.role_id
            WHERE r.name IN ('Director', 'Admin') AND u.is_active=1
            """
        ).fetchone()
    return {"admin_exists": bool(admin_row)}


@app.post("/api/auth/bootstrap", tags=["Authentication"], summary="Create bootstrap administrator")
def bootstrap_admin(req: BootstrapAdminRequest):
    try:
        return create_bootstrap_admin(req.username, req.email, req.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/auth/login", tags=["Authentication"], summary="User login")
def login(req: LoginRequest, response: Response):
    user = authenticate_user(req.email, req.password)
    if not user:
        record_audit_event(
            actor_user_id=None,
            action="AUTH_LOGIN_FAILED",
            entity_type="auth",
            after={"email": req.email},
        )
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = create_auth_session(user["id"])
    user.pop("is_active", None)
    response.set_cookie(
        key="pettycash_auth_token",
        value=token,
        httponly=True,
        secure=_is_prod,
        samesite="lax",
        max_age=30 * 24 * 3600,
        path="/",
    )
    return {"access_token": token, "token_type": "bearer", "user": user}


@app.post("/api/auth/set-password", tags=["Authentication"], summary="Set user password")
def set_password(req: SetPasswordRequest):
    try:
        return set_password_with_token(req.token, req.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/auth/change-password", tags=["Authentication"], summary="Change password for authenticated user")
def api_change_password(req: ChangePasswordRequest, user: dict = Depends(current_user)):
    try:
        return change_password(user["id"], req.current_password, req.new_password, user.get("_token"))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/auth/logout", tags=["Authentication"], summary="User logout")
def logout(response: Response, user: dict = Depends(current_user)):
    revoke_session(user["_token"])
    response.delete_cookie(key="pettycash_auth_token", path="/")
    return {"logged_out": True}


@app.get("/api/auth/me", tags=["Authentication"], summary="Get authenticated profile")
def auth_me(user: dict = Depends(current_user)):
    user.pop("_token", None)
    return user


@app.post("/api/users", tags=["Users & Assignments"], summary="Provision new user (Director)")
def create_user(
    req: ProvisionUserRequest,
    admin: dict = Depends(require_roles("Director")),
):
    try:
        smtp_values = {
            "host": os.getenv("SMTP_HOST", ""),
            "port": int(os.getenv("SMTP_PORT", "587")),
            "username": os.getenv("SMTP_USERNAME", ""),
            "password": os.getenv("SMTP_PASSWORD", ""),
            "sender": os.getenv("SMTP_SENDER", ""),
        }
        smtp_configured = bool(os.getenv("RESEND_API_KEY")) or all(
            (
                smtp_values["host"],
                smtp_values["username"],
                smtp_values["password"],
                smtp_values["sender"],
            )
        )
        if os.getenv("APP_ENV", "development") == "production" and not smtp_configured:
            raise HTTPException(status_code=503, detail="Email service (RESEND_API_KEY or SMTP) is required to provision users in production.")

        user, onboarding_token = provision_user(
            req.username, req.email, req.role, admin["id"]
        )
        if smtp_configured:
            app_url = os.getenv("APP_BASE_URL", "https://pettycash.ajassociate.online").rstrip("/")
            onboarding_body = (
                f"Hello {user['username']},\n\n"
                f"Your PettyCash account has been created.\n\n"
                f"One-Time Setup Token: {onboarding_token}\n\n"
                f"To set your password and access the system:\n"
                f"1. Open {app_url}\n"
                f"2. Switch to the 'Invite / Set Password' tab\n"
                f"3. Paste your setup token and choose your password\n\n"
                f"---\nPettyCash Management"
            )
            enqueue_email(user["email"], "PettyCash account setup", onboarding_body)

        # Always return onboarding_token so Admin can view/share it directly
        return {**user, "onboarding_token": onboarding_token}
    except HTTPException:
        raise
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/users", tags=["Users & Assignments"], summary="List users (Director & Finance)")
def get_users(
    include_inactive: bool = True,
    limit: Optional[int] = None,
    offset: int = 0,
    _: dict = Depends(require_roles("Director", "Finance")),
):
    return list_users(include_inactive=include_inactive, limit=limit, offset=offset)


@app.post("/api/users/{user_id}/token", tags=["Users & Assignments"], summary="Generate setup token for user (Director)")
def generate_user_token_endpoint(user_id: str, admin: dict = Depends(require_roles("Director"))):
    try:
        token = create_onboarding_token(user_id)
        return {"user_id": user_id, "onboarding_token": token}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to generate token: {exc}") from exc


@app.post("/api/users/{user_id}/deactivate", tags=["Users & Assignments"], summary="Deactivate user (Director)")
def deactivate_user_endpoint(user_id: str, admin: dict = Depends(require_roles("Director"))):
    try:
        return deactivate_user(user_id, admin["id"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.error(f"Failed to deactivate user: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to deactivate user.") from exc


@app.post("/api/users/{user_id}/reactivate", tags=["Users & Assignments"], summary="Reactivate user (Director)")
def reactivate_user_endpoint(user_id: str, admin: dict = Depends(require_roles("Director"))):
    try:
        return reactivate_user(user_id, admin["id"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.error(f"Failed to reactivate user: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to reactivate user.") from exc


@app.delete("/api/users/{user_id}", tags=["Users & Assignments"], summary="Delete or deactivate user (Director)")
def delete_user_endpoint(user_id: str, admin: dict = Depends(require_roles("Director"))):
    try:
        return delete_user(user_id, admin["id"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to delete user: {exc}") from exc


@app.post("/api/assignments", tags=["Users & Assignments"], summary="Create manager-employee assignment (Finance)")
def assign_employee(
    req: AssignmentRequest,
    finance: dict = Depends(require_roles("Finance")),
):
    try:
        return create_assignment(req.manager_id, req.employee_id, finance["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Assignment could not be created.") from exc


@app.get("/api/assignments", tags=["Users & Assignments"], summary="List manager assignments")
def get_assignments(user: dict = Depends(current_user)):
    return list_assignments(user["id"], user["role"])


@app.post("/api/finance-assignments", tags=["Users & Assignments"], summary="Assign Finance user to Manager (Finance)")
def api_create_finance_assignment(
    req: FinanceAssignmentRequest,
    finance: dict = Depends(require_roles("Finance")),
):
    try:
        return create_finance_assignment(req.finance_user_id, req.manager_id, finance["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/finance-assignments", tags=["Users & Assignments"], summary="List Finance-Manager assignments")
def api_list_finance_assignments(user: dict = Depends(require_roles("Finance", "Manager", "Director"))):
    return list_finance_assignments(user["id"], user["role"])


@app.delete("/api/finance-assignments/{assignment_id}", tags=["Users & Assignments"], summary="Remove Finance-Manager assignment (Finance)")
def api_delete_finance_assignment(
    assignment_id: str,
    finance: dict = Depends(require_roles("Finance")),
):
    try:
        return delete_finance_assignment(assignment_id, finance["id"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/assignments/{assignment_id}/review", tags=["Users & Assignments"], summary="Review manager assignment (Manager)")
def review_employee_assignment(
    assignment_id: str,
    req: AssignmentReviewRequest,
    manager: dict = Depends(require_roles("Manager")),
):
    try:
        return review_assignment(assignment_id, manager["id"], req.decision, req.reason)
    except (ValueError, LookupError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/notifications", tags=["Notification Preferences"], summary="List user notifications")
def get_notifications(
    unread_only: bool = False,
    limit: Optional[int] = None,
    offset: int = 0,
    user: dict = Depends(current_user),
):
    return list_notifications(user["id"], unread_only, limit=limit, offset=offset)


@app.post("/api/notifications/{notification_id}/read", tags=["Notification Preferences"], summary="Mark notification as read")
def read_notification(notification_id: str, user: dict = Depends(current_user)):
    if not mark_notification_read(user["id"], notification_id):
        raise HTTPException(status_code=404, detail="Notification not found or already read.")
    return {"read": True}


@app.post("/api/notifications/{notification_id}/unread", tags=["Notification Preferences"], summary="Mark notification as unread")
def unread_notification(notification_id: str, user: dict = Depends(current_user)):
    if not mark_notification_unread(user["id"], notification_id):
        raise HTTPException(status_code=404, detail="Notification not found or already unread.")
    return {"read": False}


@app.post("/api/notifications/mark-all-read", tags=["Notification Preferences"], summary="Mark all notifications as read")
def mark_all_read(user: dict = Depends(current_user)):
    count = mark_all_notifications_read(user["id"])
    return {"marked_read": count}


@app.get("/api/notification-preferences")
def get_notification_preferences(user: dict = Depends(current_user)):
    return get_preferences(user["id"])


@app.put("/api/notification-preferences", tags=["Notification Preferences"], summary="Update notification preferences")
def put_notification_preferences(
    req: NotificationPreferencesRequest,
    user: dict = Depends(current_user),
):
    return update_preferences(user["id"], req.in_app_enabled, req.email_enabled)


@app.post("/api/notifications/test-email", tags=["Notification Preferences"], summary="Send a test notification email")
def post_test_email(user: dict = Depends(current_user)):
    try:
        send_test_email(user["email"], user.get("username", "User"))
        return {"success": True, "recipient": user["email"]}
    except Exception as exc:
        logger.error("Failed to send test email: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to send notification email. Please verify SMTP configuration.") from exc


# ─── Admin Master Data and Cash Accounts ─────────────────────────────────────

def _master_data_route(table: str):
    def list_records(_: dict = Depends(current_user)):
        return list_master_records(table)

    return list_records


@app.get("/api/projects", tags=["Projects, Ledgers & Categories"], summary="List projects")
def get_projects(user: dict = Depends(current_user)):
    return list_master_records("projects")


@app.post("/api/projects", tags=["Projects, Ledgers & Categories"], summary="Create project (Finance)")
def add_project(req: MasterDataRequest, admin: dict = Depends(require_roles("Finance"))):
    if not req.name.strip():
        raise HTTPException(status_code=400, detail="Project name cannot be empty.")
    try:
        return create_master_record("projects", req.name, actor_id=admin["id"])
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Project could not be created.") from exc


@app.patch("/api/projects/{project_id}", tags=["Projects, Ledgers & Categories"], summary="Update project status (Finance)")
def set_project_status(
    project_id: str,
    req: MasterDataStatusRequest,
    admin: dict = Depends(require_roles("Finance")),
):
    if not set_master_record_active("projects", project_id, req.is_active, actor_id=admin["id"]):
        raise HTTPException(status_code=404, detail="Project not found.")
    return {"id": project_id, "is_active": req.is_active}


@app.delete("/api/projects/{project_id}", tags=["Projects, Ledgers & Categories"], summary="Delete project (Finance)")
def api_delete_project(
    project_id: str,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        return delete_master_record("projects", project_id, actor_id=admin["id"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/ledgers", tags=["Projects, Ledgers & Categories"], summary="List ledgers")
def get_ledgers(_: dict = Depends(current_user)):
    return list_master_records("ledgers")


@app.post("/api/ledgers", tags=["Projects, Ledgers & Categories"], summary="Create ledger (Finance)")
def add_ledger(req: MasterDataRequest, admin: dict = Depends(require_roles("Finance"))):
    if not req.name.strip():
        raise HTTPException(status_code=400, detail="Ledger name cannot be empty.")
    try:
        return create_master_record("ledgers", req.name, actor_id=admin["id"])
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Ledger could not be created.") from exc


@app.patch("/api/ledgers/{ledger_id}", tags=["Projects, Ledgers & Categories"], summary="Update ledger status (Finance)")
def set_ledger_status(
    ledger_id: str,
    req: MasterDataStatusRequest,
    admin: dict = Depends(require_roles("Finance")),
):
    if not set_master_record_active("ledgers", ledger_id, req.is_active, actor_id=admin["id"]):
        raise HTTPException(status_code=404, detail="Ledger not found.")
    return {"id": ledger_id, "is_active": req.is_active}


@app.delete("/api/ledgers/{ledger_id}", tags=["Projects, Ledgers & Categories"], summary="Delete ledger (Finance)")
def api_delete_ledger(
    ledger_id: str,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        return delete_master_record("ledgers", ledger_id, actor_id=admin["id"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/categories", tags=["Projects, Ledgers & Categories"], summary="List categories")
def get_categories(_: dict = Depends(current_user)):
    return list_master_records("categories")


@app.post("/api/categories", tags=["Projects, Ledgers & Categories"], summary="Create category (Finance)")
def add_category(req: MasterDataRequest, admin: dict = Depends(require_roles("Finance"))):
    if not req.name.strip():
        raise HTTPException(status_code=400, detail="Category name cannot be empty.")
    try:
        return create_master_record("categories", req.name, actor_id=admin["id"])
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Category could not be created.") from exc


@app.patch("/api/categories/{category_id}", tags=["Projects, Ledgers & Categories"], summary="Update category status (Finance)")
def set_category_status(
    category_id: str,
    req: MasterDataStatusRequest,
    admin: dict = Depends(require_roles("Finance")),
):
    if not set_master_record_active("categories", category_id, req.is_active, actor_id=admin["id"]):
        raise HTTPException(status_code=404, detail="Category not found.")
    return {"id": category_id, "is_active": req.is_active}


@app.get("/api/cash-balance", tags=["Cash Balance & Accounts"], summary="Get petty cash balance")
def get_cash_balance(_: dict = Depends(current_user)):
    accounts = list_cash_accounts()
    account = next((item for item in accounts if item["id"] == "system-main-cash"), None)
    if not account:
        raise HTTPException(status_code=500, detail="Main petty cash balance is not configured.")
    return account


@app.put("/api/cash-balance", tags=["Cash Balance & Accounts"], summary="Update petty cash balance (Finance)")
def configure_cash_balance(
    req: CashAccountRequest,
    admin: dict = Depends(require_roles("Finance")),
):
    marker = database._placeholder()
    try:
        with database.get_connection() as connection:
            timestamp = database.now_iso()
            # Check if ledger activity or adjustments already exist (F-04)
            ledger_count = connection.execute("SELECT COUNT(*) AS c FROM ledger_entries").fetchone()["c"]
            adj_count = connection.execute("SELECT COUNT(*) AS c FROM ledger_adjustments").fetchone()["c"]
            has_activity = (ledger_count > 0 or adj_count > 0)

            cur_bal_row = connection.execute(
                f"SELECT current_balance, version FROM cash_account_balances WHERE cash_account_id='system-main-cash'"
            ).fetchone()
            cur_bal = Decimal(str(cur_bal_row["current_balance"])) if cur_bal_row else Decimal("0.00")
            target_bal = Decimal(str(req.opening_balance))

            if has_activity:
                # If transaction activity already exists, mutating balance must create an audit-reconciling ledger adjustment
                diff = target_bal - cur_bal
                if diff != 0:
                    today = timestamp[:10]
                    validate_date_not_in_closed_period(connection, today)
                    direction = "INFLOW" if diff > 0 else "OUTFLOW"
                    adj_amount = abs(diff)
                    adj_id = secrets.token_urlsafe(18)
                    connection.execute(
                        f"""
                        INSERT INTO ledger_adjustments
                            (id, cash_account_id, adjustment_type, direction,
                             amount, effective_date, reason, created_by, created_at)
                        VALUES ({marker}, 'system-main-cash', 'ADJUSTMENT', {marker},
                                {marker}, {marker}, {marker}, {marker}, {marker})
                        """,
                        (adj_id, direction, str(adj_amount), today, f"Admin balance calibration to {target_bal}", admin["id"], timestamp),
                    )
                    connection.execute(
                        f"""
                        UPDATE cash_account_balances
                        SET current_balance={marker}, version=version+1, updated_at={marker}
                        WHERE cash_account_id='system-main-cash'
                        """,
                        (str(target_bal), timestamp),
                    )
                    record_audit_event(
                        connection=connection,
                        actor_user_id=admin["id"],
                        action="CASH_BALANCE_RECONCILED",
                        entity_type="cash_account",
                        entity_id="system-main-cash",
                        before={"current_balance": str(cur_bal)},
                        after={"current_balance": str(target_bal), "adjustment_id": adj_id, "diff": str(diff)},
                    )
                else:
                    connection.execute(
                        f"UPDATE cash_accounts SET opening_balance={marker}, updated_at={marker} WHERE id='system-main-cash'",
                        (str(req.opening_balance), timestamp),
                    )
            else:
                # Fresh vault initialization
                connection.execute(
                    f"""
                    UPDATE cash_accounts
                    SET opening_balance={marker}, updated_at={marker}
                    WHERE id='system-main-cash'
                    """,
                    (str(req.opening_balance), timestamp),
                )
                connection.execute(
                    f"""
                    UPDATE cash_account_balances
                    SET current_balance={marker}, version=version+1, updated_at={marker}
                    WHERE cash_account_id='system-main-cash'
                    """,
                    (str(req.opening_balance), timestamp),
                )
                record_audit_event(
                    connection=connection,
                    actor_user_id=admin["id"],
                    action="CASH_BALANCE_INITIALIZED",
                    entity_type="cash_account",
                    entity_id="system-main-cash",
                    after={"opening_balance": str(req.opening_balance)},
                )
            connection.commit()
        try:
            from backend.domain_repository import invalidate_domain_cache
            from backend.report_service import invalidate_report_cache
        except ImportError:
            from domain_repository import invalidate_domain_cache
            from report_service import invalidate_report_cache
        invalidate_domain_cache()
        invalidate_report_cache()
        return get_cash_balance()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/company-receipts", tags=["Company Receipts"], summary="Create company receipt (Finance)")
def create_cash_receipt(
    req: CompanyReceiptRequest,
    request: Request,
    admin: dict = Depends(require_roles("Finance")),
):
    target_date = req.receipt_date or req.date
    if not target_date:
        raise HTTPException(status_code=400, detail="Receipt date is required.")
    client_key = req.idempotency_key or request.headers.get("Idempotency-Key")
    try:
        return create_company_receipt(
            admin_id=admin["id"],
            amount=req.amount,
            receipt_date=target_date,
            description=req.description,
            ledger_id=req.ledger_id,
            category=req.category,
            project_id=req.project_id,
            client_idempotency_key=client_key,
            approved_by=req.approved_by,
            requested_by=req.requested_by,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/company-receipts", tags=["Company Receipts"], summary="List company receipts (Finance)")
def get_cash_receipts(
    limit: Optional[int] = None,
    offset: int = 0,
    admin: dict = Depends(require_roles("Finance")),
):
    return list_company_receipts(admin["id"], limit=limit, offset=offset)


# ─── Petty Cash Request Lifecycle ───────────────────────────────────────────

@app.post("/api/requests", tags=["Requests & Approvals"], summary="Create petty cash request draft (Employee & Manager)")
def create_petty_cash_request(
    req: PettyCashRequestCreate,
    user: dict = Depends(require_roles("Employee", "Manager")),
):
    try:
        return create_draft(
            user["id"],
            req.project_id,
            req.ledger_id,
            req.category,
            req.request_date,
            req.amount,
            req.purpose,
            req.notes,
            req.approving_manager_id,
            requester_role=user["role"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/requests", tags=["Requests & Approvals"], summary="List petty cash requests")
def get_petty_cash_requests(
    limit: Optional[int] = None,
    offset: int = 0,
    user: dict = Depends(current_user),
):
    return list_requests(user["id"], user["role"], limit=limit, offset=offset)


@app.get("/api/requests/{request_id}", tags=["Requests & Approvals"], summary="Get petty cash request details")
def get_petty_cash_request(request_id: str, user: dict = Depends(current_user)):
    try:
        request_data = get_request(request_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if user["role"] == "Employee" and request_data["requester_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="You cannot access this request.")
    if user["role"] == "Manager" and request_data["approving_manager_id"] != user["id"] and request_data["requester_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="You cannot access this request.")
    return request_data


@app.post("/api/requests/{request_id}/supporting-files", tags=["Supporting Files"], summary="Upload supporting receipt file (Employee, Manager, Finance)")
async def upload_request_supporting_file(
    request_id: str,
    file: UploadFile = File(...),
    user: dict = Depends(require_roles("Employee", "Manager", "Finance")),
):
    try:
        content = await file.read()
        return upload_supporting_file(
            request_id,
            user["id"],
            file.filename or "",
            file.content_type or "",
            content,
            allow_any_requester=(user.get("role") == "Finance"),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/requests/{request_id}/supporting-files", tags=["Supporting Files"], summary="List supporting files for request")
def get_request_supporting_files(
    request_id: str,
    user: dict = Depends(current_user),
):
    try:
        request_data = get_request(request_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if user["role"] not in ("Director", "Admin", "Finance") and request_data["requester_id"] != user["id"] and request_data["approving_manager_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="You cannot access these supporting files.")
    return list_supporting_files(request_id)


@app.post("/api/requests/{request_id}/submit-for-posting", tags=["Requests & Approvals"], summary="Submit approved request with vouchers for admin posting (Employee)")
def api_submit_for_posting(
    request_id: str,
    employee: dict = Depends(require_roles("Employee")),
):
    marker = database._placeholder()
    with database.get_connection() as connection:
        req_row = connection.execute(
            f"SELECT * FROM petty_cash_requests WHERE id={marker}",
            (request_id,),
        ).fetchone()
        if not req_row:
            raise HTTPException(status_code=404, detail="Request not found.")
        if req_row["requester_id"] != employee["id"]:
            raise HTTPException(status_code=403, detail="Only the requester can submit this request for posting.")
        if req_row["status"] not in {"APPROVED", "SUPPORTING_UPLOADED"}:
            raise HTTPException(status_code=400, detail="Only approved requests can be submitted for posting.")
        files_row = connection.execute(
            f"SELECT COUNT(*) FROM supporting_files WHERE request_id={marker}",
            (request_id,),
        ).fetchone()
        files = (
            files_row["count"] if isinstance(files_row, dict) and "count" in files_row
            else (next(iter(files_row.values())) if isinstance(files_row, dict) else (files_row[0] if files_row else 0))
        )
        if files == 0:
            raise HTTPException(status_code=400, detail="Please upload at least one supporting receipt/voucher before submitting for posting.")

        timestamp = database.now_iso()
        connection.execute(
            f"UPDATE petty_cash_requests SET status='SUPPORTING_UPLOADED', updated_at={marker} WHERE id={marker}",
            (timestamp, request_id),
        )
        record_audit_event(
            connection=connection,
            actor_user_id=employee["id"],
            action="PETTY_CASH_REQUEST_SUBMITTED_FOR_POSTING",
            entity_type="petty_cash_request",
            entity_id=request_id,
            after={"status": "SUPPORTING_UPLOADED"},
        )
        connection.commit()

    amt_str = f"₹{Decimal(str(req_row['amount'])).quantize(Decimal('0.01'))}"
    purpose_str = req_row["purpose"] or "Petty cash expense"
    fin_id = req_row["assigned_finance_id"] if "assigned_finance_id" in req_row.keys() else None
    if fin_id:
        create_notification(
            fin_id,
            "REQUEST_READY_FOR_POSTING",
            f"Voucher submitted by {employee['username']}",
            f"Request for {amt_str} ({purpose_str}) by {employee['username']} has vouchers attached and is ready for posting.",
            "petty_cash_request",
            request_id,
        )
    return get_request(request_id)


@app.get("/api/supporting-files/{file_id}", tags=["Supporting Files"], summary="Download supporting receipt file")
@app.get("/api/supporting-files/{file_id}/download", tags=["Supporting Files"], summary="Download supporting receipt file")
def download_supporting_file(
    file_id: str,
    exp: Optional[int] = None,
    sig: Optional[str] = None,
    user: Optional[dict] = Depends(optional_current_user),
):
    signed_valid = verify_signed_file_params(file_id, exp, sig)
    if not signed_valid and not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    user_id = user["id"] if user else None
    role = user["role"] if user else None
    try:
        metadata, path = get_supporting_file(file_id, user_id, role, signed_valid=signed_valid)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=410, detail=str(exc)) from exc
    return FileResponse(
        path,
        media_type=metadata["content_type"],
        filename=metadata["original_filename"],
        content_disposition_type="inline",
    )


@app.post("/api/requests/{request_id}/post", tags=["Posting & Accounting"], summary="Post approved request to ledger (Finance)")
def post_petty_cash_request(
    request_id: str,
    req: PostingRequest,
    finance: dict = Depends(require_roles("Finance")),
):
    try:
        return post_request(request_id, finance["id"], req.effective_date)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/finance/direct-expense", tags=["Posting & Accounting"], summary="Record and post direct company expense (Finance)")
def api_finance_direct_expense(
    req: FinanceDirectExpenseRequest,
    finance: dict = Depends(require_roles("Finance")),
):
    try:
        return create_finance_direct_expense(
            finance_user_id=finance["id"],
            project_id=req.project_id,
            ledger_id=req.ledger_id,
            category=req.category,
            effective_date=req.effective_date,
            amount=req.amount,
            purpose=req.purpose,
            notes=req.notes,
            cash_account_id=req.cash_account_id or "system-main-cash",
            approved_by=req.approved_by,
            requested_by=req.requested_by,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/requests/{request_id}/return-for-correction", tags=["Posting & Accounting"], summary="Return request for correction (Finance)")
def return_petty_cash_request_for_correction(
    request_id: str,
    req: RequestDecision,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        return return_for_correction(request_id, admin["id"], req.reason or "")
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/requests/{request_id}", tags=["Requests & Approvals"], summary="Update petty cash draft (Employee & Manager)")
def edit_petty_cash_request(
    request_id: str,
    req: PettyCashRequestUpdate,
    employee: dict = Depends(require_roles("Employee", "Manager")),
):
    values = {key: value for key, value in req.model_dump().items() if value is not None}
    try:
        return update_draft(request_id, employee["id"], values)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/requests/{request_id}/submit", tags=["Requests & Approvals"], summary="Submit draft for approval/posting (Employee & Manager)")
def submit_petty_cash_request(
    request_id: str,
    employee: dict = Depends(require_roles("Employee", "Manager")),
):
    try:
        return submit_request(request_id, employee["id"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/requests/{request_id}/approve", tags=["Requests & Approvals"], summary="Approve petty cash request (Manager)")
def approve_petty_cash_request(
    request_id: str,
    manager: dict = Depends(require_roles("Manager")),
):
    try:
        return manager_decision(request_id, manager["id"], "APPROVED", None)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/requests/{request_id}/request-changes", tags=["Requests & Approvals"], summary="Request changes on request (Manager)")
def request_petty_cash_changes(
    request_id: str,
    req: RequestDecision,
    manager: dict = Depends(require_roles("Manager")),
):
    try:
        return manager_decision(request_id, manager["id"], "DRAFT", req.reason)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/requests/{request_id}/reject", tags=["Requests & Approvals"], summary="Reject petty cash request (Manager)")
def reject_petty_cash_request(
    request_id: str,
    req: RequestDecision,
    manager: dict = Depends(require_roles("Manager")),
):
    try:
        return manager_decision(request_id, manager["id"], "REJECTED", req.reason)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ─── Phase 7: Financial Controls, Reversals, Adjustments, Periods & Legacy Ledger ───

@app.get("/api/audit-events", tags=["Audit Events"], summary="List immutable audit trail events (Director)")
def api_list_audit_events(
    action: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    actor_user_id: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    _: dict = Depends(require_roles("Director")),
):
    return list_audit_events(
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        limit=limit,
        offset=offset,
    )


@app.get("/api/audit-events/{event_id}", tags=["Audit Events"], summary="Get single audit event details (Director)")
def api_get_audit_event(
    event_id: str,
    _: dict = Depends(require_roles("Director")),
):
    event = get_audit_event(event_id)
    if not event:
        raise HTTPException(status_code=404, detail="Audit event not found.")
    return event


@app.post("/api/financial-periods", tags=["Financial Controls & Periods"], summary="Create financial period (Finance)")
def api_create_financial_period(
    req: FinancialPeriodCreate,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        return create_financial_period(admin["id"], req.period_start, req.period_end)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/financial-periods", tags=["Financial Controls & Periods"], summary="List financial periods (Finance)")
def api_list_financial_periods(
    limit: Optional[int] = None,
    offset: int = 0,
    _: dict = Depends(require_roles("Finance")),
):
    return list_financial_periods(limit=limit, offset=offset)


@app.post("/api/financial-periods/{period_id}/close", tags=["Financial Controls & Periods"], summary="Close financial period (Finance)")
def api_close_financial_period(
    period_id: str,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        return close_financial_period(period_id, admin["id"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/financial-periods/{period_id}/reopen", tags=["Financial Controls & Periods"], summary="Reopen financial period (Finance)")
def api_reopen_financial_period(
    period_id: str,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        return reopen_financial_period(period_id, admin["id"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/requests/{request_id}/reverse", tags=["Financial Controls & Periods"], summary="Reverse posted request (Finance)")
def api_reverse_petty_cash_request(
    request_id: str,
    req: ReversalRequest,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        return reverse_posted_request(request_id, admin["id"], req.reason, req.effective_date)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/company-receipts/{receipt_id}/reverse", tags=["Financial Controls & Periods"], summary="Reverse company receipt (Finance)")
def api_reverse_company_receipt(
    receipt_id: str,
    req: ReversalRequest,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        return reverse_company_receipt(receipt_id, admin["id"], req.reason, req.effective_date)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/cash-adjustments", tags=["Financial Controls & Periods"], summary="Create manual balance adjustment (Finance)")
def api_create_cash_adjustment(
    req: BalanceAdjustmentRequest,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        return create_balance_adjustment(
            admin_id=admin["id"],
            amount=req.amount,
            effective_date=req.effective_date,
            reason=req.reason,
            direction=req.direction,
            cash_account_id=req.cash_account_id or "system-main-cash",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/cash-adjustments", tags=["Financial Controls & Periods"], summary="List manual balance adjustments (Finance)")
def api_list_cash_adjustments(
    cash_account_id: str = "system-main-cash",
    limit: Optional[int] = None,
    offset: int = 0,
    _: dict = Depends(require_roles("Finance")),
):
    return list_adjustments(cash_account_id=cash_account_id, limit=limit, offset=offset)


@app.post("/api/legacy-ledger/import-session/{session_id}", tags=["Legacy Ledger"], summary="Import session to isolated legacy ledger (Finance)")
def api_import_session_to_legacy(
    session_id: str,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        return import_session_to_legacy(admin["id"], session_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@app.get("/api/legacy-ledger/sessions", tags=["Legacy Ledger"], summary="List legacy ledger sessions (Finance)")
def api_list_legacy_sessions(
    admin: dict = Depends(require_roles("Finance")),
):
    return list_legacy_sessions(admin["id"])


@app.get("/api/legacy-ledger/sessions/{session_id}", tags=["Legacy Ledger"], summary="Get legacy ledger session (Finance)")
def api_get_legacy_session(
    session_id: str,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        return get_legacy_session(session_id, admin["id"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.put("/api/legacy-ledger/sessions/{session_id}", tags=["Legacy Ledger"], summary="Update legacy ledger session (Finance)")
def api_update_legacy_session(
    session_id: str,
    req: LegacySessionUpdateRequest,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        return update_legacy_session(
            session_id=session_id,
            admin_id=admin["id"],
            transactions=req.transactions,
            opening_balance=req.opening_balance,
            start_date=req.start_date,
            end_date=req.end_date,
            name=req.name,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/legacy-ledger/sessions/{session_id}", tags=["Legacy Ledger"], summary="Delete legacy ledger session (Finance)")
def api_delete_legacy_session(
    session_id: str,
    admin: dict = Depends(require_roles("Finance")),
):
    try:
        delete_legacy_session(session_id, admin["id"])
        return {"deleted": True}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ─── Phase 8: Reporting & Standardized 12-Column Exports ──────────────────────

@app.get("/api/reports/monthly", tags=["Reports & Exports"], summary="Get monthly or custom-range report data")
def api_get_monthly_report(
    month: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    user: dict = Depends(require_roles("Director", "Finance", "Manager")),
):
    """Report showing posted totals, daily movement, breakdowns, and unposted requests for a month or custom date/timestamp range."""
    selected_month = month or (None if (start_date or end_date) else datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m"))
    try:
        return get_monthly_report_data(selected_month, start_date=start_date, end_date=end_date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class ReportEntryUpdateRequest(BaseModel):
    effective_date: str
    amount: float
    description: str
    ledger: Optional[str] = None
    category: Optional[str] = None
    project: Optional[str] = None
    notes: Optional[str] = None
    approved_by: Optional[str] = None
    requested_by: Optional[str] = None
    attachment: Optional[Dict[str, Any]] = None
    remove_attachment: Optional[bool] = False


@app.put("/api/reports/entries/{entry_id}", tags=["Reports & Exports"], summary="Edit a posted report entry (Finance)")
def api_update_report_entry(
    entry_id: str,
    req: ReportEntryUpdateRequest,
    finance: dict = Depends(require_roles("Finance")),
):
    """Allow Finance to edit a posted report entry and automatically reconcile vault balance."""
    try:
        return update_report_entry(
            entry_id=entry_id,
            actor_id=finance["id"],
            effective_date=req.effective_date,
            amount=req.amount,
            description=req.description,
            ledger_name=req.ledger,
            category_name=req.category,
            project_name=req.project,
            notes=req.notes,
            approved_by=req.approved_by,
            requested_by=req.requested_by,
            attachment=req.attachment,
            remove_attachment=bool(req.remove_attachment),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/reports/entries/{entry_id}", tags=["Reports & Exports"], summary="Delete a posted report entry (Finance)")
def api_delete_report_entry(
    entry_id: str,
    finance: dict = Depends(require_roles("Finance")),
):
    """Allow Finance to delete a posted report entry and automatically reconcile vault balance."""
    try:
        return delete_report_entry(entry_id=entry_id, actor_id=finance["id"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/reports/monthly/excel", tags=["Reports & Exports"], summary="Export monthly or custom-range report as multi-sheet Excel")
def api_export_monthly_excel(
    request: Request,
    month: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    user: dict = Depends(require_roles("Director", "Finance", "Manager")),
):
    """Export report to an Excel workbook using the standardized 12-column schema."""
    selected_month = month or (None if (start_date or end_date) else datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m"))
    try:
        report_data = get_monthly_report_data(selected_month, start_date=start_date, end_date=end_date)
        base_url = (os.getenv("APP_BASE_URL") or str(request.base_url)).rstrip("/")
        buf = generate_monthly_excel(report_data, web_base_url=base_url)
        slug = report_data.get("period_slug") or report_data["month"].replace("-", "_")
        filename = f"Petty_Cash_Report_{slug}.xlsx"
        record_audit_event(
            actor_user_id=user["id"],
            action="MONTHLY_EXCEL_EXPORTED",
            entity_type="monthly_report",
            entity_id=report_data["month"],
        )
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/reports/monthly/zip", tags=["Reports & Exports"], summary="Export monthly or custom-range report bundle as ZIP (Director, Finance, Manager)")
def api_export_monthly_zip(
    month: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    admin: dict = Depends(require_roles("Director", "Finance", "Manager")),
):
    """Export ZIP package containing 12-column workbook with relative links, offline evidence viewer, and all supporting files."""
    selected_month = month or (None if (start_date or end_date) else datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m"))
    try:
        report_data = get_monthly_report_data(selected_month, start_date=start_date, end_date=end_date)
        zip_buf = generate_monthly_zip_bundle(selected_month, start_date=start_date, end_date=end_date)
        slug = report_data.get("period_slug") or report_data["month"].replace("-", "_")
        filename = f"Petty_Cash_Bundle_{slug}.zip"
        record_audit_event(
            actor_user_id=admin["id"],
            action="MONTHLY_ZIP_BUNDLE_EXPORTED",
            entity_type="monthly_report",
            entity_id=report_data["month"],
        )
        return StreamingResponse(
            zip_buf,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/legacy-ledger/sessions/{session_id}/export", tags=["Legacy Ledger"], summary="Export legacy session as 12-column Excel (Finance)")
def api_export_legacy_session(
    session_id: str,
    admin: dict = Depends(require_roles("Finance")),
):
    """Export an isolated legacy session into the standardized 12-column Excel schema."""
    try:
        session_data = get_legacy_session(session_id, admin["id"])
        buf = generate_legacy_12col_excel(session_data)
        clean_name = re.sub(r"[^A-Za-z0-9_ -]", "_", session_data.get("name", "Legacy_Session")).strip()
        filename = f"{clean_name}_12col.xlsx"
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ─── Health Probes ───────────────────────────────────────────────────────────

@app.get(
    "/health/live",
    tags=["Health Probes"],
    summary="Liveness probe",
    description="Verifies that the API service process is running and responsive.",
)
@app.get(
    "/api/health/live",
    tags=["Health Probes"],
    summary="Liveness probe",
    description="Verifies that the API service process is running and responsive.",
)
def liveness_probe():
    return get_liveness()


@app.get(
    "/health/ready",
    tags=["Health Probes"],
    summary="Readiness probe",
    description="Verifies that database and file storage subsystems are fully operational. Returns 503 if any check fails.",
)
@app.get(
    "/api/health/ready",
    tags=["Health Probes"],
    summary="Readiness probe",
    description="Verifies that database and file storage subsystems are fully operational. Returns 503 if any check fails.",
)
def readiness_probe(response: Response):
    is_ready, details = get_readiness()
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return details


@app.get(
    "/api/health",
    tags=["Health Probes"],
    summary="Legacy health check",
    description="Backward-compatible health check ping.",
)
def health_check():
    return {"status": "ok", "app": "Petty Cash Management API"}


# ─── Operations & Observability ──────────────────────────────────────────────

@app.get(
    "/api/operations/metrics",
    tags=["Operations & Observability"],
    summary="Get API and business metrics (Admin)",
    description="Retrieves API latency/status counts and domain business performance indicators.",
)
def get_metrics(admin: dict = Depends(require_roles("Director"))):
    return {
        "api_metrics": global_metrics_collector.get_api_metrics(),
        "business_metrics": get_business_metrics(),
        "timestamp": database.now_iso(),
    }


@app.get(
    "/api/operations/errors",
    tags=["Operations & Observability"],
    summary="Get recent production errors (Admin)",
    description="Returns recent exceptions captured by the in-memory ring buffer for post-mortem debugging.",
)
def get_recent_errors(limit: int = 50, admin: dict = Depends(require_roles("Director"))):
    errors = global_error_tracker.get_errors(limit=limit)
    return {"count": len(errors), "errors": errors}


@app.post(
    "/api/operations/backups/create",
    tags=["Operations & Observability"],
    summary="Create online database backup (Admin)",
    description="Performs an online, non-blocking ACID database snapshot with SHA256 checksum verification.",
)
def trigger_backup(admin: dict = Depends(require_roles("Director"))):
    try:
        backup = create_database_backup()
        record_audit_event(
            actor_user_id=admin["id"],
            action="DATABASE_BACKUP_CREATED",
            entity_type="backup",
            entity_id=backup["backup_id"],
            after=backup,
        )
        return backup
    except Exception as exc:
        logger.error("Database backup failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Database backup operation failed.") from exc


@app.get(
    "/api/operations/backups",
    tags=["Operations & Observability"],
    summary="List database backups (Admin)",
    description="Lists all database backups with metadata and verification status.",
)
def get_backups(admin: dict = Depends(require_roles("Director"))):
    return list_backups()


@app.get(
    "/api/operations/backups/{backup_id}/download",
    tags=["Operations & Observability"],
    summary="Download database backup (Admin)",
    description="Downloads the verified SQLite database snapshot file directly from persistent storage.",
)
def download_backup_file(backup_id: str, admin: dict = Depends(require_roles("Director"))):
    try:
        metadata, path = get_backup_file(backup_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(
        path,
        media_type="application/x-sqlite3",
        filename=metadata.get("filename") or backup_id,
        content_disposition_type="attachment",
    )


@app.post(
    "/api/operations/backups/verify",
    tags=["Operations & Observability"],
    summary="Verify database backup integrity (Admin)",
    description="Executes PRAGMA integrity check and verifies core tables on the specified backup.",
)
def verify_backup(req: BackupVerifyRequest, admin: dict = Depends(require_roles("Director"))):
    result = verify_database_backup(req.backup_id)
    record_audit_event(
        actor_user_id=admin["id"],
        action="DATABASE_BACKUP_VERIFIED",
        entity_type="backup",
        entity_id=req.backup_id,
        after=result,
    )
    if not result.get("valid"):
        raise HTTPException(status_code=400, detail=result)
    return result


@app.post(
    "/api/operations/backups/restore",
    tags=["Operations & Observability"],
    summary="Restore database from backup (Admin)",
    description="Performs an ACID database restoration from a verified snapshot.",
)
def restore_backup(req: BackupRestoreRequest, admin: dict = Depends(require_roles("Director"))):
    try:
        result = restore_database_backup(req.backup_id, req.target_db_path)
        record_audit_event(
            actor_user_id=admin["id"],
            action="DATABASE_BACKUP_RESTORED",
            entity_type="backup",
            entity_id=req.backup_id,
            after=result,
        )
        return result
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("Database restore failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Database restore operation failed.") from exc


@app.post(
    "/api/operations/rollback",
    tags=["Operations & Observability"],
    summary="Execute deployment rollback (Admin)",
    description="Executes a controlled deployment rollback restoring verified database state and recording release audit event.",
)
def deployment_rollback(req: DeploymentRollbackRequest, admin: dict = Depends(require_roles("Director"))):
    try:
        result = execute_deployment_rollback(req.target_version, req.backup_id)
        record_audit_event(
            actor_user_id=admin["id"],
            action="DEPLOYMENT_ROLLBACK_EXECUTED",
            entity_type="release",
            entity_id=req.target_version,
            after=result,
        )
        return result
    except Exception as exc:
        logger.error("Deployment rollback failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Deployment rollback operation failed.") from exc


@app.get(
    "/api/operations/alerts",
    tags=["Operations & Observability"],
    summary="Evaluate production alert rules (Admin)",
    description="Evaluates alert rules for queue backlog, failed postings, auth failures, balance anomalies, and backup freshness.",
)
def get_alerts(admin: dict = Depends(require_roles("Director"))):
    return evaluate_alert_rules()


@app.post(
    "/api/operations/alerts/test",
    tags=["Operations & Observability"],
    summary="Simulate alert rule for testing (Admin)",
    description="Simulates an alerting condition (queue_backlog, failed_postings, auth_failures, backup_failures) for verification.",
)
def test_alert(req: AlertTestRequest, admin: dict = Depends(require_roles("Director"))):
    try:
        return simulate_alert_scenario(req.scenario)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post(
    "/api/operations/alerts/acknowledge",
    tags=["Operations & Observability"],
    summary="Acknowledge alert rule (Admin)",
    description="Acknowledges a firing alert rule, clearing it and recording an ALERT_ACKNOWLEDGED event in the audit trail.",
)
def acknowledge_alert_endpoint(req: AlertAcknowledgeRequest, admin: dict = Depends(require_roles("Director"))):
    try:
        return acknowledge_alert(req.rule_id, admin["id"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ─── Default Data ────────────────────────────────────────────────────────────

_CACHED_DEFAULT_DATA = None


def check_session_access(session: dict, user: dict) -> None:
    if user.get("role") in ("Finance", "Manager"):
        return
    data = session.get("data") or {}
    owner = data.get("created_by") or session.get("created_by")
    if owner and owner != user.get("id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: You do not have permission to access this spreadsheet session.",
        )


@app.get("/api/default-data", tags=["Spreadsheet Sessions"], summary="Load default spreadsheet data")
def get_default_data(user: dict = Depends(require_roles("Finance", "Manager"))):
    global _CACHED_DEFAULT_DATA
    if _CACHED_DEFAULT_DATA is not None:
        return _CACHED_DEFAULT_DATA
    if not os.path.exists(DEFAULT_EXCEL_PATH):
        raise HTTPException(status_code=404, detail="Default Excel file not found.")
    try:
        data = parse_petty_cash_file(DEFAULT_EXCEL_PATH)
        _CACHED_DEFAULT_DATA = data
        return data
    except Exception as e:
        logger.error("Failed to parse default file: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to parse default spreadsheet template.")


# ─── Upload ───────────────────────────────────────────────────────────────────

@app.post("/api/upload", tags=["Spreadsheet Sessions"], summary="Upload Excel spreadsheet")
async def upload_excel(
    file: UploadFile = File(...),
    user: dict = Depends(require_roles("Finance")),
):
    if not file.filename.endswith((".xlsx", ".xls", ".xlsm")):
        raise HTTPException(status_code=400, detail="Only Excel files (.xlsx, .xls) are supported.")
    try:
        content = await file.read()
        data = parse_petty_cash_file(content)
        # Attach original filename to data so frontend can use it as default session name
        data["filename"] = file.filename
        data["source_excel_base64"] = base64.b64encode(content).decode("ascii")
        data["source_excel_filename"] = file.filename
        return data
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error("Failed to process uploaded file: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to process uploaded Excel file.")


# ─── Recalculate ─────────────────────────────────────────────────────────────

@app.post("/api/recalculate", tags=["Spreadsheet Sessions"], summary="Recalculate summary metrics")
def recalculate(
    req: RecalculateRequest,
    user: dict = Depends(require_roles("Finance")),
):
    try:
        tx_dicts = [tx.model_dump() for tx in req.transactions]
        summary_result = recalculate_summary(
            opening_balance=req.opening_balance,
            start_date=req.start_date,
            end_date=req.end_date,
            transactions=tx_dicts
        )
        return summary_result
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error("Recalculation error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Spreadsheet recalculation error.")


# ─── Session CRUD ─────────────────────────────────────────────────────────────

@app.get("/api/sessions", tags=["Spreadsheet Sessions"], summary="List spreadsheet sessions")
def api_list_sessions(user: dict = Depends(require_roles("Finance", "Manager"))):
    """Return all sessions (metadata only, filtered by role)."""
    return list_sessions(user_id=user["id"], role=user["role"])


@app.get("/api/project-categories", tags=["Spreadsheet Sessions"], summary="List session categories")
def api_list_project_categories(user: dict = Depends(require_roles("Finance", "Manager"))):
    return list_project_categories()


class ProjectCategoryRequest(BaseModel):
    name: str


@app.post("/api/project-categories", tags=["Spreadsheet Sessions"], summary="Add session category")
def api_add_project_category(
    req: ProjectCategoryRequest,
    user: dict = Depends(require_roles("Finance")),
):
    name = req.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Project name cannot be empty.")
    return {"name": add_project_category(name)}


@app.post("/api/sessions", tags=["Spreadsheet Sessions"], summary="Save spreadsheet session")
def api_create_session(
    req: SaveSessionRequest,
    user: dict = Depends(require_roles("Finance")),
):
    """Create a new saved session from current state."""
    try:
        tx_dicts = [tx.model_dump() for tx in req.transactions]
        add_project_categories([tx.get("project", "") for tx in tx_dicts])
        # Compute fresh summary before saving
        summary = recalculate_summary(
            opening_balance=req.opening_balance,
            start_date=req.start_date,
            end_date=req.end_date,
            transactions=tx_dicts
        )
        name = req.name or f"Petty Cash {req.start_date} – {req.end_date}"
        session = create_session(
            name=name,
            opening_balance=req.opening_balance,
            start_date=req.start_date,
            end_date=req.end_date,
            transactions=summary.get("transactions", tx_dicts),
            summary=summary,
            source_excel_base64=req.source_excel_base64,
            source_excel_filename=req.source_excel_filename,
            created_by=user["id"],
        )
        # Return flattened structure (without nested data blob for list view)
        return {
            "id": session["id"],
            "name": session["name"],
            "created_at": session["created_at"],
            "updated_at": session["updated_at"],
            "opening_balance": session["opening_balance"],
            "start_date": session["start_date"],
            "end_date": session["end_date"],
            "tx_count": session["tx_count"],
        }
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error("Failed to create session: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to create spreadsheet session.")


@app.get("/api/sessions/{session_id}", tags=["Spreadsheet Sessions"], summary="Get spreadsheet session")
def api_get_session(
    session_id: str,
    include_raw: bool = False,
    user: dict = Depends(require_roles("Finance")),
):
    """Load a session's full data (transactions + summary). Excludes heavy source excel base64 unless requested."""
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")
    check_session_access(session, user)
    data = dict(session.get("data") or {})
    if not include_raw:
        data.pop("source_excel_base64", None)
    return {
        "id": session["id"],
        "name": session["name"],
        "created_at": session["created_at"],
        "updated_at": session["updated_at"],
        "opening_balance": session["opening_balance"],
        "start_date": session["start_date"],
        "end_date": session["end_date"],
        "tx_count": session["tx_count"],
        **data,
    }


@app.post("/api/sessions/{session_id}/sync-to-reports", tags=["Spreadsheet Sessions"], summary="Move spreadsheet session entries into Reports (Finance)")
def api_sync_session_to_reports(
    session_id: str,
    finance: dict = Depends(require_roles("Finance")),
):
    """Import all transactions from a Spreadsheet Utility session into the canonical ledger and Reports."""
    try:
        return sync_session_to_reports(session_id=session_id, finance_user_id=finance["id"])
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/sessions/{session_id}/zip", tags=["Spreadsheet Sessions"], summary="Export spreadsheet session as ZIP bundle")
def api_export_session_zip(
    session_id: str,
    user: dict = Depends(require_roles("Finance")),
):
    """Export spreadsheet session as a complete ZIP bundle containing the styled workbook,
    offline HTML evidence viewer, and all attached voucher documents."""
    session = get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")
    check_session_access(session, user)
    data = session.get("data") or {}
    tx_dicts = data.get("transactions") or []
    summary = data.get("summary")
    try:
        zip_buf = generate_session_zip_bundle(
            opening_balance=session["opening_balance"],
            start_date=session["start_date"],
            end_date=session["end_date"],
            transactions=tx_dicts,
            session_name=session.get("name"),
            summary=summary,
        )
        clean_name = re.sub(r"[^A-Za-z0-9._-]", "_", session.get("name", "Session")).strip("_")
        filename = f"{clean_name}_Bundle.zip"
        return StreamingResponse(
            zip_buf,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except Exception as e:
        logger.error("Failed to generate session ZIP bundle: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to generate session ZIP bundle.")


@app.put("/api/sessions/{session_id}", tags=["Spreadsheet Sessions"], summary="Update spreadsheet session")
def api_update_session(
    session_id: str,
    req: SaveSessionRequest,
    user: dict = Depends(require_roles("Finance")),
):
    """Save/overwrite an existing session with new state."""
    existing = get_session(session_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Session not found.")
    check_session_access(existing, user)
    try:
        tx_dicts = [tx.model_dump() for tx in req.transactions]
        add_project_categories([tx.get("project", "") for tx in tx_dicts])
        summary = recalculate_summary(
            opening_balance=req.opening_balance,
            start_date=req.start_date,
            end_date=req.end_date,
            transactions=tx_dicts
        )
        session = update_session(
            session_id=session_id,
            opening_balance=req.opening_balance,
            start_date=req.start_date,
            end_date=req.end_date,
            transactions=summary.get("transactions", tx_dicts),
            summary=summary,
            source_excel_base64=req.source_excel_base64,
            source_excel_filename=req.source_excel_filename,
            name=req.name,
        )
        return {
            "id": session["id"],
            "name": session["name"],
            "created_at": session["created_at"],
            "updated_at": session["updated_at"],
            "opening_balance": session["opening_balance"],
            "start_date": session["start_date"],
            "end_date": session["end_date"],
            "tx_count": session["tx_count"],
        }
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error("Failed to update session: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to update spreadsheet session.")


@app.patch("/api/sessions/{session_id}/rename", tags=["Spreadsheet Sessions"], summary="Rename spreadsheet session")
def api_rename_session(
    session_id: str,
    req: RenameSessionRequest,
    user: dict = Depends(require_roles("Finance")),
):
    """Rename a session without changing its data."""
    existing = get_session(session_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Session not found.")
    check_session_access(existing, user)
    session = rename_session(session_id, req.name)
    return {"id": session["id"], "name": session["name"], "updated_at": session["updated_at"]}


@app.delete("/api/sessions/{session_id}", tags=["Spreadsheet Sessions"], summary="Delete spreadsheet session")
def api_delete_session(
    session_id: str,
    user: dict = Depends(require_roles("Finance")),
):
    """Permanently delete a session."""
    existing = get_session(session_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Session not found.")
    check_session_access(existing, user)
    if not delete_session(session_id):
        raise HTTPException(status_code=404, detail="Session not found.")
    return {"deleted": True}


# ─── Drilldown Export ─────────────────────────────────────────────────────────

@app.post("/api/export-drilldown", tags=["Spreadsheet Sessions"], summary="Export drilldown Excel")
def export_drilldown(
    req: DrilldownExportRequest,
    user: dict = Depends(require_roles("Finance")),
):
    try:
        tx_dicts = [tx.model_dump() for tx in req.transactions]
        excel_buf = generate_drilldown_excel(req.project, req.type, tx_dicts)
        filename = f"Details_{req.project}_{req.type}.xlsx".replace(" ", "_").replace("/", "-")
        return StreamingResponse(
            excel_buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename=\"{filename}\""}
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error("Export drilldown error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Export drilldown error.")


# ─── Full Export ──────────────────────────────────────────────────────────────

@app.post("/api/export", tags=["Spreadsheet Sessions"], summary="Export styled Excel")
def export_excel(
    req: RecalculateRequest,
    user: dict = Depends(require_roles("Finance")),
):
    try:
        tx_dicts = [tx.model_dump() for tx in req.transactions]
        excel_buffer = generate_styled_excel(
            opening_balance=req.opening_balance,
            start_date=req.start_date,
            end_date=req.end_date,
            transactions=tx_dicts
        )
        filename = f"Petty_Cash_{req.start_date}_to_{req.end_date}.xlsx".replace(" ", "_").replace("/", "-")
        return StreamingResponse(
            excel_buffer,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename=\"{filename}\""}
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error("Export error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Spreadsheet export error.")


@app.post("/api/export-zip", tags=["Spreadsheet Sessions"], summary="Export spreadsheet state as ZIP bundle")
def export_state_zip(
    req: SaveSessionRequest,
    user: dict = Depends(require_roles("Finance")),
):
    """Export current on-screen spreadsheet state as a complete ZIP bundle."""
    try:
        tx_dicts = [tx.model_dump() for tx in req.transactions]
        zip_buf = generate_session_zip_bundle(
            opening_balance=req.opening_balance,
            start_date=req.start_date,
            end_date=req.end_date,
            transactions=tx_dicts,
            session_name=req.name or f"Petty_Cash_{req.start_date}_to_{req.end_date}",
        )
        clean_name = re.sub(r"[^A-Za-z0-9._-]", "_", req.name or f"Petty_Cash_{req.start_date}_to_{req.end_date}").strip("_")
        filename = f"{clean_name}_Bundle.zip"
        return StreamingResponse(
            zip_buf,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error("Export ZIP error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Export ZIP error.")


# ─── Credit Card Utility ──────────────────────────────────────────────────────


@app.get("/api/credit-cards", tags=["Credit Card Utility"], summary="List credit cards")
def api_list_credit_cards(user: dict = Depends(require_roles("Finance", "Director"))):
    return list_credit_cards()


@app.post("/api/credit-cards", tags=["Credit Card Utility"], summary="Add a credit card")
def api_create_credit_card(
    req: CreditCardCreateRequest,
    user: dict = Depends(require_roles("Finance")),
):
    try:
        return create_credit_card(req.name, user["id"])
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.delete("/api/credit-cards/{card_id}", tags=["Credit Card Utility"], summary="Delete a credit card")
def api_delete_credit_card(
    card_id: str,
    user: dict = Depends(require_roles("Finance")),
):
    if not delete_credit_card(card_id):
        raise HTTPException(status_code=404, detail="Credit card not found.")
    return {"deleted": True}


@app.get("/api/credit-card-entries", tags=["Credit Card Utility"], summary="Get credit card workspace")
def api_get_credit_card_workspace(
    card_id: Optional[str] = None,
    month: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    page: int = 1,
    page_size: int = 25,
    user: dict = Depends(require_roles("Finance", "Director")),
):
    return get_credit_card_workspace(
        card_id=card_id,
        month=month,
        start_date=start_date,
        end_date=end_date,
        page=page,
        page_size=page_size,
    )


@app.put("/api/credit-card-entries/settings", tags=["Credit Card Utility"], summary="Update credit card opening balance and date range")
def api_update_credit_card_settings(
    req: CreditCardSettingsRequest,
    user: dict = Depends(require_roles("Finance")),
):
    return update_credit_card_settings(req.opening_balance, req.start_date, req.end_date, user["id"])


@app.post("/api/credit-card-entries", tags=["Credit Card Utility"], summary="Add credit card entry")
def api_create_credit_card_entry(
    req: CreditCardEntryRequest,
    user: dict = Depends(require_roles("Finance")),
):
    try:
        return create_credit_card_entry(req.model_dump(), user["id"])
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.put("/api/credit-card-entries/{entry_id}", tags=["Credit Card Utility"], summary="Update credit card entry")
def api_update_credit_card_entry(
    entry_id: str,
    req: CreditCardEntryRequest,
    user: dict = Depends(require_roles("Finance")),
):
    updated = update_credit_card_entry(entry_id, req.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail="Credit card entry not found.")
    return updated


@app.delete("/api/credit-card-entries/{entry_id}", tags=["Credit Card Utility"], summary="Delete credit card entry")
def api_delete_credit_card_entry(
    entry_id: str,
    user: dict = Depends(require_roles("Finance")),
):
    if not delete_credit_card_entry(entry_id):
        raise HTTPException(status_code=404, detail="Credit card entry not found.")
    return {"deleted": True}


@app.post("/api/credit-card-entries/upload", tags=["Credit Card Utility"], summary="Upload Excel sheet into Credit Card Utility")
async def api_upload_credit_card_excel(
    file: UploadFile = File(...),
    card_id: Optional[str] = None,
    user: dict = Depends(require_roles("Finance")),
):
    if not file.filename.endswith((".xlsx", ".xls", ".xlsm")):
        raise HTTPException(status_code=400, detail="Only Excel files (.xlsx, .xls) are supported.")
    try:
        content = await file.read()
        result = import_credit_card_excel(content, card_id=card_id, actor_id=user["id"])
        return result
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error("Failed to import credit card Excel file: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to process uploaded Excel file.")


@app.post("/api/credit-card-entries/recalculate", tags=["Credit Card Utility"], summary="Recalculate credit card summary")
def api_recalculate_credit_card(
    req: RecalculateRequest,
    user: dict = Depends(require_roles("Finance", "Director")),
):
    tx_dicts = [tx.model_dump() for tx in req.transactions]
    return recalculate_summary(
        opening_balance=req.opening_balance,
        start_date=req.start_date,
        end_date=req.end_date,
        transactions=tx_dicts,
    )


@app.post("/api/credit-card-entries/export", tags=["Credit Card Utility"], summary="Export credit card Excel")
def api_export_credit_card_excel(
    req: RecalculateRequest,
    user: dict = Depends(require_roles("Finance", "Director")),
):
    tx_dicts = [tx.model_dump() for tx in req.transactions]
    excel_buffer = generate_styled_excel(
        opening_balance=req.opening_balance,
        start_date=req.start_date,
        end_date=req.end_date,
        transactions=tx_dicts,
    )
    filename = f"Credit_Card_{req.start_date or 'All'}_to_{req.end_date or 'Current'}.xlsx".replace(" ", "_").replace("/", "-")
    return StreamingResponse(
        excel_buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/credit-card-entries/export-zip", tags=["Credit Card Utility"], summary="Export credit card ZIP bundle")
def api_export_credit_card_zip(
    req: SaveSessionRequest,
    user: dict = Depends(require_roles("Finance", "Director")),
):
    tx_dicts = [tx.model_dump() for tx in req.transactions]
    zip_buf = generate_session_zip_bundle(
        opening_balance=req.opening_balance,
        start_date=req.start_date,
        end_date=req.end_date,
        transactions=tx_dicts,
        session_name=req.name or "Credit_Card_Ledger",
    )
    clean_name = re.sub(r"[^A-Za-z0-9._-]", "_", req.name or "Credit_Card_Ledger").strip("_")
    return StreamingResponse(
        zip_buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{clean_name}_Bundle.zip"'},
    )


@app.post("/api/credit-card-entries/export-drilldown", tags=["Credit Card Utility"], summary="Export credit card drilldown Excel")
def api_export_credit_card_drilldown(
    req: DrilldownExportRequest,
    user: dict = Depends(require_roles("Finance", "Director")),
):
    tx_dicts = [tx.model_dump() for tx in req.transactions]
    excel_buf = generate_drilldown_excel(req.project, req.type, tx_dicts)
    filename = f"CreditCard_{req.project}_{req.type}.xlsx".replace(" ", "_").replace("/", "-")
    return StreamingResponse(
        excel_buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ─── Vendor Bills ─────────────────────────────────────────────────────────────


class VendorBillRequest(BaseModel):
    date: str
    payment_mode: str
    amount: Optional[float] = 0.0
    category: Optional[str] = ""
    ledger: Optional[str] = ""
    supplier: Optional[str] = ""
    invoice_no: Optional[str] = ""
    invoice_date: Optional[str] = ""
    purpose: Optional[str] = ""
    subtotal: Optional[float] = None
    cgst_9: Optional[float] = None
    sgst_9: Optional[float] = None
    vendor_name: Optional[str] = ""
    description: Optional[str] = ""
    attachment: Optional[Dict[str, Any]] = None


class VendorBillsExportRequest(BaseModel):
    bills: List[Dict[str, Any]] = Field(default_factory=list)
    start_date: Optional[str] = ""
    end_date: Optional[str] = ""


@app.get("/api/vendor-bills", tags=["Vendor Bills"], summary="List vendor bills (Finance & Director)")
def api_list_vendor_bills(
    month: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    payment_mode: Optional[str] = None,
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 25,
    user: dict = Depends(require_roles("Finance", "Director")),
):
    return list_vendor_bills(
        month=month,
        start_date=start_date,
        end_date=end_date,
        payment_mode=payment_mode,
        search=search,
        page=page,
        page_size=page_size,
    )


@app.post("/api/vendor-bills", tags=["Vendor Bills"], summary="Create a vendor bill (Finance)")
def api_create_vendor_bill(
    req: VendorBillRequest,
    user: dict = Depends(require_roles("Finance")),
):
    try:
        return create_vendor_bill(req.model_dump(), user["id"])
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))


@app.put("/api/vendor-bills/{bill_id}", tags=["Vendor Bills"], summary="Update a vendor bill (Finance)")
def api_update_vendor_bill(
    bill_id: str,
    req: VendorBillRequest,
    user: dict = Depends(require_roles("Finance")),
):
    try:
        updated = update_vendor_bill(bill_id, req.model_dump())
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    if not updated:
        raise HTTPException(status_code=404, detail="Vendor bill not found.")
    return updated


@app.delete("/api/vendor-bills/{bill_id}", tags=["Vendor Bills"], summary="Delete a vendor bill (Finance)")
def api_delete_vendor_bill(
    bill_id: str,
    user: dict = Depends(require_roles("Finance")),
):
    if not delete_vendor_bill(bill_id):
        raise HTTPException(status_code=404, detail="Vendor bill not found.")
    return {"deleted": True}


@app.post("/api/vendor-bills/export", tags=["Vendor Bills"], summary="Export vendor bills Excel (Finance & Director)")
def api_export_vendor_bills_excel(
    req: VendorBillsExportRequest,
    user: dict = Depends(require_roles("Finance", "Director")),
):
    excel_buffer = generate_vendor_bills_excel(
        bills=req.bills,
        start_date=req.start_date or "",
        end_date=req.end_date or "",
    )
    suffix = f"{req.start_date or 'All'}_to_{req.end_date or 'Current'}" if (req.start_date or req.end_date) else "All"
    filename = f"Vendor_Bills_{suffix}.xlsx".replace(" ", "_").replace("/", "-")
    return StreamingResponse(
        excel_buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/api/vendor-bills/export-zip", tags=["Vendor Bills"], summary="Export vendor bills ZIP bundle with attachments (Finance & Director)")
def api_export_vendor_bills_zip(
    req: VendorBillsExportRequest,
    user: dict = Depends(require_roles("Finance", "Director")),
):
    zip_buf = generate_vendor_bills_zip_bundle(
        bills=req.bills,
        start_date=req.start_date or "",
        end_date=req.end_date or "",
    )
    suffix = f"{req.start_date or 'All'}_to_{req.end_date or 'Current'}" if (req.start_date or req.end_date) else "All"
    filename = f"Vendor_Bills_{suffix}_Bundle.zip".replace(" ", "_").replace("/", "-")
    return StreamingResponse(
        zip_buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ─── Serve Frontend ───────────────────────────────────────────────────────────

frontend_dist = os.path.join(BASE_DIR, "frontend", "dist")
if os.path.exists(frontend_dist):
    app.mount("/assets", StaticFiles(directory=os.path.join(frontend_dist, "assets")), name="assets")

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"])
    def serve_frontend(full_path: str):
        file_path = os.path.join(frontend_dist, full_path)
        if os.path.exists(file_path) and os.path.isfile(file_path):
            if full_path == "manifest.webmanifest":
                return FileResponse(file_path, media_type="application/manifest+json")
            if full_path == "sw.js":
                return FileResponse(
                    file_path,
                    media_type="application/javascript",
                    headers={"Cache-Control": "no-cache"},
                )
            return FileResponse(file_path)
        return FileResponse(os.path.join(frontend_dist, "index.html"))
