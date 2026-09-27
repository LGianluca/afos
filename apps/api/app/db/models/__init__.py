"""Canonical registry for every SQLAlchemy persistence model."""

from app.db.models.conversation_dossier_release import ConversationDossierRelease
from app.db.models.conversation_dossier_review import ConversationDossierReview
from app.db.models.conversation_evaluation import ConversationEvaluation
from app.db.models.conversation_facts import ConversationFactRevision
from app.db.models.conversations import (
    Conversation,
    ConversationMessage,
    ConversationTurn,
    ConversationTurnAttempt,
)
from app.db.models.document import Document, DocumentStatus
from app.db.models.dossier import Dossier, DossierStatus
from app.db.models.password_credential import PasswordCredential
from app.db.models.projects import Project, ProjectStatus
from app.db.models.tenancy import (
    Organization,
    OrganizationMembership,
    Workspace,
    WorkspaceMembership,
)
from app.db.models.user import User, UserStatus
from app.db.models.user_session import UserSession

__all__ = [
    "Conversation",
    "ConversationDossierRelease",
    "ConversationDossierReview",
    "ConversationEvaluation",
    "ConversationFactRevision",
    "ConversationMessage",
    "ConversationTurn",
    "ConversationTurnAttempt",
    "Document",
    "DocumentStatus",
    "Dossier",
    "DossierStatus",
    "Organization",
    "OrganizationMembership",
    "PasswordCredential",
    "Project",
    "ProjectStatus",
    "User",
    "UserSession",
    "UserStatus",
    "Workspace",
    "WorkspaceMembership",
]
