from __future__ import annotations

import asyncio
import sys
from types import ModuleType
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import numpy as np
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import func, inspect, select

from app.config import Settings
from app.db.base import Base
from app.db.models import (
    CaptureSession,
    Evaluation,
    EvaluationEmbedding,
    EvaluationView,
    PostureObservation,
    Subject,
    utc_now,
)
from app.db.store import EvaluationStore
from app.main import create_app
from app.services.local_embedding_model import (
    EMBEDDING_DIMENSION,
    EMBEDDING_MODEL_NAME,
    EMBEDDING_MODEL_REVISION,
    EmbeddingModelUnavailableError,
    LocalMultilingualE5,
)
from app.services.semantic_search_service import (
    EmbeddingIndexManager,
    SemanticSearchService,
)


class FakeSentenceModel:
    def __init__(self) -> None:
        self.inputs: list[str] = []

    def get_sentence_embedding_dimension(self) -> int:
        return EMBEDDING_DIMENSION

    def encode(self, texts: list[str], **kwargs: Any) -> np.ndarray:
        assert kwargs["normalize_embeddings"] is True
        self.inputs.extend(texts)
        vectors = []
        for text in texts:
            vector = np.zeros(EMBEDDING_DIMENSION, dtype=np.float32)
            lower_text = text.lower()
            if "hombros" in lower_text:
                vector[0] = 1
            elif "tobillos" in lower_text:
                vector[1] = 1
            else:
                vector[2] = 1
            vectors.append(vector)
        return np.asarray(vectors)


class FakeLoader:
    def __init__(self) -> None:
        self.model = FakeSentenceModel()
        self.calls = 0

    def __call__(self) -> FakeSentenceModel:
        self.calls += 1
        return self.model


def test_embedding_model_cache_dir_is_configurable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv(
        "POSTURE_AI_EMBEDDING_MODEL_CACHE_DIR",
        r"%LOCALAPPDATA%\PostureAI\models\huggingface",
    )

    settings = Settings.from_environment()

    assert settings.embedding_model_cache_dir == (
        tmp_path / "PostureAI" / "models" / "huggingface"
    ).resolve()


def test_local_model_loader_uses_pinned_revision_and_offline_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    snapshot_calls: list[dict[str, Any]] = []
    model_calls: list[tuple[str, dict[str, Any]]] = []

    def snapshot_download(**kwargs: Any) -> str:
        snapshot_calls.append(kwargs)
        return str(tmp_path / "snapshot")

    class FakeSentenceTransformer:
        def __init__(self, path: str, **kwargs: Any) -> None:
            model_calls.append((path, kwargs))

    hub_module = ModuleType("huggingface_hub")
    hub_module.__path__ = []
    hub_module.snapshot_download = snapshot_download
    errors_module = ModuleType("huggingface_hub.errors")
    errors_module.HfHubHTTPError = type("HfHubHTTPError", (Exception,), {})
    errors_module.LocalEntryNotFoundError = type(
        "LocalEntryNotFoundError", (Exception,), {}
    )
    sentence_transformers_module = ModuleType("sentence_transformers")
    sentence_transformers_module.SentenceTransformer = FakeSentenceTransformer
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub_module)
    monkeypatch.setitem(sys.modules, "huggingface_hub.errors", errors_module)
    monkeypatch.setitem(
        sys.modules, "sentence_transformers", sentence_transformers_module
    )

    model = LocalMultilingualE5(model_cache_dir=tmp_path)._load_local_model()

    assert isinstance(model, FakeSentenceTransformer)
    assert snapshot_calls == [
        {
            "repo_id": EMBEDDING_MODEL_NAME,
            "revision": EMBEDDING_MODEL_REVISION,
            "cache_dir": str(tmp_path),
            "local_files_only": True,
        }
    ]
    assert model_calls == [
        (str(tmp_path / "snapshot"), {"device": "cpu", "local_files_only": True})
    ]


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


def make_store(tmp_path: Path) -> EvaluationStore:
    database_path = (tmp_path / "semantic.sqlite").as_posix()
    store = EvaluationStore(f"sqlite:///{database_path}")
    Base.metadata.create_all(store.engine)
    return store


def add_evaluation(
    store: EvaluationStore,
    pseudonym: str,
    text: str,
    *,
    version: int = 1,
    is_current: bool = True,
    session_id: UUID | None = None,
) -> tuple[UUID, UUID, UUID]:
    session_id = session_id or uuid4()
    now = utc_now()
    with store._sessions.begin() as db:
        subject = db.scalar(select(Subject).where(Subject.pseudonym == pseudonym))
        if subject is None:
            subject = Subject(pseudonym=pseudonym)
            db.add(subject)
            db.flush()
        capture_session = db.get(CaptureSession, session_id)
        if capture_session is None:
            capture_session = CaptureSession(
                id=session_id,
                subject_id=subject.id,
                modality="standing",
                status="completed",
                created_at=now,
                updated_at=now,
            )
            db.add(capture_session)
        evaluation = Evaluation(
            session_id=session_id,
            version=version,
            status="ready",
            method="geometric_heuristic_v3",
            source_fingerprint=f"{pseudonym}-{version}-{uuid4().hex}",
            is_current=is_current,
            report={"summary": [f"Resumen general: {text}"]},
            observation_report={},
            created_at=now,
        )
        db.add(evaluation)
        db.flush()
        view_result = EvaluationView(
            evaluation_id=evaluation.id,
            view="front",
            status="ready",
            details={},
        )
        db.add(view_result)
        db.flush()
        observation = PostureObservation(
            view_id=view_result.id,
            title="Observación geométrica",
            text=text,
            severity="info",
            related_metrics=[],
            details={"description": text},
        )
        db.add(observation)
        db.flush()
        return evaluation.id, subject.id, observation.id


def test_e5_uses_prefixes_normalizes_and_reuses_loaded_model() -> None:
    loader = FakeLoader()
    embedder = LocalMultilingualE5(model_loader=loader)

    document_vectors = embedder.encode_documents(["  inclinación   de hombros \n"])
    query_vector = embedder.encode_query("  inclinación de hombros ")

    assert loader.calls == 1
    assert len(document_vectors[0]) == EMBEDDING_DIMENSION
    assert len(query_vector) == EMBEDDING_DIMENSION
    assert loader.model.inputs == [
        "passage: inclinación de hombros",
        "query: inclinación de hombros",
    ]


def test_model_dimension_mismatch_is_reported() -> None:
    class WrongDimensionModel(FakeSentenceModel):
        def get_sentence_embedding_dimension(self) -> int:
            return 128

    embedder = LocalMultilingualE5(model_loader=WrongDimensionModel)
    with pytest.raises(EmbeddingModelUnavailableError, match="se requieren 384"):
        embedder.encode_query("consulta")


def test_missing_local_model_marks_pending_documents_failed(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    add_evaluation(store, "P-0000000000000001", "Inclinación de hombros.")

    def missing_model() -> Any:
        raise FileNotFoundError("weights are not cached")

    service = SemanticSearchService(store, LocalMultilingualE5(missing_model))
    try:
        with pytest.raises(EmbeddingModelUnavailableError, match="cargar localmente"):
            service.index_pending(batch_size=8)
        assert service.status()["failed"] == 2
        assert service.status()["pending"] == 0
    finally:
        store.close()


def test_indexing_is_idempotent_regenerates_changed_content_and_scopes_search(
    tmp_path: Path,
) -> None:
    store = make_store(tmp_path)
    loader = FakeLoader()
    service = SemanticSearchService(store, LocalMultilingualE5(loader))
    legacy_session_id = uuid4()
    legacy_id, subject_id, _ = add_evaluation(
        store,
        "P-0000000000000001",
        "Inclinación de hombros.",
        version=1,
        is_current=False,
        session_id=legacy_session_id,
    )
    current_id, _, current_observation_id = add_evaluation(
        store,
        "P-0000000000000001",
        "Evaluación actual de hombros.",
        version=2,
        session_id=legacy_session_id,
    )
    other_id, other_subject_id, _ = add_evaluation(
        store,
        "P-0000000000000002",
        "Observación de tobillos.",
    )
    try:
        first_run = service.index_pending(batch_size=2)
        assert first_run["processed_evaluations"] == 3
        assert first_run["indexed_documents"] == 6
        assert service.status()["ready"] == 6

        second_run = service.index_pending(batch_size=2)
        assert second_run["indexed_documents"] == 0
        assert second_run["unchanged_documents"] == 6
        assert loader.calls == 1

        results = service.search(
            "P-0000000000000001",
            "hombros",
            view="front",
            content_type="observation",
            limit=10,
        )
        assert {item["evaluation_id"] for item in results} == {
            str(legacy_id),
            str(current_id),
        }
        assert all(item["subject_code"] == "P-0000000000000001" for item in results)
        assert results[0]["similarity"] == pytest.approx(1.0)

        cross_subject = service.search(
            "P-0000000000000002",
            "hombros",
            view="front",
            content_type="observation",
            limit=10,
        )
        assert len(cross_subject) == 1
        assert cross_subject[0]["evaluation_id"] == str(other_id)
        assert cross_subject[0]["subject_code"] == "P-0000000000000002"

        with store._sessions.begin() as db:
            observation = db.get(PostureObservation, current_observation_id)
            assert observation is not None
            observation.text = "Los hombros muestran una nueva observación."
        changed_run = service.index_pending(batch_size=2)
        assert changed_run["indexed_documents"] == 1
        with store._sessions() as db:
            assert db.scalar(
                select(func.count(EvaluationEmbedding.id)).where(
                    EvaluationEmbedding.evaluation_id == current_id,
                    EvaluationEmbedding.content_type == "observation",
                )
            ) == 1

        assert store.delete_session(str(legacy_session_id)) is True
        with store._sessions() as db:
            assert db.scalar(
                select(func.count(EvaluationEmbedding.id)).where(
                    EvaluationEmbedding.subject_id == subject_id
                )
            ) == 0
            assert db.scalar(
                select(func.count(EvaluationEmbedding.id)).where(
                    EvaluationEmbedding.subject_id == other_subject_id
                )
            ) == 2
    finally:
        store.close()


def test_embedding_endpoints_index_and_search_with_subject_filter(
    tmp_path: Path,
) -> None:
    store = make_store(tmp_path)
    add_evaluation(
        store, "P-0000000000000001", "Inclinación de hombros."
    )
    add_evaluation(
        store, "P-0000000000000002", "Observación de tobillos."
    )
    app = create_app(Settings(database_url="sqlite:///:memory:"))
    search_service = SemanticSearchService(store, LocalMultilingualE5(FakeLoader()))
    manager = EmbeddingIndexManager(search_service)
    app.state.semantic_search_service = search_service
    app.state.embedding_index_manager = manager
    try:
        started = api_request(
            app, "POST", "/api/embeddings/generate", {"batch_size": 1}
        )
        assert started.status_code == 202
        for _ in range(100):
            status_response = api_request(app, "GET", "/api/embeddings/status")
            assert status_response.status_code == 200
            if status_response.json()["job"]["state"] != "running":
                break
            asyncio.run(asyncio.sleep(0.01))
        assert status_response.json()["job"]["state"] == "completed"
        assert status_response.json()["ready"] == 4

        search = api_request(
            app,
            "POST",
            "/api/observations/search",
            {
                "subject_code": "P-0000000000000001",
                "query": "hombros",
                "view": "front",
                "content_type": "observation",
            },
        )
        assert search.status_code == 200
        assert search.json()["count"] == 1
        assert search.json()["items"][0]["subject_code"] == "P-0000000000000001"
        assert "no representa similitud clínica" in (
            search.json()["similarity_disclaimer"]
        )
    finally:
        manager.close()
        store.close()
        app.state.evaluation_database.close()


def test_embedding_migration_up_down_and_up_uses_isolated_sqlite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    migration_db = (tmp_path / "alembic-embeddings.sqlite").as_posix()
    monkeypatch.setenv("POSTURE_AI_DATABASE_URL", f"sqlite:///{migration_db}")
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "migrations"))

    command.upgrade(config, "head")
    command.check(config)
    engine = store_engine(migration_db)
    assert "evaluation_embeddings" in inspect(engine).get_table_names()
    engine.dispose()

    command.downgrade(config, "bd8d31ebd450")
    engine = store_engine(migration_db)
    assert "evaluation_embeddings" not in inspect(engine).get_table_names()
    engine.dispose()

    command.upgrade(config, "head")
    engine = store_engine(migration_db)
    assert "evaluation_embeddings" in inspect(engine).get_table_names()
    engine.dispose()


def store_engine(database_path: str):
    from sqlalchemy import create_engine

    return create_engine(f"sqlite:///{database_path}")
