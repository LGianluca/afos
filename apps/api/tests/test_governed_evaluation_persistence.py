import os
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from queue import Empty, Queue
from unittest.mock import MagicMock
from uuid import UUID

import pytest
from alembic.config import Config
from sqlalchemy import event, select, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session, sessionmaker
from test_release_registry_governance import registry as build_registry

from alembic import command
from app.core.security import session_token_digest
from app.db.auth import create_authentication_transaction_factory
from app.db.governed_evaluation import (
    SQLAlchemyGovernedEvaluationTransaction,
    create_governed_evaluation_transaction_factory,
)
from app.db.intake import create_intake_transaction_factory
from app.db.models.document import Document, DocumentStatus
from app.db.models.dossier import Dossier, DossierStatus
from app.db.models.projects import Project, ProjectStatus
from app.db.models.tenancy import (
    Organization,
    OrganizationMembership,
    Workspace,
)
from app.db.models.tenancy import OrganizationStatus as DbOrganizationStatus
from app.db.models.tenancy import WorkspaceStatus as DbWorkspaceStatus
from app.db.models.user import User, UserStatus
from app.db.models.user_session import UserSession
from app.db.session import create_engine_from_url, create_session_factory
from app.persistence.unit_of_work import unit_of_work_scope
from app.services.authentication import AuthenticationRequiredError, AuthenticationService
from app.services.governed_evaluation import (
    FactSubmission,
    GovernedEvaluationConflictError,
    GovernedEvaluationService,
    GovernedEvaluationValidationError,
)
from app.services.intake import DocumentStatus as ServiceDocumentStatus
from app.services.intake import IntakeService
from app.services.tenancy import Actor, OrganizationRole

API_ROOT = Path(__file__).parents[1]
ALEMBIC_CONFIG = API_ROOT / "alembic.ini"
NOW = datetime(2026, 8, 24, 12, 0, tzinfo=UTC)
ORG = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
WORKSPACE = UUID("bbbbbbbb-bbbb-4bbb-8bb2-bbbbbbbbbbbb")
PROJECT = UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
DOSSIER = UUID("dddddddd-dddd-4ddd-8ddd-dddddddddddd")
DOCUMENT = UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee")
NEW_DOCUMENT = UUID("ffffffff-ffff-4fff-8fff-ffffffffffff")
USER = UUID("11111111-1111-4111-8111-111111111111")
SESSION = UUID("22222222-2222-4222-8222-222222222222")
TOKEN = "A" * 43
ACTOR = Actor(USER, SESSION)


def test_locked_document_catalog_is_tenant_scoped_ordered_and_locked() -> None:
    session = MagicMock(spec=Session)
    session.scalars.return_value = ()
    transaction = SQLAlchemyGovernedEvaluationTransaction(session)
    ids = tuple(
        UUID(value)
        for value in (
            "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "bbbbbbbb-bbbb-4bbb-8bb2-bbbbbbbbbbbb",
            "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
            "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
        )
    )

    assert transaction.locked_documents(*ids) == ()
    statement = session.scalars.call_args.args[0]
    sql = " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
    assert "documents.organization_id" in sql
    assert "documents.workspace_id" in sql
    assert "documents.project_id" in sql
    assert "documents.dossier_id" in sql
    assert "ORDER BY documents.document_id" in sql
    assert sql.endswith("FOR UPDATE OF documents")


def _database_url() -> str:
    value = os.environ.get("AFOS_TEST_DATABASE_URL")
    if value is None:
        pytest.skip("AFOS_TEST_DATABASE_URL is not configured for this test runtime")
    return value


def _seed(session_factory) -> None:
    with session_factory.begin() as session:
        session.add(
            User(
                user_id=USER,
                email_normalized="governed-evaluation@example.com",
                display_name="Governed Evaluation",
                status=UserStatus.ACTIVE,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.flush()
        session.add(
            UserSession(
                session_id=SESSION,
                user_id=USER,
                token_digest=session_token_digest(TOKEN),
                created_at=NOW,
                expires_at=NOW + timedelta(days=1),
            )
        )
        session.add(
            Organization(
                organization_id=ORG,
                display_name="Organization",
                status=DbOrganizationStatus.ACTIVE,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.flush()
        session.add(
            OrganizationMembership(
                organization_id=ORG,
                user_id=USER,
                role=OrganizationRole.OWNER,
                created_at=NOW,
            )
        )
        session.add(
            Workspace(
                workspace_id=WORKSPACE,
                organization_id=ORG,
                display_name="Workspace",
                normalized_name="workspace",
                status=DbWorkspaceStatus.ACTIVE,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.flush()
        session.add(
            Project(
                project_id=PROJECT,
                organization_id=ORG,
                workspace_id=WORKSPACE,
                display_name="Project",
                normalized_name="project",
                status=ProjectStatus.ACTIVE,
                created_by_user_id=USER,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.flush()
        session.add(
            Dossier(
                dossier_id=DOSSIER,
                organization_id=ORG,
                workspace_id=WORKSPACE,
                project_id=PROJECT,
                display_name="Dossier",
                normalized_name="dossier",
                status=DossierStatus.ACTIVE,
                created_by_user_id=USER,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.flush()
        session.add(
            Document(
                document_id=DOCUMENT,
                organization_id=ORG,
                workspace_id=WORKSPACE,
                project_id=PROJECT,
                dossier_id=DOSSIER,
                display_name="document.pdf",
                normalized_name="document.pdf",
                media_type="application/pdf",
                byte_size=100,
                sha256_digest="b" * 64,
                status=DocumentStatus.AVAILABLE,
                created_by_user_id=USER,
                created_at=NOW,
                updated_at=NOW,
            )
        )


def _tracking_session_factory(engine, lifecycle: list[str]):
    class TrackingSession(Session):
        def commit(self) -> None:
            super().commit()
            lifecycle.append("commit")

        def rollback(self) -> None:
            super().rollback()
            lifecycle.append("rollback")

        def close(self) -> None:
            super().close()
            lifecycle.append("close")

    return sessionmaker(
        bind=engine,
        class_=TrackingSession,
        autoflush=False,
        expire_on_commit=False,
        close_resets_only=False,
    )


@pytest.mark.parametrize(
    "linearization",
    [
        "evaluation-first-archive",
        "archive-first-evaluation",
        "evaluation-first-registration",
        "registration-first-evaluation",
        "evaluation-first-revocation",
        "revocation-first-evaluation",
    ],
)
def test_real_postgresql_governed_evaluation_lock_linearizations(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    request: pytest.FixtureRequest,
    linearization: str,
) -> None:
    database_url = _database_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url)
    request.addfinalizer(engine.dispose)
    session_factory = create_session_factory(engine)
    _seed(session_factory)
    governed_registry = build_registry(tmp_path)
    first_ready = threading.Event()
    release_first = threading.Event()
    second_attempted = threading.Event()
    worker_result = tuple[
        str,
        int,
        object,
        BaseException | None,
        tuple[BaseException, ...],
    ]
    results: Queue[worker_result] = Queue(maxsize=2)
    worker_pids: dict[str, list[int]] = {"first": [], "second": []}
    lifecycles: dict[str, list[str]] = {"first": [], "second": []}
    threads: list[tuple[str, threading.Thread]] = []
    primary_error: BaseException | None = None
    cleanup_errors: list[BaseException] = []

    first_name, _, second_name = linearization.partition("-first-")
    mutation_name = second_name if first_name == "evaluation" else first_name

    def first_checkpoint(operation: str) -> str:
        return {
            "evaluation": "FOR UPDATE OF DOCUMENTS",
            "archive": "FOR UPDATE OF DOCUMENTS",
            "registration": "FOR UPDATE OF DOSSIERS",
            "revocation": "FOR UPDATE OF USER_SESSIONS",
        }[operation]

    def run_operation(operation: str, *, first: bool) -> None:
        label = "first" if first else "second"
        sessions: list[Session] = []
        observed: object = None
        error: BaseException | None = None
        worker_cleanup: list[BaseException] = []
        checkpoint_seen = False
        attempt_seen = False

        def make_session() -> Session:
            nonlocal checkpoint_seen, attempt_seen
            factory = _tracking_session_factory(engine, lifecycles[label])
            session = factory()
            sessions.append(session)
            pid = int(session.scalar(text("SELECT pg_backend_pid()")))
            worker_pids[label].append(pid)
            connection = session.connection()
            if first:

                def after_execute(
                    _connection,
                    _cursor,
                    statement,
                    _parameters,
                    _context,
                    _many,
                ) -> None:
                    nonlocal checkpoint_seen
                    if not checkpoint_seen and first_checkpoint(operation) in statement.upper():
                        checkpoint_seen = True
                        first_ready.set()
                        if not release_first.wait(timeout=10):
                            raise AssertionError("first worker was not released")

                event.listen(connection, "after_cursor_execute", after_execute)
            else:

                def before_execute(
                    _connection,
                    _cursor,
                    statement,
                    _parameters,
                    _context,
                    _many,
                ) -> None:
                    nonlocal attempt_seen
                    if not attempt_seen and "FOR UPDATE OF USERS" in statement.upper():
                        attempt_seen = True
                        second_attempted.set()

                event.listen(connection, "before_cursor_execute", before_execute)
            return session

        try:
            if operation == "evaluation":
                service = GovernedEvaluationService(
                    create_governed_evaluation_transaction_factory(make_session),
                    lambda: governed_registry,
                    clock=lambda: NOW,
                )
                result = service.evaluate(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, ())
                observed = tuple(item.document_id for item in result.snapshot.document_catalog)
            elif operation == "archive":
                service = IntakeService(
                    create_intake_transaction_factory(make_session), clock=lambda: NOW
                )
                service.archive_document(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, DOCUMENT)
            elif operation == "registration":
                service = IntakeService(
                    create_intake_transaction_factory(make_session),
                    clock=lambda: NOW,
                    id_factory=lambda: NEW_DOCUMENT,
                )
                service.register_document(
                    ACTOR,
                    ORG,
                    WORKSPACE,
                    PROJECT,
                    DOSSIER,
                    "new.pdf",
                    "application/pdf",
                    200,
                    "c" * 64,
                )
            else:
                service = AuthenticationService(
                    create_authentication_transaction_factory(make_session), clock=lambda: NOW
                )
                service.logout(TOKEN)
        except BaseException as worker_error:
            error = worker_error
        finally:
            for session in sessions:
                if "close" not in lifecycles[label]:
                    try:
                        session.close()
                    except BaseException as cleanup_error:
                        worker_cleanup.append(cleanup_error)
            pid = worker_pids[label][0] if worker_pids[label] else 0
            results.put_nowait((operation, pid, observed, error, tuple(worker_cleanup)))

    try:
        first_thread = threading.Thread(
            target=run_operation,
            args=(first_name,),
            kwargs={"first": True},
            name="first-worker",
        )
        first_thread.start()
        threads.append((first_name, first_thread))
        assert first_ready.wait(timeout=10)
        second_thread = threading.Thread(
            target=run_operation,
            args=(second_name,),
            kwargs={"first": False},
            name="second-worker",
        )
        second_thread.start()
        threads.append((second_name, second_thread))
        assert second_attempted.wait(timeout=10)
        assert len(worker_pids["first"]) == len(worker_pids["second"]) == 1
        first_pid = worker_pids["first"][0]
        second_pid = worker_pids["second"][0]
        assert first_pid > 0 and second_pid > 0 and first_pid != second_pid
        with engine.connect() as observer:
            blockers = set(
                observer.execute(
                    text("SELECT unnest(pg_blocking_pids(:pid))"), {"pid": second_pid}
                ).scalars()
            )
        assert first_pid in blockers
        release_first.set()
    except BaseException as error:
        primary_error = error
    finally:
        release_first.set()
        for worker_name, thread in threads:
            try:
                thread.join(timeout=10)
                if thread.is_alive():
                    cleanup_errors.append(
                        AssertionError(f"worker did not terminate: {worker_name}")
                    )
            except BaseException as cleanup_error:
                cleanup_errors.append(cleanup_error)
        outcomes: list[worker_result] = []
        for _worker_name, _thread in threads:
            try:
                outcomes.append(results.get_nowait())
            except Empty:
                cleanup_errors.append(AssertionError("worker outcome is missing"))
        if primary_error is not None:
            cleanup_errors.extend(
                error for _name, _pid, _observed, error, _cleanup in outcomes if error is not None
            )
    if primary_error is not None:
        for error in cleanup_errors:
            primary_error.add_note(f"cleanup failure: {error!r}")
        raise primary_error
    if cleanup_errors:
        raise cleanup_errors[0]
    assert len(outcomes) == 2
    assert len({item[1] for item in outcomes}) == 2
    expected_evaluation_error = {
        "archive-first-evaluation": GovernedEvaluationConflictError,
        # Legacy metadata has no stored object and cannot enter an evaluation.
        "registration-first-evaluation": GovernedEvaluationConflictError,
        "revocation-first-evaluation": AuthenticationRequiredError,
    }.get(linearization)
    for name, pid, _observed, error, worker_cleanup in outcomes:
        assert pid > 0
        assert worker_cleanup == ()
        label = "first" if name == first_name else "second"
        if name == "evaluation" and expected_evaluation_error is not None:
            assert type(error) is expected_evaluation_error
            assert lifecycles[label] == ["rollback", "close"]
        else:
            assert error is None
            assert lifecycles[label] == ["commit", "close"]

    evaluation_observed = next(item[2] for item in outcomes if item[0] == "evaluation")
    expected_observed = {
        "evaluation-first-archive": (str(DOCUMENT),),
        "archive-first-evaluation": None,
        "evaluation-first-registration": (str(DOCUMENT),),
        "registration-first-evaluation": None,
        "evaluation-first-revocation": (str(DOCUMENT),),
        "revocation-first-evaluation": None,
    }[linearization]
    assert evaluation_observed == expected_observed

    with session_factory() as verification:
        persisted_session = verification.get(UserSession, SESSION)
        persisted_dossier = verification.get(Dossier, DOSSIER)
        persisted_documents = tuple(
            verification.scalars(select(Document).order_by(Document.document_id))
        )
        assert persisted_session is not None
        assert persisted_dossier is not None
        assert persisted_dossier.status is DossierStatus.ACTIVE
        assert persisted_session.revoked_at == (NOW if mutation_name == "revocation" else None)
        expected_documents = {
            "archive": ((DOCUMENT, DocumentStatus.ARCHIVED),),
            "registration": (
                (DOCUMENT, DocumentStatus.AVAILABLE),
                (NEW_DOCUMENT, DocumentStatus.ARCHIVED),
            ),
            "revocation": ((DOCUMENT, DocumentStatus.AVAILABLE),),
        }[mutation_name]
        assert tuple((item.document_id, item.status) for item in persisted_documents) == (
            expected_documents
        )

    with unit_of_work_scope(
        create_governed_evaluation_transaction_factory(session_factory)
    ) as final_transaction:
        final_catalog = final_transaction.locked_documents(ORG, WORKSPACE, PROJECT, DOSSIER)
    assert tuple((item.document_id, item.status) for item in final_catalog) == tuple(
        (document_id, ServiceDocumentStatus(status.value))
        for document_id, status in expected_documents
    )


def test_real_postgresql_governed_evaluation_rollback_is_zero_mutation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    database_url = _database_url()
    monkeypatch.setenv("AFOS_DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = create_engine_from_url(database_url)
    session_factory = create_session_factory(engine)
    governed_registry = build_registry(tmp_path)
    invalid_lifecycle: list[str] = []
    valid_lifecycle: list[str] = []
    try:
        _seed(session_factory)
        invalid_service = GovernedEvaluationService(
            create_governed_evaluation_transaction_factory(
                _tracking_session_factory(engine, invalid_lifecycle)
            ),
            lambda: governed_registry,
            clock=lambda: NOW,
        )
        with pytest.raises(GovernedEvaluationValidationError):
            invalid_service.evaluate(
                ACTOR,
                ORG,
                WORKSPACE,
                PROJECT,
                DOSSIER,
                (FactSubmission("unknown.fact", object()),),  # type: ignore[arg-type]
            )
        assert invalid_lifecycle == ["rollback", "close"]
        with session_factory() as verification:
            row = verification.get(Document, DOCUMENT)
            assert row is not None
            assert row.status is DocumentStatus.AVAILABLE
            assert verification.get(Document, NEW_DOCUMENT) is None
            persisted_session = verification.get(UserSession, SESSION)
            persisted_dossier = verification.get(Dossier, DOSSIER)
            assert persisted_session is not None and persisted_session.revoked_at is None
            assert persisted_dossier is not None
            assert persisted_dossier.status is DossierStatus.ACTIVE

        valid_service = GovernedEvaluationService(
            create_governed_evaluation_transaction_factory(
                _tracking_session_factory(engine, valid_lifecycle)
            ),
            lambda: governed_registry,
            clock=lambda: NOW,
        )
        result = valid_service.evaluate(ACTOR, ORG, WORKSPACE, PROJECT, DOSSIER, ())
        assert valid_lifecycle == ["commit", "close"]
        assert tuple(item.document_id for item in result.snapshot.document_catalog) == (
            str(DOCUMENT),
        )

        with unit_of_work_scope(
            create_governed_evaluation_transaction_factory(session_factory)
        ) as final_transaction:
            catalog = final_transaction.locked_documents(ORG, WORKSPACE, PROJECT, DOSSIER)
        assert tuple((item.document_id, item.status) for item in catalog) == (
            (DOCUMENT, ServiceDocumentStatus.AVAILABLE),
        )
    finally:
        engine.dispose()
