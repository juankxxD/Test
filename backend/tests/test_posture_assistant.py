from __future__ import annotations

import asyncio
import importlib.util
import json
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import inspect, select

from app.config import Settings
from app.db.base import Base
from app.db.models import (
    AssistantConversation,
    AssistantMessageReference,
    CaptureSession,
    Evaluation,
    EvaluationView,
    PostureMetric,
    PostureObservation,
    Subject,
    utc_now,
)
from app.db.store import (
    AssistantEvaluationNotFoundError,
    AssistantSubjectMismatchError,
    EvaluationPersistenceError,
    EvaluationStore,
)
from app.main import create_app
from app.services.ollama_local_provider import (
    AssistantModelTimeoutError,
    AssistantModelUnavailableError,
    OllamaLocalProvider,
)
from app.services.posture_assistant_service import (
    AssistantResponseValidationError,
    INSUFFICIENT_EVIDENCE_ANSWER,
    PostureAssistantService,
)


SUBJECT_A = "P-0000000000000001"
SUBJECT_B = "P-0000000000000002"


class FakeProvider:
    def __init__(self, answer: str | None = None) -> None:
        self.answer = answer or json.dumps(
            {
                "answer": "La medición registrada es 7.5 grados.",
                "used_source_ids": ["source-1"],
                "insufficient_evidence": False,
            }
        )
        self.calls = 0
        self.last_prompt = ""

    async def status(self) -> dict[str, Any]:
        return {
            "provider": "ollama",
            "model": "qwen2.5:3b",
            "available": True,
            "state": "ready",
            "message": "available",
            "local_only": True,
        }

    async def generate(self, system_prompt: str, prompt: str) -> str:
        assert "No diagnostiques" in system_prompt
        self.calls += 1
        self.last_prompt = prompt
        return self.answer


class FakeSemanticSearch:
    def __init__(self, results: list[dict[str, Any]] | None = None) -> None:
        self.results = results or []
        self.calls: list[dict[str, Any]] = []

    def search(self, subject_code: str, query: str, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append({"subject_code": subject_code, "query": query, **kwargs})
        return self.results


def make_store(tmp_path: Path) -> EvaluationStore:
    path = (tmp_path / "assistant.sqlite").as_posix()
    store = EvaluationStore(f"sqlite:///{path}")
    Base.metadata.create_all(store.engine)
    return store


def add_subject(store: EvaluationStore, code: str) -> UUID:
    with store._sessions.begin() as db:
        subject = Subject(pseudonym=code)
        db.add(subject)
        db.flush()
        return subject.id


def add_evaluation(
    store: EvaluationStore,
    subject_code: str,
    value: float,
    text: str,
    *,
    created_at=None,
) -> tuple[UUID, UUID]:
    now = created_at or utc_now()
    session_id = uuid4()
    with store._sessions.begin() as db:
        subject = db.scalar(select(Subject).where(Subject.pseudonym == subject_code))
        if subject is None:
            subject = Subject(pseudonym=subject_code)
            db.add(subject)
            db.flush()
        session = CaptureSession(
            id=session_id,
            subject_id=subject.id,
            modality="standing",
            status="completed",
            created_at=now,
            updated_at=now,
        )
        db.add(session)
        evaluation = Evaluation(
            session_id=session_id,
            version=1,
            status="needs_review",
            method="geometric_heuristic_v3",
            source_fingerprint=uuid4().hex,
            is_current=True,
            report={"thresholds": {"shoulder_tilt": 5.0}},
            observation_report={},
            created_at=now,
        )
        db.add(evaluation)
        db.flush()
        view = EvaluationView(
            evaluation_id=evaluation.id,
            view="front",
            status="needs_review",
            details={},
        )
        db.add(view)
        db.flush()
        db.add(
            PostureMetric(
                view_id=view.id,
                name="shoulder_tilt",
                value=value,
                unit="degrees",
                threshold=5.0,
                status="exceeds_threshold",
                details={"landmark_ids": [11, 12]},
            )
        )
        db.add(
            PostureObservation(
                view_id=view.id,
                title="Inclinación de hombros",
                text=text,
                severity="attention",
                related_metrics=["shoulder_tilt"],
                details={},
            )
        )
        db.flush()
        return evaluation.id, session_id


def api_request(
    app: FastAPI,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
) -> Response:
    async def send() -> Response:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            return await client.request(method, path, json=body)

    return asyncio.run(send())


def test_chat_uses_sql_metrics_validates_sources_and_persists_conversation(
    tmp_path: Path,
) -> None:
    store = make_store(tmp_path)
    evaluation_id, _ = add_evaluation(
        store, SUBJECT_A, 7.5, "Se observa inclinación de hombros."
    )
    provider = FakeProvider()
    service = PostureAssistantService(store, FakeSemanticSearch(), provider)
    try:
        result = asyncio.run(
            service.chat(
                subject_code=SUBJECT_A,
                question="¿Cuál es el valor de la métrica?",
                evaluation_id=evaluation_id,
                conversation_id=None,
            )
        )
        assert result["answer"] == "La medición registrada es 7.5 grados."
        assert result["insufficient_evidence"] is False
        assert result["sources"][0]["evaluation_id"] == str(evaluation_id)
        assert result["sources"][0]["source_type"] == "metric"
        assert result["sources"][0]["metric"] == "shoulder_tilt"

        conversations = store.list_assistant_conversations(SUBJECT_A)
        assert len(conversations) == 1
        loaded = store.get_assistant_conversation(
            UUID(result["conversation_id"]), SUBJECT_A
        )
        assert [message["role"] for message in loaded["messages"]] == [
            "user",
            "assistant",
        ]
        assert loaded["messages"][1]["references"][0]["evaluation_id"] == str(
            evaluation_id
        )
        continued = asyncio.run(
            service.chat(
                subject_code=SUBJECT_A,
                question="¿Qué observación aparece?",
                evaluation_id=None,
                conversation_id=UUID(result["conversation_id"]),
            )
        )
        assert continued["conversation_id"] == result["conversation_id"]
        loaded = store.get_assistant_conversation(
            UUID(result["conversation_id"]), SUBJECT_A
        )
        assert [message["role"] for message in loaded["messages"]] == [
            "user",
            "assistant",
            "user",
            "assistant",
        ]
    finally:
        store.close()


def test_subject_scope_and_current_evaluation_validation(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    evaluation_a, _ = add_evaluation(
        store, SUBJECT_A, 7.5, "Observación del sujeto A."
    )
    evaluation_b, _ = add_evaluation(
        store, SUBJECT_B, 2.0, "Texto privado del sujeto B."
    )
    try:
        context = store.get_assistant_context(SUBJECT_A, evaluation_id=evaluation_a)
        assert all(item["subject_code"] == SUBJECT_A for item in context)
        assert "Texto privado del sujeto B." not in json.dumps(context)
        with pytest.raises(AssistantEvaluationNotFoundError):
            store.get_assistant_context(SUBJECT_A, evaluation_id=evaluation_b)
        saved = store.save_assistant_exchange(
            subject_code=SUBJECT_A,
            conversation_id=None,
            evaluation_id=evaluation_a,
            user_content="pregunta",
            assistant_content="respuesta",
            references=[],
        )
        with pytest.raises(AssistantSubjectMismatchError):
            store.save_assistant_exchange(
                subject_code=SUBJECT_B,
                conversation_id=UUID(saved["conversation_id"]),
                evaluation_id=None,
                user_content="pregunta",
                assistant_content="respuesta",
                references=[],
            )
    finally:
        store.close()


def test_semantic_context_is_scoped_to_current_evaluations(
    tmp_path: Path,
) -> None:
    store = make_store(tmp_path)
    evaluation_a, _ = add_evaluation(
        store, SUBJECT_A, 7.5, "Observación del sujeto A."
    )
    evaluation_b, _ = add_evaluation(
        store, SUBJECT_B, 2.0, "Texto privado del sujeto B."
    )
    semantic = FakeSemanticSearch(
        [
            {
                "evaluation_id": str(evaluation_b),
                "text": "Texto privado del sujeto B.",
            }
        ]
    )
    provider = FakeProvider()
    service = PostureAssistantService(store, semantic, provider)
    try:
        result = asyncio.run(
            service.chat(
                subject_code=SUBJECT_A,
                question="¿Qué observación aparece?",
                evaluation_id=None,
                conversation_id=None,
            )
        )
        assert semantic.calls[0]["current_only"] is True
        assert semantic.calls[0]["subject_code"] == SUBJECT_A
        assert all(source["evaluation_id"] == str(evaluation_a) for source in result["sources"])
        assert "Texto privado del sujeto B." not in provider.last_prompt
    finally:
        store.close()


def test_semantic_retrieval_adds_observation_reference_for_selected_subject(
    tmp_path: Path,
) -> None:
    store = make_store(tmp_path)
    evaluation_id, _ = add_evaluation(
        store, SUBJECT_A, 7.5, "Se observan hombros inclinados."
    )
    semantic = FakeSemanticSearch(
        [{"evaluation_id": str(evaluation_id), "text": "Observación indexada."}]
    )
    provider = FakeProvider(
        json.dumps(
            {
                "answer": "La observación describe una inclinación.",
                "used_source_ids": ["source-1"],
                "insufficient_evidence": False,
            }
        )
    )
    service = PostureAssistantService(store, semantic, provider)
    try:
        result = asyncio.run(
            service.chat(
                subject_code=SUBJECT_A,
                question="¿Qué observación aparece?",
                evaluation_id=None,
                conversation_id=None,
            )
        )
        assert semantic.calls[0]["current_only"] is True
        assert result["sources"][0]["source_type"] == "observation"
        assert result["sources"][0]["evaluation_id"] == str(evaluation_id)
        assert result["sources"][0]["observation"] == "Inclinación de hombros"
    finally:
        store.close()


def test_semantic_persistence_failure_falls_back_to_structured_context(
    tmp_path: Path,
) -> None:
    store = make_store(tmp_path)
    evaluation_id, _ = add_evaluation(
        store, SUBJECT_A, 7.5, "Se observan hombros inclinados."
    )

    class UnavailableSemanticSearch(FakeSemanticSearch):
        def search(self, subject_code: str, query: str, **kwargs: Any) -> list[dict[str, Any]]:
            raise EvaluationPersistenceError("pgvector no disponible")

    provider = FakeProvider(
        json.dumps(
            {
                "answer": "La observación describe una inclinación.",
                "used_source_ids": ["source-1"],
                "insufficient_evidence": False,
            }
        )
    )
    service = PostureAssistantService(
        store, UnavailableSemanticSearch(), provider
    )
    try:
        result = asyncio.run(
            service.chat(
                subject_code=SUBJECT_A,
                question="¿Qué observación aparece?",
                evaluation_id=None,
                conversation_id=None,
            )
        )
        assert "pgvector no disponible" not in result["answer"]
        assert result["retrieval_warning"] is not None
        assert "Se observan hombros inclinados." in provider.last_prompt
        assert all(
            source["evaluation_id"] == str(evaluation_id)
            for source in result["sources"]
        )
    finally:
        store.close()


def test_historical_question_uses_comparison_service_and_cites_both_evaluations(
    tmp_path: Path,
) -> None:
    store = make_store(tmp_path)
    base = utc_now()
    older_id, _ = add_evaluation(
        store,
        SUBJECT_A,
        8.0,
        "Inclinación anterior.",
        created_at=base - timedelta(days=10),
    )
    newer_id, _ = add_evaluation(
        store,
        SUBJECT_A,
        6.0,
        "Inclinación reciente.",
        created_at=base,
    )
    provider = FakeProvider(
        json.dumps(
            {
                "answer": "El valor cambió entre las dos evaluaciones.",
                "used_source_ids": ["source-1", "source-2"],
                "insufficient_evidence": False,
            }
        )
    )
    service = PostureAssistantService(store, FakeSemanticSearch(), provider)
    try:
        result = asyncio.run(
            service.chat(
                subject_code=SUBJECT_A,
                question="¿Qué diferencias hay entre mis dos últimas evaluaciones?",
                evaluation_id=None,
                conversation_id=None,
            )
        )
        assert '"comparable": true' in provider.last_prompt
        assert {source["evaluation_id"] for source in result["sources"]} == {
            str(older_id),
            str(newer_id),
        }
        assert all(
            source["source_type"] == "historical_comparison"
            for source in result["sources"]
        )
    finally:
        store.close()


def test_insufficient_evidence_is_reported_without_calling_model(
    tmp_path: Path,
) -> None:
    store = make_store(tmp_path)
    add_subject(store, SUBJECT_A)
    provider = FakeProvider()
    service = PostureAssistantService(store, FakeSemanticSearch(), provider)
    try:
        result = asyncio.run(
            service.chat(
                subject_code=SUBJECT_A,
                question="¿Qué métricas superaron los umbrales?",
                evaluation_id=None,
                conversation_id=None,
            )
        )
        assert result["insufficient_evidence"] is True
        assert result["sources"] == []
        assert provider.calls == 0
    finally:
        store.close()


def test_response_validation_rejects_unknown_references_and_unfounded_numbers() -> None:
    sources = [
        {
            "source_id": "source-1",
            "fact": {"value": 7.5},
        }
    ]
    with pytest.raises(AssistantResponseValidationError):
        PostureAssistantService._validate_response(
            json.dumps(
                {
                    "answer": "Valor 7.5",
                    "used_source_ids": ["source-99"],
                    "insufficient_evidence": False,
                }
            ),
            sources,
        )

    answer, source_ids, insufficient = PostureAssistantService._validate_response(
        json.dumps(
            {
                "answer": "[source-1]",
                "used_source_ids": ["source-1"],
                "insufficient_evidence": False,
            }
        ),
        sources,
    )
    assert answer == INSUFFICIENT_EVIDENCE_ANSWER
    assert source_ids == []
    assert insufficient is True
    answer, source_ids, insufficient = PostureAssistantService._validate_response(
        json.dumps(
            {
                "answer": "El resultado fue 8.0.",
                "used_source_ids": ["source-1"],
                "insufficient_evidence": False,
            }
        ),
        sources,
    )
    assert insufficient is True
    assert source_ids == []
    assert "No puedo confirmar" in answer

    answer, source_ids, insufficient = PostureAssistantService._validate_response(
        json.dumps(
            {
                "answer": "El resultado fue 7.5 [source-1].",
                "used_source_ids": ["source-1"],
                "insufficient_evidence": False,
            }
        ),
        sources,
    )
    assert answer == "El resultado fue 7.5."
    assert source_ids == ["source-1"]
    assert insufficient is False

    with pytest.raises(AssistantResponseValidationError):
        PostureAssistantService._validate_response(
            json.dumps(
                {
                    "answer": "El resultado fue 7.5 [source-99].",
                    "used_source_ids": ["source-1"],
                    "insufficient_evidence": False,
                }
            ),
            sources,
        )


def test_assistant_context_is_bounded_for_local_generation() -> None:
    evaluation = {
        "id": str(uuid4()),
        "created_at": "2026-01-01T00:00:00+00:00",
        "status": "ready",
        "method": "geometric_heuristic_v3",
        "views": [],
        "metrics": [],
        "observations": [
            {
                "id": str(uuid4()),
                "title": f"Observación {index}",
                "text": "Observación postural de prueba.",
                "severity": "info",
                "view": "front",
                "view_status": "ready",
                "related_metrics": [],
            }
            for index in range(12)
        ],
    }

    sources = PostureAssistantService._build_sources(
        [evaluation], comparison=None, intent="observation"
    )

    assert len(sources) == 8
    assert all(source["source_type"] == "observation" for source in sources)


def test_evaluation_deletion_removes_assistant_references_but_keeps_conversation(
    tmp_path: Path,
) -> None:
    store = make_store(tmp_path)
    evaluation_id, _ = add_evaluation(
        store, SUBJECT_A, 7.5, "Observación de prueba."
    )
    provider = FakeProvider()
    service = PostureAssistantService(store, FakeSemanticSearch(), provider)
    try:
        result = asyncio.run(
            service.chat(
                subject_code=SUBJECT_A,
                question="¿Cuál es el valor de la métrica?",
                evaluation_id=evaluation_id,
                conversation_id=None,
            )
        )
        with store._sessions.begin() as db:
            evaluation = db.get(Evaluation, evaluation_id)
            assert evaluation is not None
            db.delete(evaluation)
        loaded = store.get_assistant_conversation(
            UUID(result["conversation_id"]), SUBJECT_A
        )
        assert loaded["messages"][1]["references"] == []
        with store._sessions() as db:
            assert db.scalar(select(AssistantConversation.id)) is not None
            assert db.scalar(select(AssistantMessageReference.id)) is None
    finally:
        store.close()


def test_ollama_status_reports_missing_model_and_timeout(monkeypatch) -> None:
    class FakeResponse:
        status_code = 200

        def __init__(self, payload: dict[str, Any]) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return self._payload

    class FakeClient:
        response: FakeResponse | None = None
        generation_response: FakeResponse | None = None
        generation_responses: list[FakeResponse] | None = None
        generation_calls = 0
        error: Exception | None = None
        last_payload: dict[str, Any] | None = None

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url: str):
            if self.error:
                raise self.error
            return self.response

        async def post(self, url: str, json: dict[str, Any]):
            FakeClient.last_payload = json
            FakeClient.generation_calls += 1
            if FakeClient.generation_responses:
                return FakeClient.generation_responses.pop(0)
            return self.generation_response

    monkeypatch.setattr(
        "app.services.ollama_local_provider.httpx.AsyncClient",
        lambda **kwargs: FakeClient(),
    )
    provider = OllamaLocalProvider(
        "http://127.0.0.1:11434", "qwen2.5:3b", 0.1
    )
    FakeClient.response = FakeResponse({"models": []})
    missing = asyncio.run(provider.status())
    assert missing["state"] == "model_not_downloaded"
    with pytest.raises(AssistantModelUnavailableError):
        asyncio.run(provider.generate("system", "prompt"))

    FakeClient.error = httpx.ReadTimeout("timeout")
    timed_out = asyncio.run(provider.status())
    assert timed_out["state"] == "timeout"
    with pytest.raises(AssistantModelTimeoutError):
        asyncio.run(provider.generate("system", "prompt"))

    FakeClient.error = None
    FakeClient.response = FakeResponse(
        {"models": [{"name": "qwen2.5:3b"}]}
    )
    FakeClient.generation_response = FakeResponse({"response": '{"answer":"ok"}'})
    FakeClient.generation_responses = [
        FakeResponse({"response": ""}),
        FakeResponse({"response": '{"answer":"ok"}'}),
    ]
    FakeClient.generation_calls = 0
    generated = asyncio.run(provider.generate("system", "prompt"))
    assert generated == '{"answer":"ok"}'
    assert FakeClient.generation_calls == 2
    assert FakeClient.last_payload is not None
    assert FakeClient.last_payload["model"] == "qwen2.5:3b"
    assert FakeClient.last_payload["stream"] is False
    assert FakeClient.last_payload["system"] == "system"


def test_ollama_configuration_rejects_nonlocal_destinations() -> None:
    with pytest.raises(ValueError, match="URL HTTP local"):
        Settings(assistant_ollama_url="https://example.com")
    with pytest.raises(ValueError, match="URL HTTP local"):
        Settings(assistant_ollama_url="http://192.168.1.10:11434")


def test_assistant_api_and_conversation_routes_are_subject_scoped(
    tmp_path: Path,
) -> None:
    database_path = (tmp_path / "assistant-api.sqlite").as_posix()
    store = EvaluationStore(f"sqlite:///{database_path}")
    Base.metadata.create_all(store.engine)
    evaluation_id, _ = add_evaluation(
        store, SUBJECT_A, 7.5, "Observación de prueba."
    )
    app = create_app(Settings(database_url=f"sqlite:///{database_path}"))
    app.state.posture_assistant_service = PostureAssistantService(
        store,
        FakeSemanticSearch(),
        FakeProvider(),
    )
    try:
        response = api_request(
            app,
            "POST",
            "/api/assistant/chat",
            {
                "subject_code": SUBJECT_A,
                "question": "¿Cuál es el valor de la métrica?",
                "evaluation_id": str(evaluation_id),
            },
        )
        assert response.status_code == 200
        conversation_id = response.json()["conversation_id"]
        detail = api_request(
            app,
            "GET",
            f"/api/assistant/conversations/{conversation_id}?subject_code={SUBJECT_A}",
        )
        assert detail.status_code == 200
        wrong_scope = api_request(
            app,
            "GET",
            f"/api/assistant/conversations/{conversation_id}?subject_code={SUBJECT_B}",
        )
        assert wrong_scope.status_code == 409
        deleted = api_request(
            app,
            "DELETE",
            f"/api/assistant/conversations/{conversation_id}?subject_code={SUBJECT_A}",
        )
        assert deleted.status_code == 204
        listing = api_request(
            app,
            "GET",
            f"/api/assistant/conversations?subject_code={SUBJECT_A}",
        )
        assert listing.json()["items"] == []
    finally:
        store.close()
        app.state.evaluation_database.close()


def test_chat_api_reports_local_model_unavailable(tmp_path: Path) -> None:
    database_path = (tmp_path / "assistant-unavailable.sqlite").as_posix()
    store = EvaluationStore(f"sqlite:///{database_path}")
    Base.metadata.create_all(store.engine)
    evaluation_id, _ = add_evaluation(
        store, SUBJECT_A, 7.5, "Observación de prueba."
    )

    class MissingModelProvider(FakeProvider):
        async def generate(self, system_prompt: str, prompt: str) -> str:
            raise AssistantModelUnavailableError("Modelo local no descargado.")

    app = create_app(Settings(database_url=f"sqlite:///{database_path}"))
    app.state.posture_assistant_service = PostureAssistantService(
        store,
        FakeSemanticSearch(),
        MissingModelProvider(),
    )
    try:
        response = api_request(
            app,
            "POST",
            "/api/assistant/chat",
            {
                "subject_code": SUBJECT_A,
                "question": "¿Cuál es el valor de la métrica?",
                "evaluation_id": str(evaluation_id),
            },
        )
        assert response.status_code == 503
        assert "Modelo local no descargado" in response.json()["detail"]
    finally:
        store.close()
        app.state.evaluation_database.close()


def test_assistant_migration_up_and_down_on_isolated_sqlite(tmp_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    migration_path = (
        backend_dir
        / "migrations"
        / "versions"
        / "c13f09a6b814_add_assistant_conversations.py"
    )
    spec = importlib.util.spec_from_file_location("assistant_migration", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = sa.create_engine(
        f"sqlite:///{(tmp_path / 'migration.sqlite').as_posix()}"
    )
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE subjects (id CHAR(32) PRIMARY KEY)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE evaluations (id CHAR(32) PRIMARY KEY)"
            )
            context = MigrationContext.configure(connection)
            with Operations.context(context):
                migration.upgrade()
        assert {
            "assistant_conversations",
            "assistant_messages",
            "assistant_message_references",
        }.issubset(set(inspect(engine).get_table_names()))

        with engine.begin() as connection:
            context = MigrationContext.configure(connection)
            with Operations.context(context):
                migration.downgrade()
        assert not {
            "assistant_conversations",
            "assistant_messages",
            "assistant_message_references",
        }.intersection(set(inspect(engine).get_table_names()))
    finally:
        engine.dispose()
