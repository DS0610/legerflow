"""Import every concrete ORM model here so Alembic sees its table metadata."""

from backend.database.models.account import Account
from backend.database.models.account_opening import AccountOpening
from backend.database.models.base import Base
from backend.database.models.chat_summary import ChatSummary
from backend.database.models.ledger import FinancialProfile, JournalEntry, LedgerRequest, Posting
from backend.database.models.login_session import LoginSession
from backend.database.models.spending_report import ReportGenerationClaim, SpendingReportRecord
from backend.database.models.user import User

__all__ = [
    "Account",
    "AccountOpening",
    "Base",
    "ChatSummary",
    "LoginSession",
    "User",
    "FinancialProfile",
    "JournalEntry",
    "LedgerRequest",
    "Posting",
    "ReportGenerationClaim",
    "SpendingReportRecord",
]
