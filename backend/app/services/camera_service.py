from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Iterator
from typing import Any

import cv2
import httpx
import numpy as np

from app.config import Settings


class CameraServiceError(Exception):
    """Error de comunicación o contenido recibido desde la cámara."""


class CameraUnavailableError(CameraServiceError):
    """La cámara no respondió correctamente."""


class InvalidCameraResponseError(CameraServiceError):
    """La cámara respondió con un contenido que no es válido."""


class CameraStateControlUnavailableError(CameraServiceError):
    """The firmware does not expose the state-control endpoint."""


class CameraService:
    def __init__(self, client: httpx.AsyncClient, settings: Settings) -> None:
        self._client = client
        self._settings = settings

    async def get_status(self) -> dict[str, Any]:
        try:
            response = await self._client.get(
                f"{self._settings.camera_base_url}/status",
                timeout=self._settings.camera_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPError as error:
            raise CameraUnavailableError(
                "No se pudo consultar el estado de la cámara."
            ) from error
        except ValueError as error:
            raise InvalidCameraResponseError(
                "La cámara devolvió un estado que no es JSON válido."
            ) from error

        if not isinstance(payload, dict):
            raise InvalidCameraResponseError(
                "La cámara devolvió un estado con formato inválido."
            )
        return payload

    async def set_operational_state(self, state: str) -> dict[str, Any]:
        try:
            response = await self._client.post(
                f"{self._settings.camera_base_url}/posture",
                json={"state": state},
                timeout=self._settings.camera_timeout_seconds,
            )
        except httpx.HTTPError as error:
            raise CameraUnavailableError(
                "No se pudo enviar el estado a la ESP32."
            ) from error

        if response.status_code in {404, 405}:
            raise CameraStateControlUnavailableError(
                "El firmware cargado no permite controlar los estados y LEDs "
                "desde el backend. Actualiza la ESP32 con el perfil de simulación."
            )
        try:
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPError as error:
            raise CameraUnavailableError(
                "La ESP32 rechazó la actualización del estado."
            ) from error
        except ValueError as error:
            raise InvalidCameraResponseError(
                "La ESP32 devolvió un estado que no es JSON válido."
            ) from error
        if not isinstance(payload, dict):
            raise InvalidCameraResponseError(
                "La ESP32 devolvió un estado con formato inválido."
            )
        return payload

    async def get_snapshot(self) -> bytes:
        try:
            async with self._client.stream(
                "GET",
                f"{self._settings.camera_base_url}/capture",
                timeout=self._settings.camera_timeout_seconds,
            ) as response:
                response.raise_for_status()
                content_type = response.headers.get("content-type", "").split(
                    ";", 1
                )[0]
                if content_type.strip().lower() != "image/jpeg":
                    raise InvalidCameraResponseError(
                        "La cámara no devolvió una imagen JPEG."
                    )

                content_length = response.headers.get("content-length")
                if content_length:
                    try:
                        declared_length = int(content_length)
                    except ValueError as error:
                        raise InvalidCameraResponseError(
                            "La cámara devolvió un tamaño de imagen inválido."
                        ) from error
                    if declared_length > self._settings.max_capture_bytes:
                        raise InvalidCameraResponseError(
                            "La imagen excede el tamaño máximo configurado."
                        )

                image_buffer = bytearray()
                async for chunk in response.aiter_bytes():
                    if (
                        len(image_buffer) + len(chunk)
                        > self._settings.max_capture_bytes
                    ):
                        raise InvalidCameraResponseError(
                            "La imagen excede el tamaño máximo configurado."
                        )
                    image_buffer.extend(chunk)
        except httpx.HTTPError as error:
            raise CameraUnavailableError(
                "No se pudo obtener una captura de la cámara."
            ) from error

        image_bytes = bytes(image_buffer)
        if not image_bytes.startswith(b"\xff\xd8") or not image_bytes.endswith(
            b"\xff\xd9"
        ):
            raise InvalidCameraResponseError(
                "La captura no contiene un archivo JPEG válido."
            )

        image = cv2.imdecode(
            np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR
        )
        if image is None:
            raise InvalidCameraResponseError(
                "OpenCV no pudo decodificar la captura JPEG."
            )
        return image_bytes

    def open_stream(self) -> cv2.VideoCapture:
        capture = cv2.VideoCapture(
            self._settings.stream_url,
            cv2.CAP_FFMPEG,
            [
                cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
                self._settings.stream_open_timeout_ms,
                cv2.CAP_PROP_READ_TIMEOUT_MSEC,
                self._settings.stream_read_timeout_ms,
            ],
        )
        if not capture.isOpened():
            capture.release()
            raise CameraUnavailableError(
                "No se pudo abrir el stream MJPEG de la cámara."
            )
        return capture

    async def iter_snapshot_frames(
        self, first_frame: bytes
    ) -> AsyncIterator[bytes]:
        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n"
            + f"Content-Length: {len(first_frame)}\r\n\r\n".encode("ascii")
            + first_frame
            + b"\r\n"
        )
        while True:
            await asyncio.sleep(0.5)
            try:
                image_bytes = await self.get_snapshot()
            except CameraServiceError:
                await asyncio.sleep(1.0)
                continue
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n"
                + f"Content-Length: {len(image_bytes)}\r\n\r\n".encode("ascii")
                + image_bytes
                + b"\r\n"
            )

    def iter_mjpeg_frames(self, capture: cv2.VideoCapture) -> Iterator[bytes]:
        reconnect_attempts = 3
        reconnect_delay_seconds = 1.0
        last_frame_at = time.monotonic()
        try:
            while True:
                has_frame, frame = capture.read()
                if not has_frame:
                    capture.release()
                    recovered_capture: cv2.VideoCapture | None = None
                    for attempt in range(reconnect_attempts):
                        time.sleep(reconnect_delay_seconds * (attempt + 1))
                        try:
                            recovered_capture = self.open_stream()
                            break
                        except CameraUnavailableError:
                            continue
                    if recovered_capture is None:
                        raise CameraUnavailableError(
                            "El stream de la cámara dejó de entregar fotogramas "
                            "después de varios intentos de reconexión."
                        )
                    capture = recovered_capture
                    last_frame_at = time.monotonic()
                    continue

                encoded, jpeg = cv2.imencode(".jpg", frame)
                if not encoded:
                    raise InvalidCameraResponseError(
                        "No se pudo codificar un fotograma JPEG."
                    )
                image_bytes = jpeg.tobytes()
                last_frame_at = time.monotonic()
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(image_bytes)}\r\n\r\n".encode("ascii")
                    + image_bytes
                    + b"\r\n"
                )
        finally:
            capture.release()
