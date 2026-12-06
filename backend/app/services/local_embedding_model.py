from __future__ import annotations

import threading
import unicodedata
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from app.config import DEFAULT_EMBEDDING_MODEL_CACHE_DIR

EMBEDDING_MODEL_NAME = "intfloat/multilingual-e5-small"
EMBEDDING_MODEL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
EMBEDDING_DIMENSION = 384


class EmbeddingModelUnavailableError(Exception):
    """The pinned embedding model is missing or cannot be loaded locally."""


class LocalMultilingualE5:
    def __init__(
        self,
        model_loader: Callable[[], Any] | None = None,
        model_cache_dir: Path = DEFAULT_EMBEDDING_MODEL_CACHE_DIR,
    ) -> None:
        self._model_loader = model_loader or self._load_local_model
        self._model_cache_dir = model_cache_dir
        self._model: Any | None = None
        self._model_lock = threading.Lock()
        self._inference_lock = threading.Lock()

    def encode_documents(
        self, documents: Sequence[str], batch_size: int = 32
    ) -> list[list[float]]:
        return self._encode(
            [f"passage: {self._normalize(text)}" for text in documents],
            batch_size,
        )

    def encode_query(self, query: str) -> list[float]:
        vectors = self._encode([f"query: {self._normalize(query)}"], batch_size=1)
        return vectors[0]

    def _encode(
        self, prefixed_texts: list[str], batch_size: int
    ) -> list[list[float]]:
        if not prefixed_texts:
            return []
        model = self._get_model()
        with self._inference_lock:
            encoded = model.encode(
                prefixed_texts,
                batch_size=batch_size,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
        vectors = np.asarray(encoded, dtype=np.float32)
        if vectors.shape != (len(prefixed_texts), EMBEDDING_DIMENSION):
            raise EmbeddingModelUnavailableError(
                "El modelo de embeddings no devolvió vectores de 384 dimensiones."
            )
        if not np.isfinite(vectors).all():
            raise EmbeddingModelUnavailableError(
                "El modelo de embeddings devolvió valores no finitos."
            )
        return vectors.tolist()

    def _get_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._model_lock:
            if self._model is None:
                try:
                    self._model = self._model_loader()
                except EmbeddingModelUnavailableError:
                    raise
                except (ImportError, OSError, RuntimeError, ValueError) as error:
                    raise EmbeddingModelUnavailableError(
                        "No se pudo cargar localmente el modelo multilingual-e5-small. "
                        "Descárgalo una vez siguiendo las instrucciones del README."
                    ) from error
        dimension = self._model.get_sentence_embedding_dimension()
        if dimension != EMBEDDING_DIMENSION:
            raise EmbeddingModelUnavailableError(
                f"El modelo configurado genera {dimension} dimensiones; "
                f"se requieren {EMBEDDING_DIMENSION}."
            )
        return self._model

    def _load_local_model(self) -> Any:
        try:
            from huggingface_hub import snapshot_download
            from huggingface_hub.errors import (
                HfHubHTTPError,
                LocalEntryNotFoundError,
            )
            from sentence_transformers import SentenceTransformer
        except ImportError as error:
            raise EmbeddingModelUnavailableError(
                "Instala las dependencias de sentence-transformers y huggingface-hub."
            ) from error

        try:
            model_path = snapshot_download(
                repo_id=EMBEDDING_MODEL_NAME,
                revision=EMBEDDING_MODEL_REVISION,
                cache_dir=str(self._model_cache_dir),
                local_files_only=True,
            )
        except (HfHubHTTPError, LocalEntryNotFoundError, OSError) as error:
            raise EmbeddingModelUnavailableError(
                "El modelo multilingual-e5-small no está en la caché local. "
                "Descárgalo siguiendo las instrucciones del README."
            ) from error
        return SentenceTransformer(
            model_path,
            device="cpu",
            local_files_only=True,
        )

    @staticmethod
    def _normalize(text: str) -> str:
        return " ".join(unicodedata.normalize("NFKC", text).split())
