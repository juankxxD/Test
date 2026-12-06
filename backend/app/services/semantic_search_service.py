from __future__ import annotations

import hashlib
import logging
import threading
import unicodedata
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from app.db.store import EvaluationPersistenceError, EvaluationStore
from app.services.local_embedding_model import (
    EMBEDDING_DIMENSION,
    EMBEDDING_MODEL_NAME,
    EMBEDDING_MODEL_REVISION,
    EmbeddingModelUnavailableError,
    LocalMultilingualE5,
)

LOGGER = logging.getLogger(__name__)
MAX_DOCUMENT_CHARS = 4000


class EmbeddingIndexAlreadyRunningError(Exception):
    """An embedding indexing job is already running."""


class SemanticSearchService:
    def __init__(
        self,
        store: EvaluationStore,
        embedder: LocalMultilingualE5 | None = None,
        *,
        embedding_cache_dir: Path | None = None,
    ) -> None:
        self._store = store
        if embedder is not None:
            self._embedder = embedder
        elif embedding_cache_dir is not None:
            self._embedder = LocalMultilingualE5(
                model_cache_dir=embedding_cache_dir
            )
        else:
            self._embedder = LocalMultilingualE5()

    def index_pending(self, batch_size: int) -> dict[str, int]:
        processed_evaluations = 0
        indexed_documents = 0
        unchanged_documents = 0
        cursor: tuple[datetime, Any] | None = None

        while True:
            sources = self._store.get_embedding_evaluation_batch(cursor, batch_size)
            if not sources:
                break
            documents = self._documents_for_batch(sources)
            pending = self._store.prepare_embedding_documents(
                documents,
                [source["id"] for source in sources],
                EMBEDDING_MODEL_NAME,
                EMBEDDING_MODEL_REVISION,
                EMBEDDING_DIMENSION,
            )
            unchanged_documents += len(documents) - len(pending)
            for start in range(0, len(pending), batch_size):
                current_batch = pending[start : start + batch_size]
                row_ids = [item["id"] for item in current_batch]
                try:
                    vectors = self._embedder.encode_documents(
                        [item["content"] for item in current_batch],
                        batch_size=batch_size,
                    )
                except EmbeddingModelUnavailableError as error:
                    self._store.mark_embeddings_failed(row_ids, str(error))
                    raise
                self._store.save_embedding_vectors(
                    {
                        item["id"]: vector
                        for item, vector in zip(current_batch, vectors, strict=True)
                    },
                    EMBEDDING_DIMENSION,
                )
                indexed_documents += len(current_batch)

            processed_evaluations += len(sources)
            last_source = sources[-1]
            cursor = (last_source["created_at"], last_source["id"])

        return {
            "processed_evaluations": processed_evaluations,
            "indexed_documents": indexed_documents,
            "unchanged_documents": unchanged_documents,
        }

    def search(
        self,
        subject_code: str,
        query: str,
        *,
        view: str | None,
        content_type: str | None,
        limit: int,
        current_only: bool = False,
        evaluation_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        query_text = self._normalize_content(query)
        vector = self._embedder.encode_query(query_text)
        return self._store.search_embeddings(
            subject_code,
            vector,
            EMBEDDING_MODEL_NAME,
            EMBEDDING_MODEL_REVISION,
            EMBEDDING_DIMENSION,
            view=view,
            content_type=content_type,
            limit=limit,
            current_only=current_only,
            evaluation_id=evaluation_id,
        )

    def status(self) -> dict[str, Any]:
        counts = self._store.get_embedding_status(
            EMBEDDING_MODEL_NAME, EMBEDDING_MODEL_REVISION
        )
        return {
            "model_name": EMBEDDING_MODEL_NAME,
            "model_revision": EMBEDDING_MODEL_REVISION,
            "dimension": EMBEDDING_DIMENSION,
            **counts,
        }

    @classmethod
    def _documents_for_batch(
        cls, sources: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        documents: list[dict[str, Any]] = []
        for evaluation in sources:
            summary_lines = [
                cls._normalize_content(str(line))
                for line in evaluation["summary"]
                if isinstance(line, str) and line.strip()
            ]
            summary = cls._normalize_content(" ".join(summary_lines))
            if summary:
                documents.append(
                    cls._document(
                        evaluation,
                        content_type="summary",
                        source_key="evaluation-summary",
                        view=None,
                        content=summary,
                    )
                )
            for observation in evaluation["observations"]:
                content = cls._normalize_content(
                    f"{observation['title']}. {observation['text']}"
                )
                if not content:
                    continue
                documents.append(
                    cls._document(
                        evaluation,
                        content_type="observation",
                        source_key=f"observation:{observation['id']}",
                        view=observation["view"],
                        content=content,
                    )
                )
        return documents

    @classmethod
    def _document(
        cls,
        evaluation: dict[str, Any],
        *,
        content_type: str,
        source_key: str,
        view: str | None,
        content: str,
    ) -> dict[str, Any]:
        content = content[:MAX_DOCUMENT_CHARS]
        return {
            "evaluation_id": evaluation["id"],
            "subject_id": evaluation["subject_id"],
            "content_type": content_type,
            "source_key": source_key,
            "view": view,
            "content": content,
            "content_hash": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        }

    @staticmethod
    def _normalize_content(text: str) -> str:
        return " ".join(unicodedata.normalize("NFKC", text).split())


class EmbeddingIndexManager:
    def __init__(self, service: SemanticSearchService) -> None:
        self._service = service
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="posture-embedding-index"
        )
        self._lock = threading.Lock()
        self._future: Future[dict[str, int]] | None = None
        self._job: dict[str, Any] = {
            "state": "idle",
            "started_at": None,
            "completed_at": None,
            "result": None,
            "error": None,
        }

    def start(self, batch_size: int) -> dict[str, Any]:
        with self._lock:
            if self._job["state"] == "running":
                raise EmbeddingIndexAlreadyRunningError(
                    "Ya hay una indexación de embeddings en curso."
                )
            self._job = {
                "state": "running",
                "started_at": datetime.now(timezone.utc).isoformat(),
                "completed_at": None,
                "result": None,
                "error": None,
            }
            self._future = self._executor.submit(
                self._service.index_pending, batch_size
            )
            self._future.add_done_callback(self._finish)
            return dict(self._job)

    def status(self) -> dict[str, Any]:
        with self._lock:
            job = dict(self._job)
        return {**self._service.status(), "job": job}

    def close(self) -> None:
        self._executor.shutdown(wait=True, cancel_futures=False)

    def _finish(self, future: Future[dict[str, int]]) -> None:
        try:
            result = future.result()
            state = "completed"
            error_message = None
        except Exception as error:
            LOGGER.exception("La indexación semántica no se pudo completar.")
            result = None
            state = "failed"
            error_message = str(error) or "Error de indexación."
        with self._lock:
            self._job.update(
                state=state,
                completed_at=datetime.now(timezone.utc).isoformat(),
                result=result,
                error=error_message,
            )
