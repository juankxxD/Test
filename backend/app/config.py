from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_POSE_MODEL_PATH = BACKEND_DIR / "models" / "pose_landmarker_lite.task"
DEFAULT_EVALUATION_STORAGE_DIR = BACKEND_DIR / "data" / "evaluations"
DEFAULT_DATASET_STORAGE_DIR = BACKEND_DIR / "data" / "posture_dataset_v1"
DEFAULT_EMBEDDING_MODEL_CACHE_DIR = (
    Path(
        os.getenv(
            "LOCALAPPDATA",
            str(Path.home() / "AppData" / "Local"),
        )
    )
    / "PostureAI"
    / "models"
    / "huggingface"
)


@dataclass(frozen=True, slots=True)
class Settings:
    camera_base_url: str = "http://posture-ai.local"
    camera_timeout_seconds: float = 5.0
    stream_open_timeout_ms: int = 5000
    stream_read_timeout_ms: int = 5000
    max_capture_bytes: int = 10_000_000
    pose_model_path: Path = DEFAULT_POSE_MODEL_PATH
    evaluation_storage_dir: Path = DEFAULT_EVALUATION_STORAGE_DIR
    dataset_storage_dir: Path = DEFAULT_DATASET_STORAGE_DIR
    database_url: str | None = None
    assistant_ollama_url: str = "http://127.0.0.1:11434"
    assistant_ollama_model: str = "qwen2.5:3b"
    assistant_ollama_timeout_seconds: float = 90.0
    embedding_model_cache_dir: Path = DEFAULT_EMBEDDING_MODEL_CACHE_DIR

    def __post_init__(self) -> None:
        parsed_url = urlsplit(self.camera_base_url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
            raise ValueError("POSTURE_AI_CAMERA_URL debe ser una URL HTTP o HTTPS válida.")
        if parsed_url.path not in {"", "/"} or parsed_url.query or parsed_url.fragment:
            raise ValueError("POSTURE_AI_CAMERA_URL solo debe contener el esquema, host y puerto.")
        if self.camera_timeout_seconds <= 0:
            raise ValueError("El timeout de la cámara debe ser mayor que cero.")
        if self.stream_open_timeout_ms <= 0 or self.stream_read_timeout_ms <= 0:
            raise ValueError("Los timeouts del video deben ser mayores que cero.")
        if self.max_capture_bytes <= 0:
            raise ValueError("El límite de captura debe ser mayor que cero.")

        ollama_url = urlsplit(self.assistant_ollama_url)
        hostname = ollama_url.hostname or ""
        try:
            is_loopback = hostname.lower() == "localhost" or ipaddress.ip_address(
                hostname
            ).is_loopback
        except ValueError:
            is_loopback = False
        if (
            ollama_url.scheme != "http"
            or not is_loopback
            or ollama_url.username
            or ollama_url.password
            or ollama_url.path not in {"", "/"}
            or ollama_url.query
            or ollama_url.fragment
        ):
            raise ValueError(
                "POSTURE_AI_OLLAMA_URL debe ser una URL HTTP local "
                "de loopback sin credenciales ni ruta."
            )
        if not self.assistant_ollama_model.strip():
            raise ValueError("POSTURE_AI_OLLAMA_MODEL no puede estar vacío.")
        if self.assistant_ollama_timeout_seconds <= 0:
            raise ValueError("El timeout de Ollama debe ser mayor que cero.")

        object.__setattr__(self, "camera_base_url", self.camera_base_url.rstrip("/"))
        object.__setattr__(self, "assistant_ollama_url", self.assistant_ollama_url.rstrip("/"))
        object.__setattr__(self, "assistant_ollama_model", self.assistant_ollama_model.strip())

    @classmethod
    def from_environment(cls) -> Settings:
        model_path = Path(
            os.getenv("POSTURE_AI_POSE_MODEL_PATH", str(DEFAULT_POSE_MODEL_PATH))
        )
        if not model_path.is_absolute():
            model_path = BACKEND_DIR / model_path
        storage_dir = Path(
            os.getenv(
                "POSTURE_AI_EVALUATIONS_DIR",
                str(DEFAULT_EVALUATION_STORAGE_DIR),
            )
        )
        if not storage_dir.is_absolute():
            storage_dir = BACKEND_DIR / storage_dir
        storage_dir = storage_dir.resolve()
        dataset_dir = Path(
            os.getenv(
                "POSTURE_AI_DATASET_DIR",
                str(DEFAULT_DATASET_STORAGE_DIR),
            )
        )
        if not dataset_dir.is_absolute():
            dataset_dir = BACKEND_DIR / dataset_dir
        dataset_dir = dataset_dir.resolve()
        embedding_model_cache_dir = Path(
            os.path.expandvars(
                os.getenv(
                    "POSTURE_AI_EMBEDDING_MODEL_CACHE_DIR",
                    str(DEFAULT_EMBEDDING_MODEL_CACHE_DIR),
                )
            )
        )
        if not embedding_model_cache_dir.is_absolute():
            embedding_model_cache_dir = BACKEND_DIR / embedding_model_cache_dir
        embedding_model_cache_dir = embedding_model_cache_dir.resolve()

        database_url = os.getenv("POSTURE_AI_DATABASE_URL")
        if database_url is None and os.getenv("POSTGRES_PASSWORD"):
            from urllib.parse import quote_plus

            user = quote_plus(os.getenv("POSTGRES_USER", "posture_ai"))
            password = quote_plus(os.environ["POSTGRES_PASSWORD"])
            database = quote_plus(os.getenv("POSTGRES_DB", "posture_ai"))
            port = os.getenv("POSTGRES_PORT", "54329")
            database_url = (
                f"postgresql+psycopg://{user}:{password}"
                f"@127.0.0.1:{port}/{database}"
            )

        return cls(
            camera_base_url=os.getenv(
                "POSTURE_AI_CAMERA_URL", "http://posture-ai.local"
            ),
            camera_timeout_seconds=float(
                os.getenv("POSTURE_AI_CAMERA_TIMEOUT_SECONDS", "5")
            ),
            stream_open_timeout_ms=int(
                os.getenv("POSTURE_AI_STREAM_OPEN_TIMEOUT_MS", "5000")
            ),
            stream_read_timeout_ms=int(
                os.getenv("POSTURE_AI_STREAM_READ_TIMEOUT_MS", "5000")
            ),
            max_capture_bytes=int(
                os.getenv("POSTURE_AI_MAX_CAPTURE_BYTES", "10000000")
            ),
            pose_model_path=model_path,
            evaluation_storage_dir=storage_dir,
            dataset_storage_dir=dataset_dir,
            embedding_model_cache_dir=embedding_model_cache_dir,
            database_url=database_url,
            assistant_ollama_url=os.getenv(
                "POSTURE_AI_OLLAMA_URL", "http://127.0.0.1:11434"
            ),
            assistant_ollama_model=os.getenv(
                "POSTURE_AI_OLLAMA_MODEL", "qwen2.5:3b"
            ),
            assistant_ollama_timeout_seconds=float(
                os.getenv("POSTURE_AI_OLLAMA_TIMEOUT_SECONDS", "90")
            ),
        )

    @property
    def stream_url(self) -> str:
        parsed_url = urlsplit(self.camera_base_url)
        hostname = parsed_url.hostname or ""
        if ":" in hostname:
            hostname = f"[{hostname}]"
        return f"{parsed_url.scheme}://{hostname}:81/stream"
