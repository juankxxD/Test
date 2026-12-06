from __future__ import annotations

import asyncio
import hashlib
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote
from uuid import UUID

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings
from app.db.store import (
    AssistantConversationNotFoundError,
    AssistantEvaluationNotFoundError,
    AssistantSubjectMismatchError,
    EvaluationPersistenceError,
    EvaluationPhotoVersionMismatchError,
    EvaluationStore,
    SubjectNotFoundError,
)
from app.services.camera_service import (
    CameraService,
    CameraServiceError,
    CameraUnavailableError,
    InvalidCameraResponseError,
    CameraStateControlUnavailableError,
    CameraStateControlUnavailableError,
)
from app.services.dataset_export_service import (
    DatasetExportService,
    DatasetExportStorageError,
    DatasetExportValidationError,
    DatasetSessionConflictError,
    DatasetSessionNotFoundError,
)
from app.services.evaluation_service import (
    EvaluationConflictError,
    EvaluationNotFoundError,
    EvaluationService,
    EvaluationStorageError,
    InvalidEvaluationViewError,
    VIEWS,
)
from app.services.evaluation_comparison_service import (
    EvaluationComparisonService,
    EvaluationNotFoundForComparisonError,
    EvaluationSubjectMismatchError,
)
from app.services.local_embedding_model import EmbeddingModelUnavailableError
from app.services.ollama_local_provider import (
    AssistantGenerationError,
    AssistantModelTimeoutError,
    AssistantModelUnavailableError,
    OllamaLocalProvider,
)
from app.services.posture_assistant_service import (
    AssistantResponseValidationError,
    PostureAssistantService,
)
from app.services.semantic_search_service import (
    EmbeddingIndexAlreadyRunningError,
    EmbeddingIndexManager,
    SemanticSearchService,
)
from app.services.geometric_posture_evaluation_service import (
    GeometricPostureEvaluationService,
)
from app.services.posture_observation_service import PostureObservationService
from app.services.pose_service import (
    InvalidPoseImageError,
    POSE_CONNECTIONS,
    POSE_LANDMARK_NAMES,
    PoseModelUnavailableError,
    PoseService,
    PoseServiceError,
)

INDEX_HTML = """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Posture AI | Cámara</title>
  <style>
    body { margin: 0; padding: 24px; background: #0b1020; color: #fff;
           font: 16px Arial, sans-serif; }
    main { max-width: 1000px; margin: auto; }
    img { display: block; width: 100%; background: #000; border-radius: 12px; }
    a { color: #93c5fd; }
    #status { color: #cbd5e1; }
    #pose-status { color: #a7f3d0; }
    .preview { position: relative; }
    #pose-overlay { position: absolute; inset: 0; width: 100%; height: 100%;
                    pointer-events: none; }
    section { margin-top: 24px; padding: 18px; background: #151d32;
              border-radius: 12px; }
    button { padding: 10px 16px; margin: 4px; border: 0; border-radius: 8px;
             cursor: pointer; font-size: 15px; }
    button:disabled { cursor: not-allowed; opacity: .5; }
    #capture-status { color: #cbd5e1; }
    .evaluation-report { margin-top: 20px; }
    .evaluation-state { display: inline-block; padding: 5px 9px;
                        border-radius: 999px; font-size: 13px; font-weight: bold; }
    .state-ready { background: #14532d; color: #bbf7d0; }
    .state-needs-review { background: #713f12; color: #fef08a; }
    .state-not-assessable { background: #7f1d1d; color: #fecaca; }
    .state-unknown { background: #334155; color: #e2e8f0; }
    .evaluation-photos, .evaluation-view-results {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
      gap: 12px; margin-top: 12px;
    }
    .evaluation-photo, .evaluation-view {
      min-width: 0; padding: 12px; background: #0b1020;
      border: 1px solid #26334d; border-radius: 10px;
    }
    .evaluation-photo img { width: 100%; max-height: 300px; object-fit: contain;
                            border-radius: 8px; background: #000; }
    .pose-viewer-controls { display: flex; flex-wrap: wrap; gap: 8px;
                            align-items: center; margin: 12px 0; }
    .pose-viewer-viewport { position: relative; width: 100%; height: min(70vh, 700px);
                            overflow: hidden; display: grid; place-items: center;
                            background: #000; border-radius: 8px;
                            touch-action: none; }
    .pose-viewer-stage { position: relative; flex: none; transform-origin: center;
                         user-select: none; }
    .pose-viewer-stage img { display: block; width: 100%; height: 100%;
                             object-fit: fill; border-radius: 0; }
    .pose-viewer-stage svg { position: absolute; inset: 0; width: 100%;
                             height: 100%; overflow: visible; }
    .pose-connection { stroke: #34d399; stroke-width: 2; vector-effect: non-scaling-stroke; }
    .pose-landmark { fill: #facc15; stroke: #0b1020; stroke-width: 1.5;
                     vector-effect: non-scaling-stroke; cursor: pointer; }
    .pose-landmark.selected { fill: #fb7185; }
    .landmark-info { min-height: 2em; color: #cbd5e1; }
    .evaluation-photo h4, .evaluation-view h4 { margin: 0 0 8px; }
    .evaluation-metric { margin-top: 10px; padding-top: 10px;
                         border-top: 1px solid #26334d; }
    .evaluation-metric p, .evaluation-view p { margin: 6px 0; color: #cbd5e1; }
    .evaluation-meta { color: #cbd5e1; }
    .history-row { display: flex; flex-wrap: wrap; align-items: center;
                   gap: 8px; padding: 10px 0;
                   border-bottom: 1px solid #26334d; }
    .comparison-metric { margin: 10px 0; padding: 12px;
                         background: #0b1020; border-radius: 8px; }
    .comparison-meta { color: #cbd5e1; }
    .evolution-chart { display: block; width: 100%; max-width: 700px;
                       height: 240px; background: #0b1020;
                       border-radius: 8px; }
    .semantic-result { margin: 10px 0; padding: 12px;
                       background: #0b1020; border-radius: 8px; }
    .assistant-message { margin: 10px 0; padding: 12px;
                         background: #0b1020; border-radius: 8px; }
    .assistant-user { border-left: 3px solid #60a5fa; }
    .assistant-answer { border-left: 3px solid #34d399; }
    .assistant-references { margin-top: 8px; color: #cbd5e1; font-size: 14px; }
    .observation-views { display: grid;
                         grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
                         gap: 12px; margin-top: 12px; }
    .observation-view { min-width: 0; padding: 12px; background: #0b1020;
                        border: 1px solid #26334d; border-radius: 10px; }
    .observation-item { margin-top: 10px; padding: 10px;
                        border-left: 3px solid #64748b;
                        background: #151e32; border-radius: 6px; }
    .severity-info { border-left-color: #38bdf8; }
    .severity-attention { border-left-color: #facc15; }
    .severity-review { border-left-color: #fb7185; }
    .severity-unknown { border-left-color: #94a3b8; }
    .observation-item h6 { margin: 0 0 6px; font-size: 14px; }
    .observation-item p { margin: 0; color: #cbd5e1; line-height: 1.45; }
  </style>
</head>
<body>
  <main>
    <h1>Posture AI</h1>
    <p id="status">Consultando la cámara…</p>
    <p id="led-status">LED RGB: consultando…</p>
    <div class="preview">
      <img id="camera-video" src="/api/camera/stream" alt="Video en vivo de la ESP32">
      <canvas id="pose-overlay" aria-hidden="true"></canvas>
    </div>
    <p id="pose-status">Esperando detección de landmarks…</p>
    <p><a href="/api/camera/capture" target="_blank">Abrir snapshot JPEG</a></p>
    <section aria-labelledby="evaluation-title">
      <h2 id="evaluation-title">Evaluación de pie</h2>
      <p>Las cuatro fotos se guardarán localmente hasta que elimines esta evaluación.</p>
      <label for="evaluation-subject-code">Código pseudónimo existente (opcional):</label>
      <select id="evaluation-subject-code">
        <option value="">Crear un código nuevo</option>
      </select>
      <p>El LED RGB indica el estado de la placa; no es un flash para iluminar la escena.</p>
      <p>Pulsa “Iniciar evaluación” una vez y luego colócate frente a la cámara. Cada vista se capturará automáticamente cuando la persona esté visible, el encuadre sea suficiente, la pose permanezca estable y la orientación estimada coincida con la vista solicitada. Sigue la guía si la cámara indica otra orientación. Esta comprobación no evalúa la postura.</p>
      <button id="start-evaluation">Iniciar evaluación</button>
      <p id="capture-status">Todavía no hay una evaluación activa.</p>
      <p id="capture-guidance"></p>
      <p id="capture-sound-status" aria-live="polite">El aviso sonoro se habilita al iniciar una evaluación.</p>
      <button id="capture-view" disabled>Capturar manualmente</button>
      <button id="delete-evaluation" hidden>Eliminar evaluación y fotos</button>
      <div id="evaluation-report" class="evaluation-report" hidden aria-live="polite">
        <h3>Resultados geométricos orientativos</h3>
        <p id="evaluation-disclaimer" class="evaluation-meta"></p>
        <p id="capture-completion" class="evaluation-meta"></p>
        <p id="posture-evaluation-availability" class="evaluation-meta"></p>
        <p id="historical-evaluation-meta" class="evaluation-meta"></p>
        <p id="posture-evaluation-state"></p>
        <ul id="evaluation-summary"></ul>
        <h4>Fotografías capturadas</h4>
        <div id="evaluation-photos" class="evaluation-photos"></div>
        <section id="historical-pose-viewer" aria-labelledby="historical-pose-title">
          <h4 id="historical-pose-title">Visor histórico de landmarks</h4>
          <p id="pose-viewer-status" class="evaluation-meta" aria-live="polite"></p>
          <div class="pose-viewer-controls">
            <label for="pose-view-select">Perspectiva:</label>
            <select id="pose-view-select">
              <option value="front">Frontal</option>
              <option value="left">Perfil izquierdo</option>
              <option value="back">Espalda</option>
              <option value="right">Perfil derecho</option>
            </select>
            <button id="pose-overlay-toggle" type="button" disabled>
              Mostrar landmarks
            </button>
            <button id="pose-zoom-in" type="button" disabled>Acercar</button>
            <button id="pose-zoom-out" type="button" disabled>Alejar</button>
            <button id="pose-zoom-reset" type="button" disabled>Restablecer zoom</button>
          </div>
          <div id="pose-viewer-viewport" class="pose-viewer-viewport">
            <div id="pose-viewer-stage" class="pose-viewer-stage" hidden>
              <img id="pose-viewer-image" alt="">
              <svg id="pose-viewer-overlay" aria-label="Landmarks de MediaPipe Pose"></svg>
            </div>
          </div>
          <p id="pose-landmark-info" class="landmark-info">
            Selecciona una perspectiva para consultar sus landmarks.
          </p>
        </section>
        <section id="posture-observations" aria-labelledby="posture-observations-title">
          <h4 id="posture-observations-title">Análisis postural y observaciones</h4>
          <p id="observation-disclaimer" class="evaluation-meta">Este análisis utiliza mediciones geométricas y reglas heurísticas experimentales. Sus resultados son orientativos y no constituyen un diagnóstico médico.</p>
          <p id="observation-summary" class="evaluation-meta"></p>
          <p id="observation-status"></p>
          <h5>Mediciones que requieren atención</h5>
          <ul id="observed-aspects"></ul>
          <h5>Perspectivas que requieren revisión</h5>
          <ul id="views-requiring-review"></ul>
          <h5>Detalle por perspectiva</h5>
          <div id="observation-views" class="observation-views"></div>
        </section>
        <h4>Métricas por vista</h4>
        <div id="evaluation-view-results" class="evaluation-view-results"></div>
      </div>
      <h3>Evaluaciones guardadas</h3>
      <div id="saved-evaluations">Cargando evaluaciones…</div>
      <button id="load-more-evaluations" type="button" hidden>Cargar más</button>
      <section aria-labelledby="historical-comparison-title">
        <h3 id="historical-comparison-title">Comparación histórica</h3>
        <p>Selecciona dos evaluaciones vigentes del mismo sujeto.</p>
        <label for="comparison-older">Evaluación anterior:</label>
        <select id="comparison-older"></select>
        <label for="comparison-newer">Evaluación posterior:</label>
        <select id="comparison-newer"></select>
        <button id="compare-evaluations" type="button">Comparar</button>
        <p id="comparison-status" aria-live="polite"></p>
        <div id="comparison-results"></div>
        <div id="metric-evolution"></div>
      </section>
      <section aria-labelledby="semantic-search-title">
        <h3 id="semantic-search-title">Búsqueda semántica de observaciones</h3>
        <p>La similitud textual no representa similitud clínica ni un diagnóstico.</p>
        <button id="generate-embeddings" type="button">Indexar observaciones pendientes</button>
        <button id="refresh-embedding-status" type="button">Actualizar estado</button>
        <p id="embedding-index-status" aria-live="polite">Consultando estado de indexación…</p>
        <label for="semantic-subject-code">Código pseudónimo:</label>
        <select id="semantic-subject-code">
          <option value="">Selecciona un sujeto</option>
        </select>
        <label for="semantic-query">Texto de búsqueda:</label>
        <input id="semantic-query" type="search" maxlength="500"
               placeholder="Describe una observación que quieras encontrar">
        <label for="semantic-view">Perspectiva:</label>
        <select id="semantic-view">
          <option value="">Todas</option>
          <option value="front">Frontal</option>
          <option value="left">Perfil izquierdo</option>
          <option value="back">Espalda</option>
          <option value="right">Perfil derecho</option>
        </select>
        <label for="semantic-content-type">Tipo de contenido:</label>
        <select id="semantic-content-type">
          <option value="">Todos</option>
          <option value="observation">Observaciones</option>
          <option value="summary">Resúmenes</option>
        </select>
        <button id="search-observations" type="button">Buscar observaciones</button>
        <p id="semantic-search-status" aria-live="polite"></p>
        <div id="semantic-search-results"></div>
      </section>
      <section aria-labelledby="assistant-title">
        <h3 id="assistant-title">Asistente local</h3>
        <p id="assistant-model-status" aria-live="polite">Consultando Ollama local…</p>
        <p class="evaluation-meta">El código pseudónimo limita las consultas, pero no es autenticación. No incluyas nombres ni datos de contacto. No expongas esta aplicación a una red; el asistente no diagnostica ni recomienda tratamientos.</p>
        <label for="assistant-subject-code">Sujeto seleccionado:</label>
        <select id="assistant-subject-code">
          <option value="">Selecciona un sujeto</option>
        </select>
        <label for="assistant-evaluation-id">Evaluación de contexto (opcional):</label>
        <select id="assistant-evaluation-id">
          <option value="">Últimas evaluaciones / contexto semántico</option>
        </select>
        <button id="assistant-new-conversation" type="button">Nueva conversación</button>
        <label for="assistant-question">Pregunta:</label>
        <textarea id="assistant-question" rows="3" maxlength="2000"
                  placeholder="Pregunta sobre observaciones, métricas o evolución"></textarea>
        <button id="assistant-send" type="button">Enviar</button>
        <p id="assistant-chat-status" aria-live="polite"></p>
        <div id="assistant-transcript" aria-live="polite"></div>
        <h4>Conversaciones guardadas</h4>
        <div id="assistant-conversations"></div>
      </section>
    </section>
  </main>
  <script>
    async function updateStatus() {
      const label = document.getElementById("status");
      const ledLabel = document.getElementById("led-status");
      try {
        const response = await fetch("/api/camera/status", { cache: "no-store" });
        if (!response.ok) throw new Error("HTTP " + response.status);
        const data = await response.json();
        label.textContent = data.cameraReady
          ? "ESP32-S3 conectada · Estado: " + data.state
          : "La cámara no está lista.";
        ledLabel.textContent = data.led
          ? "LED RGB: " + data.led.name + " (" + data.led.color + ")"
          : "LED RGB: estado no disponible.";
      } catch (error) {
        label.textContent = "No se pudo consultar la cámara: " + error.message;
        ledLabel.textContent = "LED RGB: no se pudo consultar.";
      }
    }
    updateStatus();
    setInterval(updateStatus, 5000);

    const video = document.getElementById("camera-video");
    const canvas = document.getElementById("pose-overlay");
    const poseLabel = document.getElementById("pose-status");
    let poseRequestInFlight = false;
    let latestPose = null;
    let activeEvaluation = null;
    let readySampleCount = 0;
    let previousReadyPoints = null;
    let trackedView = null;
    let captureInFlight = false;
    let lastDeviceState = null;
    const REQUIRED_STABLE_SAMPLES = 3;
    const STABLE_MOVEMENT_THRESHOLD = 0.03;
    const STABILITY_LANDMARK_IDS = [11, 12, 23, 24, 25, 26, 27, 28];
    const ORIENTATION_LABELS = {
      front: "frontal",
      left: "perfil izquierdo",
      back: "espalda",
      right: "perfil derecho",
      unknown: "no reconocida"
    };
    const EVALUATION_VIEW_LABELS = {
      front: "Frontal",
      left: "Perfil izquierdo",
      back: "Espalda",
      right: "Perfil derecho"
    };
    const EVALUATION_STATUS_LABELS = {
      ready: "Evaluable",
      needs_review: "Requiere revisión",
      not_assessable: "No evaluable"
    };
    const METRIC_STATUS_LABELS = {
      within_threshold: "Dentro del umbral heurístico",
      exceeds_threshold: "Requiere revisión",
      measured: "Medida orientativa, sin umbral",
      not_assessable: "No evaluable"
    };
    const METRIC_UNIT_LABELS = {
      degrees: "°",
      degrees_from_vertical: "° desde la vertical",
      torso_height_ratio: "proporción de la altura del torso",
      body_height_ratio: "proporción de la altura visible"
    };
    const OBSERVATION_SEVERITY_LABELS = {
      info: "Información",
      attention: "Atención",
      review: "Revisión"
    };
    const VIEW_ORDER = ["front", "left", "back", "right"];

    function drawPose(data) {
      const ratio = window.devicePixelRatio || 1;
      const width = video.clientWidth;
      const height = video.clientHeight;
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
      const context = canvas.getContext("2d");
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.clearRect(0, 0, width, height);
      if (!data || !data.pose_detected) return;

      const points = new Map(data.landmarks.map(point => [point.id, point]));
      context.strokeStyle = "#34d399";
      context.lineWidth = 3;
      for (const [startId, endId] of data.connections) {
        const start = points.get(startId);
        const end = points.get(endId);
        if (!start || !end) continue;
        context.beginPath();
        context.moveTo(start.x * width, start.y * height);
        context.lineTo(end.x * width, end.y * height);
        context.stroke();
      }
      context.fillStyle = "#facc15";
      for (const point of data.landmarks) {
        context.beginPath();
        context.arc(point.x * width, point.y * height, 3, 0, 2 * Math.PI);
        context.fill();
      }
    }

    async function updatePose() {
      if (poseRequestInFlight) return;
      poseRequestInFlight = true;
      try {
        const response = await fetch("/api/camera/pose", { cache: "no-store" });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
        latestPose = data;
        drawPose(data);
        if (activeEvaluation && activeEvaluation.status !== "completed") {
          await checkCaptureReadiness(data);
        } else {
          poseLabel.textContent = data.pose_detected
            ? "Landmarks detectados · orientación: " +
              (ORIENTATION_LABELS[data.orientation] || "no reconocida") +
              " · sin evaluación postural"
            : "No se detectó una pose en la captura.";
        }
      } catch (error) {
        poseLabel.textContent = "Detección no disponible: " + error.message;
      } finally {
        poseRequestInFlight = false;
      }
    }

    video.addEventListener("load", () => drawPose(latestPose));
    window.addEventListener("resize", () => drawPose(latestPose));
    const startButton = document.getElementById("start-evaluation");
    const captureButton = document.getElementById("capture-view");
    const deleteButton = document.getElementById("delete-evaluation");
    const captureStatus = document.getElementById("capture-status");
    const captureGuidance = document.getElementById("capture-guidance");
    const captureSoundStatus = document.getElementById("capture-sound-status");
    const savedEvaluations = document.getElementById("saved-evaluations");
    const loadMoreEvaluations = document.getElementById("load-more-evaluations");
    const evaluationSubjectCode = document.getElementById("evaluation-subject-code");
    const comparisonOlder = document.getElementById("comparison-older");
    const comparisonNewer = document.getElementById("comparison-newer");
    const comparisonStatus = document.getElementById("comparison-status");
    const comparisonResults = document.getElementById("comparison-results");
    const metricEvolution = document.getElementById("metric-evolution");
    const semanticSubjectCode = document.getElementById("semantic-subject-code");
    const semanticQuery = document.getElementById("semantic-query");
    const semanticView = document.getElementById("semantic-view");
    const semanticContentType = document.getElementById("semantic-content-type");
    const semanticSearchStatus = document.getElementById("semantic-search-status");
    const semanticSearchResults = document.getElementById("semantic-search-results");
    const assistantSubjectCode = document.getElementById("assistant-subject-code");
    const assistantEvaluationId = document.getElementById("assistant-evaluation-id");
    const assistantQuestion = document.getElementById("assistant-question");
    const assistantChatStatus = document.getElementById("assistant-chat-status");
    const assistantTranscript = document.getElementById("assistant-transcript");
    const assistantConversations = document.getElementById("assistant-conversations");
    let activeAssistantConversationId = null;
    const assistantEvaluations = new Map();
    const embeddingIndexStatus = document.getElementById("embedding-index-status");
    const ledStatus = document.getElementById("led-status");
    const evaluationReport = document.getElementById("evaluation-report");
    const poseViewerStatus = document.getElementById("pose-viewer-status");
    const poseViewSelect = document.getElementById("pose-view-select");
    const poseViewerViewport = document.getElementById("pose-viewer-viewport");
    const poseViewerStage = document.getElementById("pose-viewer-stage");
    const poseViewerImage = document.getElementById("pose-viewer-image");
    const poseViewerOverlay = document.getElementById("pose-viewer-overlay");
    const poseLandmarkInfo = document.getElementById("pose-landmark-info");
    const poseOverlayToggle = document.getElementById("pose-overlay-toggle");
    const poseZoomIn = document.getElementById("pose-zoom-in");
    const poseZoomOut = document.getElementById("pose-zoom-out");
    const poseZoomReset = document.getElementById("pose-zoom-reset");
    let captureAudioContext = null;
    const comparisonEvaluations = new Map();
    let embeddingStatusTimer = null;
    let historicalPosePhotos = new Map();
    let poseOverlayEnabled = false;
    let poseZoom = 1;
    let posePanX = 0;
    let posePanY = 0;
    let posePointerOrigin = null;

    async function enableCaptureSound() {
      const AudioContextConstructor = window.AudioContext;
      if (!AudioContextConstructor) {
        captureSoundStatus.textContent =
          "El navegador no admite el aviso sonoro; las fotos seguirán capturándose.";
        return false;
      }

      try {
        if (!captureAudioContext) {
          captureAudioContext = new AudioContextConstructor();
        }
        await captureAudioContext.resume();
        const enabled = captureAudioContext.state === "running";
        captureSoundStatus.textContent = enabled
          ? "Aviso sonoro activado para cada foto guardada."
          : "No se pudo activar el aviso sonoro; las fotos seguirán capturándose.";
        return enabled;
      } catch (error) {
        captureSoundStatus.textContent =
          "No se pudo activar el aviso sonoro: " + error.message;
        return false;
      }
    }

    function playCaptureSound() {
      if (!captureAudioContext || captureAudioContext.state !== "running") return;

      try {
        const now = captureAudioContext.currentTime;
        const oscillator = captureAudioContext.createOscillator();
        const gain = captureAudioContext.createGain();
        oscillator.type = "sine";
        oscillator.frequency.setValueAtTime(880, now);
        gain.gain.setValueAtTime(0.0001, now);
        gain.gain.exponentialRampToValueAtTime(0.12, now + 0.015);
        gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.18);
        oscillator.connect(gain);
        gain.connect(captureAudioContext.destination);
        oscillator.start(now);
        oscillator.stop(now + 0.19);
      } catch (error) {
        captureSoundStatus.textContent =
          "No se pudo reproducir el aviso sonoro: " + error.message;
      }
    }

    async function setDeviceState(state) {
      if (lastDeviceState === state) return;
      lastDeviceState = state;
      try {
        const data = await requestJson("/api/camera/state", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ state })
        });
        if (data.led) {
          ledStatus.textContent = "LED RGB: " + data.led.name +
            " (" + data.led.color + ")";
        }
      } catch (error) {
        lastDeviceState = null;
        ledStatus.textContent = "No se pudo actualizar el LED: " + error.message;
      }
    }

    function resetReadiness(view) {
      readySampleCount = 0;
      previousReadyPoints = null;
      trackedView = view;
    }

    function hasStablePose(data) {
      const points = new Map(data.landmarks.map(point => [point.id, point]));
      const current = new Map(
        STABILITY_LANDMARK_IDS.map(id => [id, points.get(id)])
      );
      if ([...current.values()].some(point => !point)) {
        previousReadyPoints = current;
        return false;
      }

      let isStable = true;
      if (previousReadyPoints) {
        for (const id of STABILITY_LANDMARK_IDS) {
          const point = current.get(id);
          const previous = previousReadyPoints.get(id);
          if (Math.max(
            Math.abs(point.x - previous.x),
            Math.abs(point.y - previous.y)
          ) > STABLE_MOVEMENT_THRESHOLD) {
            isStable = false;
            break;
          }
        }
      }
      previousReadyPoints = current;
      return isStable;
    }

    async function checkCaptureReadiness(data) {
      if (trackedView !== activeEvaluation.next_view) {
        resetReadiness(activeEvaluation.next_view);
      }
      const readiness = data.readiness;
      if (!readiness || !readiness.ready) {
        resetReadiness(activeEvaluation.next_view);
        captureStatus.textContent = readiness
          ? readiness.message
          : "No se pudo comprobar el encuadre.";
        if (readiness && readiness.state) await setDeviceState(readiness.state);
        return;
      }

      const expectedOrientation = activeEvaluation.next_view;
      if (data.orientation !== expectedOrientation) {
        resetReadiness(expectedOrientation);
        const detectedOrientation =
          ORIENTATION_LABELS[data.orientation] || "no reconocida";
        captureStatus.textContent = data.orientation === "unknown"
          ? "No se pudo reconocer la orientación. Gira hasta mostrar " +
            ORIENTATION_LABELS[expectedOrientation] + "."
          : "Se detecta posición " + detectedOrientation +
            "; se necesita " + ORIENTATION_LABELS[expectedOrientation] + ".";
        await setDeviceState("processing");
        return;
      }

      readySampleCount = hasStablePose(data)
        ? readySampleCount + 1
        : 1;
      await setDeviceState("processing");
      captureStatus.textContent = "Encuadre completo · mantente quieto (" +
        readySampleCount + "/" + REQUIRED_STABLE_SAMPLES + ").";
      if (readySampleCount >= REQUIRED_STABLE_SAMPLES) {
        await captureCurrentView(true);
      }
    }

    function showEvaluation(data) {
      if (trackedView !== data.next_view) resetReadiness(data.next_view);
      activeEvaluation = data;
      startButton.disabled = true;
      deleteButton.hidden = false;
      renderEvaluationReport(data);
      if (data.status === "completed") {
        captureStatus.textContent = data.capture_session_complete === true
          ? "Las cuatro fotografías están disponibles."
          : "El registro tiene cuatro vistas, pero no están disponibles todas las fotografías.";
        captureGuidance.textContent = data.capture_session_complete === true
          ? "La disponibilidad del informe geométrico se muestra por separado."
          : "No se puede confirmar la sesión fotográfica completa.";
        captureButton.disabled = true;
        return;
      }
      const completed = Object.keys(data.captures).length;
      captureStatus.textContent = "Vista " + (completed + 1) + " de 4 · " + data.next_view;
      captureGuidance.textContent = data.guidance;
      captureButton.disabled = captureInFlight;
    }

    function stateClass(status) {
      if (status === "ready") return "state-ready";
      if (status === "needs_review") return "state-needs-review";
      if (status === "not_assessable") return "state-not-assessable";
      return "state-unknown";
    }

    function addStateBadge(parent, status, labels) {
      const badge = document.createElement("span");
      badge.className = "evaluation-state " + stateClass(status);
      badge.textContent = labels[status] || "Estado no reconocido";
      parent.append(badge);
      return badge;
    }

    function observationSeverityClass(severity) {
      if (severity === "info") return "severity-info";
      if (severity === "attention") return "severity-attention";
      if (severity === "review") return "severity-review";
      return "severity-unknown";
    }

    function renderPostureObservations(data) {
      const disclaimer = document.getElementById("observation-disclaimer");
      disclaimer.textContent = data && data.disclaimer
        ? data.disclaimer
        : "Este análisis utiliza mediciones geométricas y reglas heurísticas " +
          "experimentales. Sus resultados son orientativos y no constituyen " +
          "un diagnóstico médico.";
      document.getElementById("observation-summary").textContent =
        data && data.summary
          ? data.summary
          : "No hay un resumen de observaciones disponible.";

      const status = data && data.status;
      const statusElement = document.getElementById("observation-status");
      statusElement.replaceChildren();
      statusElement.append("Estado general: ");
      addStateBadge(statusElement, status, EVALUATION_STATUS_LABELS);

      const aspects = document.getElementById("observed-aspects");
      aspects.replaceChildren();
      const observedAspects = data && Array.isArray(data.aspects_observed)
        ? data.aspects_observed
        : [];
      if (observedAspects.length === 0) {
        const emptyAspect = document.createElement("li");
        emptyAspect.textContent = status === "ready"
          ? "No se identificaron métricas que superen los umbrales heurísticos."
          : "No hay aspectos concluyentes con la información disponible.";
        aspects.append(emptyAspect);
      } else {
        for (const aspect of observedAspects) {
          const item = document.createElement("li");
          item.textContent = String(aspect);
          aspects.append(item);
        }
      }

      const reviewViews = document.getElementById("views-requiring-review");
      reviewViews.replaceChildren();
      const viewsRequiringReview =
        data && Array.isArray(data.views_requiring_review)
          ? data.views_requiring_review
          : [];
      if (viewsRequiringReview.length === 0) {
        const emptyReview = document.createElement("li");
        emptyReview.textContent = status === "ready"
          ? "Ninguna perspectiva evaluable requiere revisión."
          : "El informe no identifica perspectivas que requieran revisión.";
        reviewViews.append(emptyReview);
      } else {
        for (const viewLabel of viewsRequiringReview) {
          const item = document.createElement("li");
          item.textContent = String(viewLabel);
          reviewViews.append(item);
        }
      }

      const viewContainer = document.getElementById("observation-views");
      viewContainer.replaceChildren();
      const views = data && data.views && typeof data.views === "object"
        ? data.views
        : {};
      for (const view of VIEW_ORDER) {
        const viewData = views[view] || {};
        const card = document.createElement("div");
        card.className = "observation-view";
        const heading = document.createElement("h5");
        heading.textContent = viewData.label ||
          EVALUATION_VIEW_LABELS[view];
        card.append(heading);
        addStateBadge(
          card,
          viewData.status,
          EVALUATION_STATUS_LABELS
        );

        const observations = Array.isArray(viewData.observations)
          ? viewData.observations
          : [];
        if (observations.length === 0) {
          const emptyView = document.createElement("p");
          emptyView.textContent =
            "No hay observaciones disponibles para esta perspectiva.";
          card.append(emptyView);
        }
        for (const observation of observations) {
          const item = document.createElement("div");
          const severity = observationSeverityClass(observation.severity);
          item.className = "observation-item " + severity;
          const title = document.createElement("h6");
          title.textContent = observation.title || "Observación";
          const description = document.createElement("p");
          description.textContent = observation.description ||
            "No se proporcionó una explicación.";
          item.append(title, description);
          card.append(item);
        }
        viewContainer.append(card);
      }
    }

    function updatePoseViewerTransform() {
      poseViewerStage.style.transform =
        "translate(" + posePanX + "px, " + posePanY + "px) scale(" + poseZoom + ")";
    }

    function fitPoseViewerImage() {
      if (!poseViewerImage.naturalWidth || !poseViewerImage.naturalHeight) return;
      const bounds = poseViewerViewport.getBoundingClientRect();
      const scale = Math.min(
        1,
        bounds.width / poseViewerImage.naturalWidth,
        bounds.height / poseViewerImage.naturalHeight
      );
      poseViewerStage.style.width = Math.round(poseViewerImage.naturalWidth * scale) + "px";
      poseViewerStage.style.height = Math.round(poseViewerImage.naturalHeight * scale) + "px";
      poseViewerOverlay.setAttribute(
        "viewBox",
        "0 0 " + poseViewerImage.naturalWidth + " " + poseViewerImage.naturalHeight
      );
      poseZoom = 1;
      posePanX = 0;
      posePanY = 0;
      updatePoseViewerTransform();
    }

    function updateLandmarkInfo(landmark) {
      const confidence = [];
      if (typeof landmark.visibility === "number") {
        confidence.push("visibilidad " + landmark.visibility.toFixed(3));
      }
      if (typeof landmark.presence === "number") {
        confidence.push("presencia " + landmark.presence.toFixed(3));
      }
      poseLandmarkInfo.textContent =
        "#" + landmark.id + " " + landmark.name +
        " · x " + landmark.x.toFixed(4) +
        " · y " + landmark.y.toFixed(4) +
        " · z " + landmark.z.toFixed(4) +
        (confidence.length ? " · " + confidence.join(" · ") : " · confianza no disponible");
    }

    function drawHistoricalPoseOverlay(photo) {
      poseViewerOverlay.replaceChildren();
      if (!photo || !photo.landmarks_available) return;
      const landmarks = photo.landmarks.filter(point =>
        Number.isInteger(point.id) &&
        Number.isFinite(point.x) &&
        Number.isFinite(point.y) &&
        Number.isFinite(point.z)
      );
      const points = new Map(landmarks.map(point => [point.id, point]));
      const svgNamespace = "http://www.w3.org/2000/svg";
      for (const [startId, endId] of photo.connections || []) {
        const start = points.get(startId);
        const end = points.get(endId);
        if (!start || !end) continue;
        const line = document.createElementNS(svgNamespace, "line");
        line.setAttribute("x1", String(start.x * poseViewerImage.naturalWidth));
        line.setAttribute("y1", String(start.y * poseViewerImage.naturalHeight));
        line.setAttribute("x2", String(end.x * poseViewerImage.naturalWidth));
        line.setAttribute("y2", String(end.y * poseViewerImage.naturalHeight));
        line.setAttribute("class", "pose-connection");
        poseViewerOverlay.append(line);
      }
      for (const landmark of landmarks) {
        const point = document.createElementNS(svgNamespace, "circle");
        point.setAttribute("cx", String(landmark.x * poseViewerImage.naturalWidth));
        point.setAttribute("cy", String(landmark.y * poseViewerImage.naturalHeight));
        point.setAttribute(
          "r",
          String(Math.max(4, Math.min(
            poseViewerImage.naturalWidth,
            poseViewerImage.naturalHeight
          ) * 0.008))
        );
        point.setAttribute("class", "pose-landmark");
        point.setAttribute("role", "button");
        point.setAttribute("tabindex", "0");
        point.setAttribute(
          "aria-label",
          "Landmark " + landmark.id + " " + landmark.name
        );
        point.addEventListener("click", () => {
          for (const current of poseViewerOverlay.querySelectorAll(".pose-landmark")) {
            current.classList.remove("selected");
          }
          point.classList.add("selected");
          updateLandmarkInfo(landmark);
        });
        point.addEventListener("keydown", event => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            point.dispatchEvent(new MouseEvent("click", { bubbles: true }));
          }
        });
        poseViewerOverlay.append(point);
      }
    }

    function renderSelectedHistoricalPhoto() {
      const photo = historicalPosePhotos.get(poseViewSelect.value);
      poseViewerOverlay.replaceChildren();
      poseViewerImage.hidden = true;
      poseViewerStage.hidden = true;
      poseOverlayEnabled = false;
      poseViewerOverlay.hidden = true;
      poseOverlayToggle.textContent = "Mostrar landmarks";
      poseOverlayToggle.disabled = !photo || !photo.landmarks_available;
      poseLandmarkInfo.textContent = photo && photo.landmarks_message
        ? photo.landmarks_message
        : "Selecciona un landmark en la fotografía para consultar sus datos.";
      poseZoomIn.disabled = !photo || !photo.image_available;
      poseZoomOut.disabled = !photo || !photo.image_available;
      poseZoomReset.disabled = !photo || !photo.image_available;
      if (!photo) {
        poseViewerStatus.textContent = "No hay metadatos para esta perspectiva.";
        return;
      }
      if (!photo.image_available) {
        poseViewerStatus.textContent =
          "La fotografía no está disponible para esta versión de evaluación.";
        return;
      }
      poseViewerStatus.textContent =
        EVALUATION_VIEW_LABELS[photo.view] +
        (photo.detector_version
          ? " · detector " + photo.detector_version
          : " · sin datos de detector almacenados");
      poseViewerImage.alt =
        "Fotografía histórica " + EVALUATION_VIEW_LABELS[photo.view];
      poseViewerImage.hidden = false;
      poseViewerImage.onload = () => {
        poseViewerStage.hidden = false;
        fitPoseViewerImage();
        drawHistoricalPoseOverlay(photo);
      };
      poseViewerImage.onerror = () => {
        poseViewerStage.hidden = true;
        poseViewerStatus.textContent = "No se pudo cargar la fotografía.";
      };
      poseViewerImage.src = photo.photo_url;
      if (poseViewerImage.complete && poseViewerImage.naturalWidth) {
        poseViewerStage.hidden = false;
        fitPoseViewerImage();
        drawHistoricalPoseOverlay(photo);
      }
    }

    async function loadHistoricalPoseViewer(data) {
      historicalPosePhotos = new Map();
      poseViewerStage.hidden = true;
      poseViewerOverlay.replaceChildren();
      poseOverlayToggle.disabled = true;
      if (!data.evaluation_id || !data.subject_code) {
        poseViewerStatus.textContent =
          "Esta evaluación no tiene fotografías versionadas en la base de datos.";
        poseLandmarkInfo.textContent =
          "No hay landmarks almacenados para esta fotografía histórica.";
        return;
      }
      poseViewerStatus.textContent = "Cargando fotografías y landmarks guardados…";
      try {
        const result = await requestJson(
          "/api/evaluations/" + encodeURIComponent(data.evaluation_id) +
          "/photos?subject_code=" + encodeURIComponent(data.subject_code)
        );
        if (
          !activeEvaluation ||
          activeEvaluation.evaluation_id !== data.evaluation_id
        ) return;
        historicalPosePhotos = new Map(
          result.photos.map(photo => [photo.view, photo])
        );
        poseViewSelect.value = historicalPosePhotos.has("front")
          ? "front"
          : (result.photos[0] ? result.photos[0].view : "front");
        renderSelectedHistoricalPhoto();
      } catch (error) {
        poseViewerStatus.textContent =
          "No se pudieron cargar las fotografías históricas: " + error.message;
      }
    }

    function renderEvaluationReport(data) {
      const report = data.posture_evaluation;
      if (!report || typeof report !== "object") {
        evaluationReport.hidden = true;
        return;
      }

      evaluationReport.hidden = false;
      document.getElementById("evaluation-disclaimer").textContent =
        report.medical_disclaimer ||
        "Observaciones geométricas orientativas; no son un diagnóstico médico.";
      document.getElementById("capture-completion").textContent =
        "Sesión fotográfica: " +
        (data.capture_session_complete === true ? "completada." : "incompleta.");
      document.getElementById("posture-evaluation-availability").textContent =
        "Evaluación postural: " +
        (data.posture_evaluation_available === true
          ? "informe disponible."
          : "informe no disponible todavía.");

      const evaluationState = document.getElementById("posture-evaluation-state");
      evaluationState.replaceChildren();
      const status = data.posture_evaluation_status ||
        report.posture_evaluation_status;
      evaluationState.append("Estado del informe: ");
      addStateBadge(evaluationState, status, EVALUATION_STATUS_LABELS);

      const summaryList = document.getElementById("evaluation-summary");
      summaryList.replaceChildren();
      const summaries = Array.isArray(report.summary) ? report.summary : [];
      for (const summary of summaries) {
        const item = document.createElement("li");
        item.textContent = String(summary);
        summaryList.append(item);
      }

      const photos = document.getElementById("evaluation-photos");
      photos.replaceChildren();
      const captures = data.captures && typeof data.captures === "object"
        ? data.captures
        : {};
      for (const view of VIEW_ORDER) {
        const card = document.createElement("div");
        card.className = "evaluation-photo";
        const title = document.createElement("h4");
        title.textContent = EVALUATION_VIEW_LABELS[view];
        card.append(title);
        if (captures[view]) {
          const image = document.createElement("img");
          image.src = "/api/evaluations/" + encodeURIComponent(data.id) +
            "/captures/" + view;
          image.alt = "Fotografía de la vista " +
            EVALUATION_VIEW_LABELS[view].toLowerCase();
          image.loading = "lazy";
          image.addEventListener("error", () => {
            image.hidden = true;
            const missingImage = document.createElement("p");
            missingImage.textContent = "La fotografía guardada no está disponible.";
            card.append(missingImage);
          }, { once: true });
          card.append(image);
        } else {
          const missingImage = document.createElement("p");
          missingImage.textContent = "No hay una fotografía guardada para esta vista.";
          card.append(missingImage);
        }
        photos.append(card);
      }
      void loadHistoricalPoseViewer(data);

      renderPostureObservations(data.posture_observations);

      const viewResults = document.getElementById("evaluation-view-results");
      viewResults.replaceChildren();
      const viewReports = report.views && typeof report.views === "object"
        ? report.views
        : {};
      for (const view of VIEW_ORDER) {
        const card = document.createElement("div");
        card.className = "evaluation-view";
        const title = document.createElement("h4");
        title.textContent = EVALUATION_VIEW_LABELS[view];
        card.append(title);

        const viewReport = viewReports[view];
        if (!viewReport || typeof viewReport !== "object") {
          const unavailable = document.createElement("p");
          unavailable.textContent = "No hay resultado disponible para esta vista.";
          card.append(unavailable);
          viewResults.append(card);
          continue;
        }

        addStateBadge(card, viewReport.status, EVALUATION_STATUS_LABELS);
        if (viewReport.selected_body_side) {
          const side = document.createElement("p");
          const sideLabel = viewReport.selected_body_side === "left"
            ? "izquierdo"
            : viewReport.selected_body_side === "right" ? "derecho" : null;
          side.textContent = sideLabel
            ? "Lado corporal seleccionado por visibilidad: " + sideLabel + "."
            : "Lado corporal seleccionado: " + viewReport.selected_body_side + ".";
          card.append(side);
        }

        const metrics = Array.isArray(viewReport.metrics)
          ? viewReport.metrics
          : [];
        if (metrics.length === 0) {
          const unavailable = document.createElement("p");
          unavailable.textContent = "El backend no devolvió métricas para esta vista.";
          card.append(unavailable);
        }
        for (const metric of metrics) {
          const metricCard = document.createElement("div");
          metricCard.className = "evaluation-metric";
          const label = document.createElement("strong");
          label.textContent = metric.label || metric.name || "Métrica";
          metricCard.append(label);

          const value = document.createElement("p");
          if (typeof metric.value === "number" && Number.isFinite(metric.value)) {
            const unit = METRIC_UNIT_LABELS[metric.unit] || metric.unit || "";
            value.textContent = "Valor: " + metric.value +
              (unit ? " " + unit : "");
          } else {
            value.textContent = "Valor: No calculado.";
          }
          metricCard.append(value);

          const metricState = document.createElement("p");
          metricState.textContent = "Estado: " +
            (METRIC_STATUS_LABELS[metric.status] || "Estado no reconocido");
          metricCard.append(metricState);

          const observation = document.createElement("p");
          observation.textContent = metric.observation ||
            (metric.status === "not_assessable"
              ? "No se pudo calcular con los landmarks disponibles."
              : "El backend no proporcionó una observación.");
          metricCard.append(observation);
          card.append(metricCard);
        }
        viewResults.append(card);
      }
    }

    async function requestJson(url, options) {
      const response = await fetch(url, options);
      const data = response.status === 204 ? null : await response.json();
      if (!response.ok) throw new Error(data.detail || "HTTP " + response.status);
      return data;
    }

    poseViewSelect.addEventListener("change", renderSelectedHistoricalPhoto);
    poseOverlayToggle.addEventListener("click", () => {
      const photo = historicalPosePhotos.get(poseViewSelect.value);
      if (!photo || !photo.landmarks_available) return;
      poseOverlayEnabled = !poseOverlayEnabled;
      poseViewerOverlay.hidden = !poseOverlayEnabled;
      poseOverlayToggle.textContent = poseOverlayEnabled
        ? "Ocultar landmarks"
        : "Mostrar landmarks";
      if (poseOverlayEnabled) drawHistoricalPoseOverlay(photo);
    });
    poseZoomIn.addEventListener("click", () => {
      poseZoom = Math.min(4, poseZoom * 1.25);
      updatePoseViewerTransform();
    });
    poseZoomOut.addEventListener("click", () => {
      poseZoom = Math.max(1, poseZoom / 1.25);
      if (poseZoom === 1) {
        posePanX = 0;
        posePanY = 0;
      }
      updatePoseViewerTransform();
    });
    poseZoomReset.addEventListener("click", () => {
      poseZoom = 1;
      posePanX = 0;
      posePanY = 0;
      updatePoseViewerTransform();
    });
    poseViewerViewport.addEventListener("wheel", event => {
      if (poseViewerStage.hidden) return;
      event.preventDefault();
      poseZoom = Math.max(
        1,
        Math.min(4, poseZoom * (event.deltaY < 0 ? 1.1 : 1 / 1.1))
      );
      if (poseZoom === 1) {
        posePanX = 0;
        posePanY = 0;
      }
      updatePoseViewerTransform();
    }, { passive: false });
    poseViewerStage.addEventListener("pointerdown", event => {
      if (poseZoom <= 1) return;
      posePointerOrigin = {
        pointerId: event.pointerId,
        x: event.clientX,
        y: event.clientY,
        panX: posePanX,
        panY: posePanY
      };
      poseViewerStage.setPointerCapture(event.pointerId);
    });
    poseViewerStage.addEventListener("pointermove", event => {
      if (!posePointerOrigin || posePointerOrigin.pointerId !== event.pointerId) return;
      posePanX = posePointerOrigin.panX + event.clientX - posePointerOrigin.x;
      posePanY = posePointerOrigin.panY + event.clientY - posePointerOrigin.y;
      updatePoseViewerTransform();
    });
    const stopPosePan = event => {
      if (posePointerOrigin && posePointerOrigin.pointerId === event.pointerId) {
        posePointerOrigin = null;
      }
    };
    poseViewerStage.addEventListener("pointerup", stopPosePan);
    poseViewerStage.addEventListener("pointercancel", stopPosePan);
    window.addEventListener("resize", () => {
      if (!poseViewerStage.hidden && poseViewerImage.complete) {
        fitPoseViewerImage();
      }
    });

    async function refreshEmbeddingStatus() {
      if (embeddingStatusTimer !== null) {
        window.clearTimeout(embeddingStatusTimer);
        embeddingStatusTimer = null;
      }
      try {
        const data = await requestJson("/api/embeddings/status");
        const job = data.job || {};
        embeddingIndexStatus.textContent =
          "Modelo " + data.model_name + " · " + data.dimension +
          " dimensiones · estado " + (job.state || "desconocido") +
          " · listos " + data.ready + " · pendientes " + data.pending +
          " · fallidos " + data.failed + ".";
        if (job.error) {
          embeddingIndexStatus.textContent += " " + job.error;
        }
        if (job.state === "running") {
          embeddingStatusTimer = window.setTimeout(
            refreshEmbeddingStatus,
            3000
          );
        }
      } catch (error) {
        embeddingIndexStatus.textContent =
          "Estado de indexación no disponible: " + error.message;
      }
    }

    document.getElementById("refresh-embedding-status").addEventListener(
      "click",
      refreshEmbeddingStatus
    );
    document.getElementById("generate-embeddings").addEventListener(
      "click",
      async () => {
        embeddingIndexStatus.textContent = "Iniciando indexación local…";
        try {
          await requestJson("/api/embeddings/generate", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ batch_size: 32 })
          });
          await refreshEmbeddingStatus();
        } catch (error) {
          embeddingIndexStatus.textContent =
            "No se pudo iniciar la indexación: " + error.message;
        }
      }
    );

    function renderSemanticResults(data) {
      semanticSearchResults.replaceChildren();
      const disclaimer = document.createElement("p");
      disclaimer.className = "comparison-meta";
      disclaimer.textContent = data.similarity_disclaimer;
      semanticSearchResults.append(disclaimer);
      if (data.items.length === 0) {
        const empty = document.createElement("p");
        empty.textContent =
          "No hay observaciones indexadas que coincidan con esta búsqueda y sujeto.";
        semanticSearchResults.append(empty);
        return;
      }
      for (const result of data.items) {
        const card = document.createElement("article");
        card.className = "semantic-result";
        const heading = document.createElement("h4");
        const date = result.evaluated_at
          ? new Date(result.evaluated_at).toLocaleString("es")
          : "Fecha no disponible";
        heading.textContent = date + " · " + result.subject_code +
          " · " + (EVALUATION_VIEW_LABELS[result.view] || "Resumen") +
          " · versión " + result.evaluation_version;
        const text = document.createElement("p");
        text.textContent = result.text;
        const score = document.createElement("p");
        score.textContent = "Similitud textual (coseno): " +
          Number(result.similarity).toFixed(3);
        const source = document.createElement("a");
        source.href = "/api/evaluations/" + encodeURIComponent(result.session_id);
        source.target = "_blank";
        source.rel = "noopener";
        source.textContent = "Abrir evaluación de origen";
        card.append(heading, text, score, source);
        semanticSearchResults.append(card);
      }
    }

    document.getElementById("search-observations").addEventListener(
      "click",
      async () => {
        const subjectCode = semanticSubjectCode.value;
        const query = semanticQuery.value.trim();
        if (!subjectCode || query.length < 3) {
          semanticSearchStatus.textContent =
            "Selecciona un sujeto y escribe al menos tres caracteres.";
          return;
        }
        semanticSearchStatus.textContent = "Buscando localmente…";
        try {
          const body = {
            subject_code: subjectCode,
            query,
            limit: 10
          };
          if (semanticView.value) body.view = semanticView.value;
          if (semanticContentType.value) {
            body.content_type = semanticContentType.value;
          }
          const data = await requestJson("/api/observations/search", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body)
          });
          renderSemanticResults(data);
          semanticSearchStatus.textContent =
            data.count + " resultados para " + data.subject_code + ".";
        } catch (error) {
          semanticSearchStatus.textContent =
            "No se pudo realizar la búsqueda: " + error.message;
        }
      }
    );

    function renderAssistantMessage(message) {
      const card = document.createElement("article");
      card.className = "assistant-message " +
        (message.role === "user" ? "assistant-user" : "assistant-answer");
      const label = document.createElement("strong");
      label.textContent = message.role === "user" ? "Tú" : "Asistente";
      const content = document.createElement("p");
      content.textContent = message.content;
      card.append(label, content);
      if (message.references && message.references.length) {
        const refs = document.createElement("div");
        refs.className = "assistant-references";
        const title = document.createElement("strong");
        title.textContent = "Fuentes verificables:";
        const list = document.createElement("ul");
        for (const reference of message.references) {
          const item = document.createElement("li");
          const date = reference.evaluation_date
            ? new Date(reference.evaluation_date).toLocaleString("es")
            : "fecha no disponible";
          item.textContent = date + " · evaluación " +
            reference.evaluation_id + " · " +
            (EVALUATION_VIEW_LABELS[reference.view] ||
              reference.view || "sin perspectiva") + " · " +
            (reference.metric || reference.observation ||
              reference.source_label || reference.source_key || "fuente") +
            " · " + (reference.source_type || "dato estructurado");
          list.append(item);
        }
        refs.append(title, list);
        card.append(refs);
      }
      assistantTranscript.append(card);
    }

    async function refreshAssistantStatus() {
      const label = document.getElementById("assistant-model-status");
      try {
        const data = await requestJson("/api/assistant/status");
        label.textContent = data.available
          ? "Modelo local disponible: " + data.model + "."
          : "Asistente no disponible: " + data.message;
        if (!data.authentication_enabled) {
          label.textContent +=
            " No hay autenticación; limita el uso a este equipo.";
        }
      } catch (error) {
        label.textContent = "Estado del asistente no disponible: " + error.message;
      }
    }

    async function refreshAssistantConversations() {
      const subjectCode = assistantSubjectCode.value;
      assistantConversations.replaceChildren();
      if (!subjectCode) return;
      try {
        const data = await requestJson(
          "/api/assistant/conversations?subject_code=" +
          encodeURIComponent(subjectCode)
        );
        if (data.items.length === 0) {
          assistantConversations.textContent = "No hay conversaciones guardadas.";
          return;
        }
        for (const item of data.items) {
          const row = document.createElement("div");
          row.className = "history-row";
          const open = document.createElement("button");
          open.type = "button";
          open.textContent = new Date(item.updated_at).toLocaleString("es") +
            " · " + (item.preview || "Conversación nueva");
          open.addEventListener("click", async () => {
            try {
              const conversation = await requestJson(
                "/api/assistant/conversations/" +
                encodeURIComponent(item.conversation_id) +
                "?subject_code=" + encodeURIComponent(subjectCode)
              );
              activeAssistantConversationId = conversation.conversation_id;
              assistantEvaluationId.value =
                conversation.context_evaluation_id || "";
              assistantTranscript.replaceChildren();
              for (const message of conversation.messages) {
                renderAssistantMessage(message);
              }
              assistantChatStatus.textContent = "Conversación cargada.";
            } catch (error) {
              assistantChatStatus.textContent =
                "No se pudo cargar la conversación: " + error.message;
            }
          });
          const remove = document.createElement("button");
          remove.type = "button";
          remove.textContent = "Eliminar";
          remove.addEventListener("click", async () => {
            try {
              await requestJson(
                "/api/assistant/conversations/" +
                encodeURIComponent(item.conversation_id) +
                "?subject_code=" + encodeURIComponent(subjectCode),
                { method: "DELETE" }
              );
              if (activeAssistantConversationId === item.conversation_id) {
                activeAssistantConversationId = null;
                assistantTranscript.replaceChildren();
              }
              await refreshAssistantConversations();
            } catch (error) {
              assistantChatStatus.textContent =
                "No se pudo eliminar la conversación: " + error.message;
            }
          });
          row.append(open, remove);
          assistantConversations.append(row);
        }
      } catch (error) {
        assistantConversations.textContent =
          "No se pudo cargar el historial: " + error.message;
      }
    }

    assistantSubjectCode.addEventListener("change", () => {
      activeAssistantConversationId = null;
      assistantTranscript.replaceChildren();
      refreshAssistantConversations();
    });
    assistantEvaluationId.addEventListener("change", () => {
      const selected = assistantEvaluations.get(assistantEvaluationId.value);
      if (selected && assistantSubjectCode.value !== selected.subject_code) {
        assistantSubjectCode.value = selected.subject_code;
        activeAssistantConversationId = null;
        assistantTranscript.replaceChildren();
      }
      refreshAssistantConversations();
    });
    document.getElementById("assistant-new-conversation").addEventListener(
      "click",
      () => {
        activeAssistantConversationId = null;
        assistantEvaluationId.value = "";
        assistantTranscript.replaceChildren();
        assistantChatStatus.textContent = "Conversación nueva.";
      }
    );
    document.getElementById("assistant-send").addEventListener(
      "click",
      async () => {
        const subjectCode = assistantSubjectCode.value;
        const question = assistantQuestion.value.trim();
        if (!subjectCode || question.length < 2) {
          assistantChatStatus.textContent =
            "Selecciona un sujeto y escribe una pregunta.";
          return;
        }
        const sendButton = document.getElementById("assistant-send");
        sendButton.disabled = true;
        assistantChatStatus.textContent = "Consultando datos y modelo local…";
        renderAssistantMessage({ role: "user", content: question });
        try {
          const body = { subject_code: subjectCode, question };
          if (assistantEvaluationId.value) {
            body.evaluation_id = assistantEvaluationId.value;
          }
          if (activeAssistantConversationId) {
            body.conversation_id = activeAssistantConversationId;
          }
          const data = await requestJson("/api/assistant/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body)
          });
          activeAssistantConversationId = data.conversation_id;
          renderAssistantMessage({
            role: "assistant",
            content: data.answer,
            references: data.sources
          });
          assistantQuestion.value = "";
          assistantChatStatus.textContent =
            (data.retrieval_warning ? data.retrieval_warning + " " : "") +
            data.disclaimer;
          await refreshAssistantConversations();
        } catch (error) {
          assistantChatStatus.textContent =
            "No se pudo generar la respuesta: " + error.message;
        } finally {
          sendButton.disabled = false;
        }
      }
    );
    refreshAssistantStatus();

    const HISTORY_PAGE_SIZE = 20;
    let historyOffset = 0;

    function historyEvaluationLabel(evaluation) {
      const date = evaluation.evaluated_at || evaluation.created_at;
      const formattedDate = date ? new Date(date).toLocaleString("es") : "";
      return formattedDate + " · " + evaluation.subject_code +
        " · versión " + evaluation.evaluation_version +
        " · " + evaluation.posture_evaluation_status;
    }

    function addComparisonEvaluation(evaluation) {
      if (evaluation.subject_code && ![
        ...evaluationSubjectCode.options
      ].some(option => option.value === evaluation.subject_code)) {
        const subjectOption = document.createElement("option");
        subjectOption.value = evaluation.subject_code;
        subjectOption.textContent = evaluation.subject_code;
        evaluationSubjectCode.append(subjectOption);
      }
      if (evaluation.subject_code && ![
        ...semanticSubjectCode.options
      ].some(option => option.value === evaluation.subject_code)) {
        const searchSubjectOption = document.createElement("option");
        searchSubjectOption.value = evaluation.subject_code;
        searchSubjectOption.textContent = evaluation.subject_code;
        semanticSubjectCode.append(searchSubjectOption);
      }
      if (evaluation.subject_code && ![
        ...assistantSubjectCode.options
      ].some(option => option.value === evaluation.subject_code)) {
        const assistantSubjectOption = document.createElement("option");
        assistantSubjectOption.value = evaluation.subject_code;
        assistantSubjectOption.textContent = evaluation.subject_code;
        assistantSubjectCode.append(assistantSubjectOption);
      }
      if (!evaluation.evaluation_id) return;
      comparisonEvaluations.set(evaluation.evaluation_id, evaluation);
      assistantEvaluations.set(evaluation.evaluation_id, evaluation);
      if (![...assistantEvaluationId.options].some(
        option => option.value === evaluation.evaluation_id
      )) {
        const assistantOption = document.createElement("option");
        assistantOption.value = evaluation.evaluation_id;
        assistantOption.textContent = historyEvaluationLabel(evaluation);
        assistantEvaluationId.append(assistantOption);
      }
      for (const selector of [comparisonOlder, comparisonNewer]) {
        if ([...selector.options].some(
          option => option.value === evaluation.evaluation_id
        )) continue;
        const option = document.createElement("option");
        option.value = evaluation.evaluation_id;
        option.textContent = historyEvaluationLabel(evaluation);
        selector.append(option);
      }
    }

    function metricValueLabel(metric) {
      if (!metric || typeof metric.value !== "number") return "No disponible";
      const unit = METRIC_UNIT_LABELS[metric.unit] || metric.unit || "";
      const state = METRIC_STATUS_LABELS[metric.status] ||
        "Estado no reconocido";
      return String(metric.value) + (unit ? " " + unit : "") +
        " (" + state + ")";
    }

    function comparisonDirectionLabel(direction) {
      const labels = {
        stable: "Estable (valor y estado heurístico sin cambios)",
        heuristic_improvement:
          "Mejora según el estado heurístico; no es una conclusión clínica",
        heuristic_worsening:
          "Empeora según el estado heurístico; no es una conclusión clínica",
        changed_without_direction: "Cambió; no se asigna dirección",
        new: "Métrica nueva en la evaluación posterior",
        missing: "Métrica ausente en la evaluación posterior",
        not_comparable: "No comparable"
      };
      return labels[direction] || "No comparable";
    }

    const comparisonReasonLabels = {
      metric_not_present_in_older_evaluation: "No estaba presente en la evaluación anterior.",
      metric_not_present_in_newer_evaluation: "No está presente en la evaluación posterior.",
      method_not_identified: "No se pudo identificar la versión del método.",
      different_methods: "Las evaluaciones usan métodos distintos.",
      method_configuration_unavailable: "No está disponible la configuración del método.",
      different_method_configuration: "La configuración del método es distinta.",
      different_units: "Las unidades no coinciden.",
      different_metric_thresholds: "Los umbrales de la métrica no coinciden.",
      different_landmark_semantics: "Los landmarks usados son distintos.",
      metric_semantics_unavailable: "No está disponible la definición de landmarks de la métrica.",
      metric_not_assessable: "No se pudo evaluar la métrica en ambas evaluaciones.",
      metric_value_not_finite: "Uno de los valores no es válido.",
      zero_baseline: "No se calcula porcentaje porque el valor anterior es cero."
    };

    function renderComparison(data) {
      comparisonResults.replaceChildren();
      metricEvolution.replaceChildren();
      const intro = document.createElement("p");
      const older = data.older_evaluation;
      const newer = data.newer_evaluation;
      intro.className = "comparison-meta";
      intro.textContent = "Anterior: " + new Date(older.created_at).toLocaleString("es") +
        " · Actual: " + new Date(newer.created_at).toLocaleString("es") +
        " · Método: " + older.method;
      comparisonResults.append(intro);

      const disclaimer = document.createElement("p");
      disclaimer.className = "comparison-meta";
      disclaimer.textContent = data.medical_disclaimer;
      comparisonResults.append(disclaimer);

      for (const metric of data.metrics) {
        const card = document.createElement("article");
        card.className = "comparison-metric";
        const title = document.createElement("h4");
        title.textContent = (EVALUATION_VIEW_LABELS[metric.view] || metric.view) +
          " · " + metric.label;
        card.append(title);
        const values = document.createElement("p");
        values.textContent = "Anterior: " + metricValueLabel(metric.older) +
          " · Actual: " + metricValueLabel(metric.newer);
        card.append(values);

        const comparison = metric.comparison;
        const result = document.createElement("p");
        result.textContent = comparison.comparable
          ? "Diferencia: " + comparison.difference +
            " · Diferencia absoluta: " + comparison.absolute_difference +
            " · Cambio porcentual: " +
            (comparison.percentage_change === null
              ? (comparisonReasonLabels[comparison.percentage_change_reason] ||
                "No disponible")
              : comparison.percentage_change + "%") +
            " · " + comparisonDirectionLabel(comparison.direction)
          : comparisonDirectionLabel(comparison.direction) + ": " +
            (comparisonReasonLabels[comparison.reason] || comparison.reason);
        card.append(result);

        if (metric.older && metric.newer) {
          const evolutionButton = document.createElement("button");
          evolutionButton.type = "button";
          evolutionButton.textContent = "Ver evolución histórica";
          evolutionButton.addEventListener("click", () => {
            loadMetricEvolution(data.subject_code, metric.view, metric.name);
          });
          card.append(evolutionButton);
        }
        comparisonResults.append(card);
      }
    }

    function renderMetricEvolution(data) {
      metricEvolution.replaceChildren();
      const title = document.createElement("h4");
      title.textContent = "Evolución: " +
        (EVALUATION_VIEW_LABELS[data.view] || data.view) + " · " +
        data.metric_name;
      metricEvolution.append(title);
      const items = data.items || [];
      const comparable = items.length >= 2 && items.every(
        (item, index) => item.metric &&
          typeof item.metric.value === "number" &&
          (index === 0 || item.comparison_to_previous?.comparable === true)
      );
      if (!comparable) {
        const message = document.createElement("p");
        message.textContent = items.length < 2
          ? "Se necesitan al menos dos registros para mostrar un gráfico."
          : "La serie contiene métricas ausentes o no comparables; no se dibuja un gráfico.";
        metricEvolution.append(message);
        return;
      }

      const values = items.map(item => item.metric.value);
      const min = Math.min(...values);
      const max = Math.max(...values);
      const range = max - min || 1;
      const coordinates = values.map((value, index) => ({
        x: 45 + index * 610 / Math.max(1, values.length - 1),
        y: 190 - (value - min) * 150 / range
      }));
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("viewBox", "0 0 700 230");
      svg.setAttribute("role", "img");
      svg.setAttribute("aria-label", "Gráfico de evolución de " + data.metric_name);
      svg.setAttribute("class", "evolution-chart");
      const line = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
      line.setAttribute("points", coordinates.map(point => point.x + "," + point.y).join(" "));
      line.setAttribute("fill", "none");
      line.setAttribute("stroke", "#38bdf8");
      line.setAttribute("stroke-width", "3");
      svg.append(line);
      coordinates.forEach((point, index) => {
        const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        circle.setAttribute("cx", String(point.x));
        circle.setAttribute("cy", String(point.y));
        circle.setAttribute("r", "5");
        circle.setAttribute("fill", "#facc15");
        const label = document.createElementNS("http://www.w3.org/2000/svg", "title");
        label.textContent = new Date(items[index].created_at).toLocaleString("es") +
          ": " + metricValueLabel(items[index].metric);
        circle.append(label);
        svg.append(circle);
      });
      metricEvolution.append(svg);
      const dates = document.createElement("p");
      dates.className = "comparison-meta";
      dates.textContent = items.length + " registros · " +
        new Date(items[0].created_at).toLocaleDateString("es") + " – " +
        new Date(items[items.length - 1].created_at).toLocaleDateString("es");
      metricEvolution.append(dates);
    }

    async function loadMetricEvolution(subjectCode, view, metricName) {
      comparisonStatus.textContent = "Cargando evolución histórica…";
      try {
        const url = "/api/subjects/" + encodeURIComponent(subjectCode) +
          "/metrics/" + encodeURIComponent(metricName) +
          "/evolution?view=" + encodeURIComponent(view) + "&limit=500";
        renderMetricEvolution(await requestJson(url));
        comparisonStatus.textContent = "";
      } catch (error) {
        comparisonStatus.textContent =
          "No se pudo cargar la evolución: " + error.message;
      }
    }

    async function refreshEvaluations(loadMore = false) {
      try {
        if (!loadMore) {
          historyOffset = 0;
          savedEvaluations.replaceChildren();
          comparisonEvaluations.clear();
          comparisonOlder.replaceChildren();
          comparisonNewer.replaceChildren();
          const subjectCode = evaluationSubjectCode.value;
          const searchSubject = semanticSubjectCode.value;
          const assistantSubject = assistantSubjectCode.value;
          evaluationSubjectCode.replaceChildren();
          semanticSubjectCode.replaceChildren();
          assistantSubjectCode.replaceChildren();
          assistantEvaluationId.replaceChildren();
          const newSubjectOption = document.createElement("option");
          newSubjectOption.value = "";
          newSubjectOption.textContent = "Crear un código nuevo";
          evaluationSubjectCode.append(newSubjectOption);
          const selectSubjectOption = document.createElement("option");
          selectSubjectOption.value = "";
          selectSubjectOption.textContent = "Selecciona un sujeto";
          semanticSubjectCode.append(selectSubjectOption);
          const selectAssistantSubject = document.createElement("option");
          selectAssistantSubject.value = "";
          selectAssistantSubject.textContent = "Selecciona un sujeto";
          assistantSubjectCode.append(selectAssistantSubject);
          const latestEvaluationOption = document.createElement("option");
          latestEvaluationOption.value = "";
          latestEvaluationOption.textContent =
            "Últimas evaluaciones / contexto semántico";
          assistantEvaluationId.append(latestEvaluationOption);
          assistantEvaluations.clear();
          if (subjectCode) {
            const subjectOption = document.createElement("option");
            subjectOption.value = subjectCode;
            subjectOption.textContent = subjectCode;
            evaluationSubjectCode.append(subjectOption);
            evaluationSubjectCode.value = subjectCode;
          }
          if (searchSubject) {
            const searchSubjectOption = document.createElement("option");
            searchSubjectOption.value = searchSubject;
            searchSubjectOption.textContent = searchSubject;
            semanticSubjectCode.append(searchSubjectOption);
            semanticSubjectCode.value = searchSubject;
          }
          if (assistantSubject) {
            const assistantSubjectOption = document.createElement("option");
            assistantSubjectOption.value = assistantSubject;
            assistantSubjectOption.textContent = assistantSubject;
            assistantSubjectCode.append(assistantSubjectOption);
            assistantSubjectCode.value = assistantSubject;
          }
        }
        const evaluations = await requestJson(
          "/api/evaluations?limit=" + HISTORY_PAGE_SIZE +
          "&offset=" + historyOffset
        );
        if (!loadMore && evaluations.length === 0) {
          savedEvaluations.textContent = "Todavía no hay evaluaciones guardadas.";
          loadMoreEvaluations.hidden = true;
          return;
        }
        for (const evaluation of evaluations) {
          addComparisonEvaluation(evaluation);
          const row = document.createElement("div");
          row.className = "history-row";
          const label = document.createElement("span");
          const date = evaluation.evaluated_at || evaluation.created_at;
          const formattedDate = date ? new Date(date).toLocaleString("es") : "";
          label.textContent = formattedDate + " · " +
            (evaluation.subject_code || "Sin código") + " · " +
            (evaluation.posture_evaluation_status || evaluation.status) + " · " +
            (evaluation.exceeded_metric_count || 0) + " mediciones sobre umbral · " +
            Object.keys(evaluation.captures).length + "/4 vistas · " +
            evaluation.status;
          const resumeButton = document.createElement("button");
          resumeButton.type = "button";
          resumeButton.textContent = evaluation.posture_evaluation_available
            ? "Abrir reporte"
            : "Abrir sesión";
          resumeButton.addEventListener("click", async () => {
            try {
              showEvaluation(await requestJson("/api/evaluations/" + evaluation.id));
              const details = [];
              if (activeEvaluation.subject_code) {
                details.push("Persona: " + activeEvaluation.subject_code);
              }
              if (activeEvaluation.evaluated_at) {
                details.push("Evaluado: " +
                  new Date(activeEvaluation.evaluated_at).toLocaleString("es"));
              }
              if (activeEvaluation.evaluation_method) {
                details.push("Método: " + activeEvaluation.evaluation_method +
                  (activeEvaluation.evaluation_version
                    ? " · versión " + activeEvaluation.evaluation_version
                    : ""));
              }
              document.getElementById("historical-evaluation-meta").textContent =
                details.join(" · ");
              captureStatus.textContent = evaluation.posture_evaluation_available
                ? "Reporte histórico abierto; no se volvió a ejecutar la evaluación."
                : "Sesión abierta.";
            } catch (error) {
              captureStatus.textContent = "No se pudo abrir: " + error.message;
            }
          });
          const removeButton = document.createElement("button");
          removeButton.type = "button";
          removeButton.textContent = "Eliminar";
          removeButton.addEventListener("click", async () => {
            await removeEvaluation(evaluation);
          });
          row.append(label, resumeButton, removeButton);
          for (const view of Object.keys(evaluation.captures)) {
            const captureLink = document.createElement("a");
            captureLink.href = "/api/evaluations/" + evaluation.id +
              "/captures/" + view;
            captureLink.target = "_blank";
            captureLink.textContent = "Ver " + view;
            row.append(captureLink);
          }
          savedEvaluations.append(row);
        }
        historyOffset += evaluations.length;
        loadMoreEvaluations.hidden = evaluations.length < HISTORY_PAGE_SIZE;
      } catch (error) {
        savedEvaluations.textContent =
          "No se pudieron cargar las evaluaciones: " + error.message;
        loadMoreEvaluations.hidden = true;
      }
    }

    document.getElementById("compare-evaluations").addEventListener(
      "click",
      async () => {
        const older = comparisonEvaluations.get(comparisonOlder.value);
        const newer = comparisonEvaluations.get(comparisonNewer.value);
        if (!older || !newer) {
          comparisonStatus.textContent = "Selecciona dos evaluaciones guardadas.";
          return;
        }
        if (older.subject_code !== newer.subject_code) {
          comparisonStatus.textContent =
            "Solo se pueden comparar evaluaciones del mismo sujeto.";
          return;
        }
        comparisonStatus.textContent = "Comparando evaluaciones…";
        try {
          const result = await requestJson("/api/evaluations/compare", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              evaluation_ids: [older.evaluation_id, newer.evaluation_id]
            })
          });
          renderComparison(result);
          comparisonStatus.textContent = "";
        } catch (error) {
          comparisonStatus.textContent =
            "No se pudo comparar: " + error.message;
        }
      }
    );

    async function removeEvaluation(evaluation) {
      if (!window.confirm("¿Eliminar la evaluación y todas sus fotos guardadas?")) return;
      try {
        await requestJson("/api/evaluations/" + evaluation.id, { method: "DELETE" });
        if (activeEvaluation && activeEvaluation.id === evaluation.id) {
          activeEvaluation = null;
          startButton.disabled = false;
          captureButton.disabled = true;
          deleteButton.hidden = true;
          evaluationReport.hidden = true;
          captureStatus.textContent = "Evaluación y fotos eliminadas.";
          captureGuidance.textContent = "";
          resetReadiness(null);
          await setDeviceState("waiting");
        }
        await refreshEvaluations();
      } catch (error) {
        captureStatus.textContent = "No se pudo eliminar: " + error.message;
      }
    }

    startButton.addEventListener("click", async () => {
      startButton.disabled = true;
      captureStatus.textContent = "Creando evaluación…";
      await enableCaptureSound();
      try {
        const selectedSubject = evaluationSubjectCode.value;
        const requestOptions = { method: "POST" };
        if (selectedSubject) {
          requestOptions.headers = { "Content-Type": "application/json" };
          requestOptions.body = JSON.stringify({ subject_code: selectedSubject });
        }
        const data = await requestJson("/api/evaluations", requestOptions);
        showEvaluation(data);
        await setDeviceState("processing");
        updatePose();
        await refreshEvaluations();
      } catch (error) {
        startButton.disabled = false;
        captureStatus.textContent = "No se pudo iniciar: " + error.message;
      }
    });

    async function captureCurrentView(automatic) {
      if (!activeEvaluation || captureInFlight) return;
      if (
        !latestPose ||
        latestPose.orientation !== activeEvaluation.next_view
      ) {
        captureStatus.textContent =
          "No se guardó: la orientación no coincide con " +
          ORIENTATION_LABELS[activeEvaluation.next_view] + ".";
        return;
      }
      captureInFlight = true;
      captureButton.disabled = true;
      readySampleCount = 0;
      previousReadyPoints = null;
      captureStatus.textContent = automatic
        ? "Estabilidad confirmada · capturando esta vista…"
        : "Capturando y guardando la vista manualmente…";
      try {
        await setDeviceState("capturing");
        const data = await requestJson(
          "/api/evaluations/" + activeEvaluation.id + "/captures/" + activeEvaluation.next_view,
          { method: "POST" }
        );
        playCaptureSound();
        showEvaluation(data);
        await setDeviceState(data.status === "completed" ? "completed" : "processing");
        if (data.capture_session_complete === true) {
          captureStatus.textContent =
            "Cuatro fotografías guardadas; consultando el informe geométrico…";
          try {
            showEvaluation(
              await requestJson("/api/evaluations/" + activeEvaluation.id)
            );
          } catch (error) {
            captureStatus.textContent =
              "Las fotografías se guardaron, pero no se pudo cargar el informe: " +
              error.message;
          }
        }
        await refreshEvaluations();
      } catch (error) {
        captureStatus.textContent = "No se pudo guardar la vista: " + error.message;
        await setDeviceState("error");
      } finally {
        captureInFlight = false;
        if (activeEvaluation && activeEvaluation.status !== "completed") {
          captureButton.disabled = false;
        }
      }
    }

    captureButton.addEventListener("click", () => captureCurrentView(false));

    deleteButton.addEventListener("click", async () => {
      if (activeEvaluation) await removeEvaluation(activeEvaluation);
    });
    loadMoreEvaluations.addEventListener("click", () => refreshEvaluations(true));
    refreshEvaluations();
    refreshEmbeddingStatus();
    updatePose();
    setInterval(updatePose, 2000);
  </script>
</body>
</html>
"""
LOGGER = logging.getLogger(__name__)
APP_VERSION = "0.1.0"
FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"


class OperationalStateRequest(BaseModel):
    state: Literal[
        "waiting",
        "no_person",
        "too_far",
        "poor_quality",
        "capturing",
        "processing",
        "completed",
        "error",
    ]


class InteractiveEvaluationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_code: str | None = Field(
        default=None, pattern=r"^P-[0-9a-f]{16}$", max_length=18
    )


class EvaluationComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation_ids: list[UUID] = Field(min_length=2, max_length=2)

    @model_validator(mode="after")
    def require_distinct_evaluations(self) -> EvaluationComparisonRequest:
        if self.evaluation_ids[0] == self.evaluation_ids[1]:
            raise ValueError("Selecciona dos evaluaciones diferentes.")
        return self


class EmbeddingIndexRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_size: int = Field(default=32, ge=1, le=128)


class SemanticSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_code: str = Field(pattern=r"^P-[0-9a-f]{16}$", max_length=18)
    query: str = Field(min_length=3, max_length=500)
    view: Literal["front", "left", "back", "right"] | None = None
    content_type: Literal["observation", "summary"] | None = None
    limit: int = Field(default=10, ge=1, le=20)


class AssistantChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_code: str = Field(pattern=r"^P-[0-9a-f]{16}$", max_length=18)
    question: str = Field(min_length=2, max_length=2000)
    evaluation_id: UUID | None = None
    conversation_id: UUID | None = None

    @field_validator("question")
    @classmethod
    def require_nonblank_question(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("La pregunta debe tener al menos dos caracteres.")
        return value


class DatasetSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    participant_id: str = Field(pattern=r"^P-[A-Za-z0-9_-]+$")
    consent_id: str = Field(min_length=1, max_length=100)
    protocol_version: str = Field(min_length=1, max_length=100)


class DatasetConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    participant_id: str = Field(pattern=r"^P-[A-Za-z0-9_-]+$")
    consent_form_version: str = Field(min_length=1, max_length=100)
    written_authorization_confirmed: bool

    @model_validator(mode="after")
    def require_written_authorization(self) -> DatasetConsentRequest:
        if self.written_authorization_confirmed is not True:
            raise ValueError(
                "Debe verificarse una autorización escrita antes de registrar el consentimiento."
            )
        return self


class DatasetCaptureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capture_quality_status: Literal[
        "usable", "repeat_requested", "not_assessable", "needs_review", "pending"
    ]
    orientation_confirmation_source: Literal[
        "participant", "operator", "not_confirmed"
    ]
    select_for_view: bool
    setup_measurement_status: Literal[
        "measured", "provisional", "not_recorded"
    ] = "not_recorded"
    camera_distance_m: float | None = Field(default=None, gt=0)
    camera_height_m: float | None = Field(default=None, gt=0)
    camera_pitch_deg: float | None = None
    camera_roll_deg: float | None = None
    lighting_note: str | None = Field(default=None, max_length=300)
    background_note: str | None = Field(default=None, max_length=300)
    clothing_or_occlusion_note: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def selected_capture_must_be_reviewed(self) -> DatasetCaptureRequest:
        if self.select_for_view and (
            self.capture_quality_status != "usable"
            or self.orientation_confirmation_source == "not_confirmed"
        ):
            raise ValueError(
                "Para seleccionar una vista se requiere calidad usable "
                "y orientación confirmada."
            )
        return self


def get_camera_service(request: Request) -> CameraService:
    return request.app.state.camera_service


def get_pose_service(request: Request) -> PoseService:
    return request.app.state.pose_service


def get_evaluation_service(request: Request) -> EvaluationService:
    return request.app.state.evaluation_service


def get_geometric_posture_evaluation_service(
    request: Request,
) -> GeometricPostureEvaluationService:
    return request.app.state.geometric_posture_evaluation_service


def get_posture_observation_service(
    request: Request,
) -> PostureObservationService:
    return request.app.state.posture_observation_service


def get_dataset_export_service(request: Request) -> DatasetExportService:
    return request.app.state.dataset_export_service


def _dataset_http_exception(error: Exception) -> HTTPException:
    if isinstance(error, DatasetSessionNotFoundError):
        return HTTPException(status_code=404, detail=str(error))
    if isinstance(error, DatasetSessionConflictError):
        return HTTPException(status_code=409, detail=str(error))
    if isinstance(error, DatasetExportValidationError):
        return HTTPException(status_code=422, detail=str(error))
    if isinstance(error, DatasetExportStorageError):
        return HTTPException(status_code=500, detail=str(error))
    return HTTPException(status_code=500, detail="Error inesperado del exportador.")


def create_app(settings: Settings | None = None) -> FastAPI:
    active_settings = settings or Settings.from_environment()
    evaluation_database = (
        EvaluationStore(active_settings.database_url)
        if active_settings.database_url
        else None
    )
    semantic_search_service = (
        SemanticSearchService(
            evaluation_database,
            embedding_cache_dir=active_settings.embedding_model_cache_dir,
        )
        if evaluation_database is not None
        else None
    )
    embedding_index_manager = (
        EmbeddingIndexManager(semantic_search_service)
        if semantic_search_service is not None
        else None
    )
    ollama_provider = OllamaLocalProvider(
        active_settings.assistant_ollama_url,
        active_settings.assistant_ollama_model,
        active_settings.assistant_ollama_timeout_seconds,
    )
    posture_assistant_service = (
        PostureAssistantService(
            evaluation_database,
            semantic_search_service,
            ollama_provider,
        )
        if evaluation_database is not None and semantic_search_service is not None
        else None
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        timeout = httpx.Timeout(active_settings.camera_timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout) as client:
            app.state.camera_service = CameraService(client, active_settings)
            pose_service = PoseService(active_settings.pose_model_path)
            app.state.pose_service = pose_service
            app.state.evaluation_service = EvaluationService(
                active_settings.evaluation_storage_dir
            )
            app.state.dataset_export_service = DatasetExportService(
                active_settings.dataset_storage_dir,
                pose_service,
                active_settings.pose_model_path,
                capture_software_version=APP_VERSION,
            )
            try:
                if evaluation_database is not None:
                    await asyncio.to_thread(evaluation_database.check_connection)
                    await asyncio.to_thread(
                        evaluation_database.import_legacy_evaluations,
                        active_settings.evaluation_storage_dir,
                        app.state.posture_observation_service,
                    )
                yield
            finally:
                await asyncio.to_thread(pose_service.close)
                if embedding_index_manager is not None:
                    await asyncio.to_thread(embedding_index_manager.close)
                if evaluation_database is not None:
                    evaluation_database.close()

    application = FastAPI(
        title="Posture AI API",
        description="Video, capturas y landmarks corporales del ESP32.",
        version=APP_VERSION,
        lifespan=lifespan,
    )
    application.state.evaluation_database = evaluation_database
    application.state.semantic_search_service = semantic_search_service
    application.state.embedding_index_manager = embedding_index_manager
    application.state.ollama_provider = ollama_provider
    application.state.posture_assistant_service = posture_assistant_service
    application.state.settings = active_settings
    application.state.geometric_posture_evaluation_service = (
        GeometricPostureEvaluationService()
    )
    application.state.posture_observation_service = PostureObservationService()

    @application.get("/", include_in_schema=False)
    async def index() -> Response:
        frontend_index = FRONTEND_DIST_DIR / "index.html"
        if frontend_index.is_file():
            return FileResponse(frontend_index, media_type="text/html")
        return HTMLResponse(INDEX_HTML)

    @application.get("/legacy", response_class=HTMLResponse, include_in_schema=False)
    async def legacy_index() -> HTMLResponse:
        return HTMLResponse(INDEX_HTML)

    @application.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/api/camera/status")
    async def camera_status(
        camera: Annotated[CameraService, Depends(get_camera_service)],
    ) -> dict[str, Any]:
        try:
            return await camera.get_status()
        except CameraServiceError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error

    @application.post("/api/camera/state")
    async def set_camera_state(
        payload: OperationalStateRequest,
        camera: Annotated[CameraService, Depends(get_camera_service)],
    ) -> dict[str, Any]:
        try:
            return await camera.set_operational_state(payload.state)
        except CameraStateControlUnavailableError as error:
            raise HTTPException(status_code=501, detail=str(error)) from error
        except CameraServiceError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error

    @application.get("/api/camera/capture")
    async def camera_capture(
        camera: Annotated[CameraService, Depends(get_camera_service)],
    ) -> Response:
        try:
            image = await camera.get_snapshot()
        except CameraServiceError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error
        return Response(
            content=image,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store"},
        )

    @application.get("/api/camera/pose")
    async def camera_pose(
        camera: Annotated[CameraService, Depends(get_camera_service)],
        pose: Annotated[PoseService, Depends(get_pose_service)],
    ) -> dict[str, Any]:
        try:
            image = await camera.get_snapshot()
            return await asyncio.to_thread(pose.detect, image)
        except CameraServiceError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error
        except PoseModelUnavailableError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        except PoseServiceError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error

    @application.post(
        "/api/dataset/consents",
        status_code=status.HTTP_201_CREATED,
    )
    async def create_dataset_consent(
        payload: DatasetConsentRequest,
        exporter: Annotated[
            DatasetExportService, Depends(get_dataset_export_service)
        ],
    ) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(
                exporter.create_consent_record,
                payload.participant_id,
                payload.consent_form_version,
                payload.written_authorization_confirmed,
            )
        except (
            DatasetExportValidationError,
            DatasetSessionNotFoundError,
            DatasetSessionConflictError,
            DatasetExportStorageError,
        ) as error:
            raise _dataset_http_exception(error) from error

    @application.post(
        "/api/dataset/sessions",
        status_code=status.HTTP_201_CREATED,
    )
    async def create_dataset_session(
        payload: DatasetSessionRequest,
        exporter: Annotated[
            DatasetExportService, Depends(get_dataset_export_service)
        ],
    ) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(
                exporter.create_session,
                payload.participant_id,
                payload.consent_id,
                payload.protocol_version,
            )
        except (
            DatasetExportValidationError,
            DatasetSessionNotFoundError,
            DatasetSessionConflictError,
            DatasetExportStorageError,
        ) as error:
            raise _dataset_http_exception(error) from error

    @application.get("/api/dataset/sessions/{session_id}")
    async def get_dataset_session(
        session_id: str,
        exporter: Annotated[
            DatasetExportService, Depends(get_dataset_export_service)
        ],
    ) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(exporter.get_session, session_id)
        except (
            DatasetExportValidationError,
            DatasetSessionNotFoundError,
            DatasetSessionConflictError,
            DatasetExportStorageError,
        ) as error:
            raise _dataset_http_exception(error) from error

    @application.post(
        "/api/dataset/sessions/{session_id}/captures/{view}",
        status_code=status.HTTP_201_CREATED,
    )
    async def capture_dataset_view(
        session_id: str,
        view: str,
        payload: DatasetCaptureRequest,
        camera: Annotated[CameraService, Depends(get_camera_service)],
        exporter: Annotated[
            DatasetExportService, Depends(get_dataset_export_service)
        ],
    ) -> dict[str, Any]:
        capture_metadata = payload.model_dump()
        capture_metadata["capture_software_version"] = APP_VERSION
        try:
            device_status = await camera.get_status()
        except CameraServiceError as error:
            LOGGER.warning(
                "No se pudo consultar la versión/modelo reportado por la cámara: %s",
                error,
            )
            device_status = {}
        camera_model = device_status.get("camera")
        capture_metadata["camera_model"] = (
            camera_model.strip()
            if isinstance(camera_model, str) and camera_model.strip()
            else None
        )
        firmware_version = device_status.get(
            "firmware_version", device_status.get("firmwareVersion")
        )
        capture_metadata["firmware_version"] = (
            firmware_version.strip()
            if isinstance(firmware_version, str) and firmware_version.strip()
            else None
        )
        try:
            await asyncio.to_thread(
                exporter.validate_capture_request,
                session_id,
                view,
                capture_metadata,
            )
        except (
            DatasetExportValidationError,
            DatasetSessionNotFoundError,
            DatasetSessionConflictError,
            DatasetExportStorageError,
        ) as error:
            raise _dataset_http_exception(error) from error

        try:
            image_bytes = await camera.get_snapshot()
        except CameraServiceError as error:
            capture_error_code = (
                "camera_timeout"
                if isinstance(error, CameraUnavailableError)
                else "invalid_jpeg"
                if isinstance(error, InvalidCameraResponseError)
                else "other"
            )
            try:
                failed_capture = await asyncio.to_thread(
                    exporter.record_capture_failure,
                    session_id,
                    view,
                    capture_metadata,
                    capture_error_code,
                )
            except (
                DatasetExportValidationError,
                DatasetSessionNotFoundError,
                DatasetSessionConflictError,
                DatasetExportStorageError,
            ) as export_error:
                raise _dataset_http_exception(export_error) from export_error
            LOGGER.warning(
                "Dataset capture failed and was recorded (%s).",
                failed_capture["capture_error_code"],
            )
            raise HTTPException(
                status_code=502,
                detail={
                    "message": str(error),
                    "capture_id": failed_capture["capture_id"],
                    "attempt": failed_capture["attempt"],
                    "capture_status": failed_capture["capture_status"],
                    "capture_error_code": failed_capture["capture_error_code"],
                },
            ) from error

        try:
            return await asyncio.to_thread(
                exporter.capture,
                session_id,
                view,
                capture_metadata,
                image_bytes,
            )
        except (
            DatasetExportValidationError,
            DatasetSessionNotFoundError,
            DatasetSessionConflictError,
            DatasetExportStorageError,
        ) as error:
            raise _dataset_http_exception(error) from error

    @application.post("/api/dataset/sessions/{session_id}/close")
    async def close_dataset_session(
        session_id: str,
        exporter: Annotated[
            DatasetExportService, Depends(get_dataset_export_service)
        ],
    ) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(exporter.close_session, session_id)
        except (
            DatasetExportValidationError,
            DatasetSessionNotFoundError,
            DatasetSessionConflictError,
            DatasetExportStorageError,
        ) as error:
            raise _dataset_http_exception(error) from error

    @application.post(
        "/api/evaluations", status_code=status.HTTP_201_CREATED
    )
    async def create_evaluation(
        request: Request,
        evaluations: Annotated[
            EvaluationService, Depends(get_evaluation_service)
        ],
        payload: InteractiveEvaluationRequest | None = None,
    ) -> dict[str, Any]:
        try:
            created = await asyncio.to_thread(evaluations.create)
            database: EvaluationStore | None = request.app.state.evaluation_database
            subject_code = payload.subject_code if payload else None
            if subject_code and database is None:
                await asyncio.to_thread(evaluations.delete, created["id"])
                raise HTTPException(
                    status_code=503,
                    detail="La reutilización de sujetos requiere PostgreSQL.",
                )
            if database is not None:
                try:
                    created["subject_code"] = await asyncio.to_thread(
                        database.create_capture_session,
                        created["id"],
                        created,
                        subject_code,
                    )
                except SubjectNotFoundError as error:
                    await asyncio.to_thread(evaluations.delete, created["id"])
                    raise HTTPException(status_code=404, detail=str(error)) from error
                except EvaluationPersistenceError as error:
                    await asyncio.to_thread(evaluations.delete, created["id"])
                    raise HTTPException(status_code=503, detail=str(error)) from error
            return created
        except EvaluationStorageError as error:
            raise HTTPException(status_code=500, detail=str(error)) from error

    @application.get("/api/evaluations/{evaluation_id}")
    async def get_evaluation(
        evaluation_id: str,
        request: Request,
        evaluations: Annotated[
            EvaluationService, Depends(get_evaluation_service)
        ],
        pose: Annotated[PoseService, Depends(get_pose_service)],
        geometric_evaluator: Annotated[
            GeometricPostureEvaluationService,
            Depends(get_geometric_posture_evaluation_service),
        ],
        observation_service: Annotated[
            PostureObservationService,
            Depends(get_posture_observation_service),
        ],
    ) -> dict[str, Any]:
        pose_results: dict[str, dict[str, Any]] | None = None
        detector_version: str | None = None

        async def add_observations(result: dict[str, Any]) -> dict[str, Any]:
            result["posture_observations"] = observation_service.generate(
                result["posture_evaluation"],
                posture_evaluation_available=(
                    result["posture_evaluation_available"] is True
                ),
            )
            database: EvaluationStore | None = request.app.state.evaluation_database
            if (
                database is not None
                and result.get("capture_session_complete") is True
                and result.get("posture_evaluation_available") is True
            ):
                report = result["posture_evaluation"]
                persisted = await asyncio.to_thread(
                    database.persist_evaluation,
                    evaluation_id,
                    {**evaluation, "posture_evaluation": report},
                    report,
                    result["posture_observations"],
                    request.app.state.settings.evaluation_storage_dir,
                    pose_results=pose_results,
                    detector_version=detector_version,
                )
                result.update(persisted)
            return result

        try:
            database: EvaluationStore | None = request.app.state.evaluation_database
            if database is not None:
                historical = await asyncio.to_thread(
                    database.get_current_detail,
                    evaluation_id,
                    request.app.state.settings.evaluation_storage_dir,
                    geometric_evaluator.threshold_configuration(),
                )
                if historical is not None:
                    return historical
            evaluation = await asyncio.to_thread(
                evaluations.get, evaluation_id
            )
            if not evaluation["capture_session_complete"]:
                missing_views = set(VIEWS) - set(evaluation["captures"])
                report = await asyncio.to_thread(
                    geometric_evaluator.evaluate,
                    {},
                    capture_session_complete=False,
                    unavailable_reasons={
                        view: "No hay una fotografía guardada para esta vista."
                        for view in missing_views
                    },
                )
                return await add_observations({
                    **evaluation,
                    "capture_session_complete": False,
                    "posture_evaluation_status": "not_assessable",
                    "posture_evaluation_available": False,
                    "posture_evaluation": report,
                })

            images: dict[str, bytes] = {}
            source_hashes: dict[str, str] = {}
            unavailable_reasons: dict[str, str] = {}
            for view in VIEWS:
                try:
                    capture_path = await asyncio.to_thread(
                        evaluations.get_capture, evaluation_id, view
                    )
                    image_bytes = await asyncio.to_thread(
                        capture_path.read_bytes
                    )
                except (EvaluationStorageError, OSError):
                    unavailable_reasons[view] = (
                        "No se pudo leer la fotografía guardada para esta vista."
                    )
                    continue
                images[view] = image_bytes
                source_hashes[view] = hashlib.sha256(image_bytes).hexdigest()

            if unavailable_reasons:
                report = await asyncio.to_thread(
                    geometric_evaluator.evaluate,
                    {},
                    capture_session_complete=False,
                    unavailable_reasons=unavailable_reasons,
                )
                return await add_observations({
                    **evaluation,
                    "capture_session_complete": False,
                    "posture_evaluation_status": "not_assessable",
                    "posture_evaluation_available": False,
                    "posture_evaluation": report,
                })

            cached_report = evaluation.get("posture_evaluation")
            if (
                isinstance(cached_report, dict)
                and cached_report.get("method") == "geometric_heuristic_v3"
                and cached_report.get("capture_session_complete") is True
                and cached_report.get("thresholds")
                == geometric_evaluator.threshold_configuration()
                and cached_report.get("source_sha256") == source_hashes
                and cached_report.get("posture_evaluation_status")
                in {"ready", "needs_review", "not_assessable"}
            ):
                return await add_observations({
                    **evaluation,
                    "capture_session_complete": True,
                    "posture_evaluation_available": True,
                    "posture_evaluation_status": (
                        cached_report["posture_evaluation_status"]
                    ),
                    "posture_evaluation": cached_report,
                })

            pose_results = {}
            for view in VIEWS:
                try:
                    pose_results[view] = await asyncio.to_thread(
                        pose.detect, images[view]
                    )
                except InvalidPoseImageError:
                    pose_results[view] = {
                        "pose_detected": False,
                        "landmarks": [],
                    }
                    unavailable_reasons[view] = (
                        "La fotografía guardada no se pudo decodificar."
                    )

            report = await asyncio.to_thread(
                geometric_evaluator.evaluate,
                pose_results,
                capture_session_complete=True,
                unavailable_reasons=unavailable_reasons,
            )
            report["source_sha256"] = source_hashes
            await asyncio.to_thread(
                evaluations.save_posture_evaluation,
                evaluation_id,
                report,
            )
            if request.app.state.evaluation_database is not None:
                detector_version = await asyncio.to_thread(
                    lambda: pose.detector_version
                )
            return await add_observations({
                **evaluation,
                "capture_session_complete": True,
                "posture_evaluation_available": True,
                "posture_evaluation_status": (
                    report["posture_evaluation_status"]
                ),
                "posture_evaluation": report,
            })
        except EvaluationNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except EvaluationConflictError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except EvaluationStorageError as error:
            raise HTTPException(status_code=500, detail=str(error)) from error
        except PoseModelUnavailableError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        except PoseServiceError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.get("/api/evaluations/{evaluation_id}/photos")
    async def get_evaluation_photos(
        evaluation_id: UUID,
        request: Request,
        subject_code: str = Query(min_length=1, max_length=64),
    ) -> dict[str, Any]:
        database: EvaluationStore | None = request.app.state.evaluation_database
        if database is None:
            raise HTTPException(
                status_code=503,
                detail="La persistencia de evaluaciones no está disponible.",
            )
        try:
            photos = await asyncio.to_thread(
                database.get_evaluation_photos,
                str(evaluation_id),
                subject_code,
                request.app.state.settings.evaluation_storage_dir,
            )
            if photos is None:
                raise HTTPException(
                    status_code=404,
                    detail="No se encontró la evaluación solicitada.",
                )
            for photo in photos:
                photo["photo_url"] = (
                    f"/api/evaluations/{evaluation_id}/photos/{photo['view']}"
                    f"?subject_code={quote(subject_code, safe='')}"
                )
                if photo["landmarks_available"]:
                    for landmark in photo["landmarks"]:
                        landmark["name"] = POSE_LANDMARK_NAMES[landmark["id"]]
                    photo["connections"] = [
                        list(connection) for connection in POSE_CONNECTIONS
                    ]
                    photo["landmarks_message"] = None
                else:
                    photo["connections"] = []
                    if not photo["pose_snapshot_stored"]:
                        photo["landmarks_message"] = (
                            "Esta fotografía histórica no tiene landmarks almacenados."
                        )
                    elif not photo["pose_snapshot_available"]:
                        photo["landmarks_message"] = (
                            "Los landmarks guardados no coinciden con esta fotografía."
                        )
                    elif photo["pose_detected"] is False:
                        photo["landmarks_message"] = (
                            "No se detectó una pose en esta fotografía."
                        )
                    else:
                        photo["landmarks_message"] = (
                            "Los landmarks guardados no coinciden con esta fotografía."
                        )
            return {
                "evaluation_id": str(evaluation_id),
                "subject_code": subject_code,
                "photos": photos,
            }
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.get("/api/evaluations/{evaluation_id}/photos/{view}")
    async def get_historical_evaluation_photo(
        evaluation_id: UUID,
        view: str,
        request: Request,
        subject_code: str = Query(min_length=1, max_length=64),
    ) -> FileResponse:
        database: EvaluationStore | None = request.app.state.evaluation_database
        if database is None:
            raise HTTPException(
                status_code=503,
                detail="La persistencia de evaluaciones no está disponible.",
            )
        if view not in VIEWS:
            raise HTTPException(
                status_code=422,
                detail="La vista debe ser front, left, back o right.",
            )
        try:
            photo_path = await asyncio.to_thread(
                database.get_evaluation_photo_path,
                str(evaluation_id),
                view,
                subject_code,
                request.app.state.settings.evaluation_storage_dir,
            )
            if photo_path is None:
                raise HTTPException(
                    status_code=404,
                    detail="No se encontró la fotografía solicitada.",
                )
        except EvaluationPhotoVersionMismatchError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return FileResponse(
            photo_path,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store"},
        )

    @application.get("/api/evaluations")
    async def list_evaluations(
        request: Request,
        response: Response,
        evaluations: Annotated[
            EvaluationService, Depends(get_evaluation_service)
        ],
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ) -> list[dict[str, Any]]:
        try:
            database: EvaluationStore | None = request.app.state.evaluation_database
            if database is not None:
                results, total = await asyncio.to_thread(
                    database.list_evaluations, limit, offset
                )
                response.headers["X-Total-Count"] = str(total)
                response.headers["X-Limit"] = str(limit)
                response.headers["X-Offset"] = str(offset)
                return results
            results = await asyncio.to_thread(evaluations.list)
            response.headers["X-Total-Count"] = str(len(results))
            response.headers["X-Limit"] = str(limit)
            response.headers["X-Offset"] = str(offset)
            return results[offset:offset + limit]
        except EvaluationStorageError as error:
            raise HTTPException(status_code=500, detail=str(error)) from error
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.get("/api/subjects")
    async def list_subjects(
        request: Request,
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        database: EvaluationStore | None = request.app.state.evaluation_database
        if database is None:
            raise HTTPException(
                status_code=503,
                detail="La lista de sujetos requiere PostgreSQL.",
            )
        try:
            subjects, total = await asyncio.to_thread(
                database.list_subjects, limit, offset
            )
            return {
                "items": subjects,
                "limit": limit,
                "offset": offset,
                "total": total,
            }
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.get("/api/subjects/{subject_code}/evaluations")
    async def list_subject_evaluations(
        subject_code: str,
        request: Request,
        limit: int = Query(default=20, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        database: EvaluationStore | None = request.app.state.evaluation_database
        if database is None:
            raise HTTPException(
                status_code=503,
                detail="La persistencia PostgreSQL no está configurada.",
            )
        try:
            evaluations_page, total = await asyncio.to_thread(
                database.list_evaluations,
                limit,
                offset,
                subject_code,
                True,
            )
            return {
                "subject_code": subject_code,
                "items": evaluations_page,
                "limit": limit,
                "offset": offset,
                "total": total,
            }
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.post("/api/evaluations/compare")
    async def compare_evaluations(
        payload: EvaluationComparisonRequest,
        request: Request,
    ) -> dict[str, Any]:
        database: EvaluationStore | None = request.app.state.evaluation_database
        if database is None:
            raise HTTPException(
                status_code=503,
                detail="La comparación histórica requiere PostgreSQL.",
            )
        try:
            evaluations = await asyncio.to_thread(
                database.get_current_evaluations, payload.evaluation_ids
            )
            if len(evaluations) != 2:
                raise EvaluationNotFoundForComparisonError(
                    "No se encontraron ambas evaluaciones vigentes."
                )
            return EvaluationComparisonService().compare(evaluations)
        except EvaluationNotFoundForComparisonError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except EvaluationSubjectMismatchError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.get(
        "/api/subjects/{subject_code}/metrics/{metric_name}/evolution"
    )
    async def get_metric_evolution(
        subject_code: str,
        metric_name: str,
        request: Request,
        view: Literal["front", "left", "back", "right"],
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        database: EvaluationStore | None = request.app.state.evaluation_database
        if database is None:
            raise HTTPException(
                status_code=503,
                detail="La evolución histórica requiere PostgreSQL.",
            )
        try:
            evaluations, total = await asyncio.to_thread(
                database.get_subject_metric_history,
                subject_code,
                view,
                metric_name,
                limit,
                offset,
            )
            result = EvaluationComparisonService().metric_evolution(
                subject_code, view, metric_name, evaluations
            )
            result.update(limit=limit, offset=offset, total=total)
            return result
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.post(
        "/api/embeddings/generate", status_code=status.HTTP_202_ACCEPTED
    )
    async def generate_pending_embeddings(
        payload: EmbeddingIndexRequest,
        request: Request,
    ) -> dict[str, Any]:
        manager: EmbeddingIndexManager | None = (
            request.app.state.embedding_index_manager
        )
        if manager is None:
            raise HTTPException(
                status_code=503,
                detail="La indexación semántica requiere PostgreSQL.",
            )
        try:
            return {"job": manager.start(payload.batch_size)}
        except EmbeddingIndexAlreadyRunningError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @application.get("/api/embeddings/status")
    async def get_embedding_index_status(request: Request) -> dict[str, Any]:
        manager: EmbeddingIndexManager | None = (
            request.app.state.embedding_index_manager
        )
        if manager is None:
            raise HTTPException(
                status_code=503,
                detail="La indexación semántica requiere PostgreSQL.",
            )
        try:
            return await asyncio.to_thread(manager.status)
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.post("/api/observations/search")
    async def search_similar_observations(
        payload: SemanticSearchRequest,
        request: Request,
    ) -> dict[str, Any]:
        search_service: SemanticSearchService | None = (
            request.app.state.semantic_search_service
        )
        if search_service is None:
            raise HTTPException(
                status_code=503,
                detail="La búsqueda semántica requiere PostgreSQL.",
            )
        try:
            results = await asyncio.to_thread(
                search_service.search,
                payload.subject_code,
                payload.query,
                view=payload.view,
                content_type=payload.content_type,
                limit=payload.limit,
            )
            return {
                "subject_code": payload.subject_code,
                "query": payload.query,
                "items": results,
                "count": len(results),
                "similarity_disclaimer": (
                    "La similitud textual no representa similitud clínica "
                    "ni constituye un diagnóstico."
                ),
            }
        except EmbeddingModelUnavailableError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.get("/api/assistant/status")
    async def get_assistant_status(request: Request) -> dict[str, Any]:
        provider: OllamaLocalProvider = request.app.state.ollama_provider
        result = await provider.status()
        database: EvaluationStore | None = request.app.state.evaluation_database
        database_available = False
        if database is not None:
            try:
                await asyncio.to_thread(database.check_connection)
                database_available = True
            except EvaluationPersistenceError:
                database_available = False
        if not database_available:
            result.update(
                available=False,
                state=(
                    "database_unconfigured"
                    if database is None
                    else "database_unavailable"
                ),
                message=(
                    "Configura PostgreSQL para habilitar el contexto y el historial "
                    "del asistente."
                    if database is None
                    else "No se pudo conectar con PostgreSQL para recuperar el contexto."
                ),
            )
        return {
            **result,
            "database_available": database_available,
            "authentication_enabled": False,
        }

    @application.post("/api/assistant/chat")
    async def assistant_chat(
        payload: AssistantChatRequest,
        request: Request,
    ) -> dict[str, Any]:
        assistant: PostureAssistantService | None = (
            request.app.state.posture_assistant_service
        )
        if assistant is None:
            raise HTTPException(
                status_code=503,
                detail="El asistente requiere PostgreSQL y la búsqueda semántica.",
            )
        try:
            return await assistant.chat(
                subject_code=payload.subject_code,
                question=payload.question.strip(),
                evaluation_id=payload.evaluation_id,
                conversation_id=payload.conversation_id,
            )
        except SubjectNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except (
            AssistantEvaluationNotFoundError,
            AssistantConversationNotFoundError,
        ) as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except AssistantSubjectMismatchError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except AssistantModelTimeoutError as error:
            raise HTTPException(status_code=504, detail=str(error)) from error
        except AssistantModelUnavailableError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        except (
            AssistantGenerationError,
            AssistantResponseValidationError,
        ) as error:
            raise HTTPException(status_code=502, detail=str(error)) from error
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.get("/api/assistant/conversations")
    async def list_assistant_conversations(
        request: Request,
        subject_code: str = Query(pattern=r"^P-[0-9a-f]{16}$"),
        limit: int = Query(default=50, ge=1, le=100),
    ) -> dict[str, Any]:
        database: EvaluationStore | None = request.app.state.evaluation_database
        if database is None:
            raise HTTPException(
                status_code=503,
                detail="El historial del asistente requiere PostgreSQL.",
            )
        try:
            items = await asyncio.to_thread(
                database.list_assistant_conversations,
                subject_code,
                limit,
            )
            return {"subject_code": subject_code, "items": items, "count": len(items)}
        except SubjectNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.get("/api/assistant/conversations/{conversation_id}")
    async def get_assistant_conversation(
        conversation_id: UUID,
        request: Request,
        subject_code: str = Query(pattern=r"^P-[0-9a-f]{16}$"),
    ) -> dict[str, Any]:
        database: EvaluationStore | None = request.app.state.evaluation_database
        if database is None:
            raise HTTPException(
                status_code=503,
                detail="El historial del asistente requiere PostgreSQL.",
            )
        try:
            return await asyncio.to_thread(
                database.get_assistant_conversation,
                conversation_id,
                subject_code,
            )
        except AssistantConversationNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except AssistantSubjectMismatchError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.delete(
        "/api/assistant/conversations/{conversation_id}",
        status_code=status.HTTP_204_NO_CONTENT,
    )
    async def delete_assistant_conversation(
        conversation_id: UUID,
        request: Request,
        subject_code: str = Query(pattern=r"^P-[0-9a-f]{16}$"),
    ) -> Response:
        database: EvaluationStore | None = request.app.state.evaluation_database
        if database is None:
            raise HTTPException(
                status_code=503,
                detail="El historial del asistente requiere PostgreSQL.",
            )
        try:
            deleted = await asyncio.to_thread(
                database.delete_assistant_conversation,
                conversation_id,
                subject_code,
            )
            if not deleted:
                raise HTTPException(
                    status_code=404,
                    detail="No se encontró la conversación.",
                )
            return Response(status_code=status.HTTP_204_NO_CONTENT)
        except AssistantSubjectMismatchError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @application.post(
        "/api/evaluations/{evaluation_id}/captures/{view}"
    )
    async def capture_evaluation_view(
        evaluation_id: str,
        view: str,
        request: Request,
        camera: Annotated[CameraService, Depends(get_camera_service)],
        evaluations: Annotated[
            EvaluationService, Depends(get_evaluation_service)
        ],
    ) -> dict[str, Any]:
        try:
            evaluation = await asyncio.to_thread(
                evaluations.get, evaluation_id
            )
            if view not in VIEWS:
                raise InvalidEvaluationViewError(
                    "La vista debe ser front, left, back o right."
                )
            if view != evaluation["next_view"]:
                raise EvaluationConflictError(
                    f"La siguiente vista solicitada es {evaluation['next_view']}."
                )
            image = await camera.get_snapshot()
            result = await asyncio.to_thread(
                evaluations.save_capture, evaluation_id, view, image
            )
            database: EvaluationStore | None = request.app.state.evaluation_database
            if database is not None:
                capture_path = await asyncio.to_thread(
                    evaluations.get_capture, evaluation_id, view
                )
                await asyncio.to_thread(
                    database.record_photo,
                    evaluation_id,
                    view,
                    capture_path,
                    request.app.state.settings.evaluation_storage_dir,
                    result["captures"][view]["captured_at"],
                )
        except CameraServiceError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error
        except EvaluationNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except InvalidEvaluationViewError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except EvaluationConflictError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except EvaluationStorageError as error:
            raise HTTPException(status_code=500, detail=str(error)) from error
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        result["capture_url"] = (
            f"/api/evaluations/{evaluation_id}/captures/{view}"
        )
        return result

    @application.get(
        "/api/evaluations/{evaluation_id}/captures/{view}"
    )
    async def get_evaluation_capture(
        evaluation_id: str,
        view: str,
        request: Request,
        evaluations: Annotated[
            EvaluationService, Depends(get_evaluation_service)
        ],
    ) -> FileResponse:
        try:
            try:
                capture_path = await asyncio.to_thread(
                    evaluations.get_capture, evaluation_id, view
                )
            except EvaluationNotFoundError:
                database: EvaluationStore | None = (
                    request.app.state.evaluation_database
                )
                if database is None:
                    raise
                capture_path = await asyncio.to_thread(
                    database.get_photo_path,
                    evaluation_id,
                    view,
                    request.app.state.settings.evaluation_storage_dir,
                )
                if capture_path is None:
                    raise EvaluationNotFoundError(
                        "La captura solicitada todavía no existe."
                    )
        except EvaluationNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except InvalidEvaluationViewError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except EvaluationStorageError as error:
            raise HTTPException(status_code=500, detail=str(error)) from error
        except EvaluationPersistenceError as error:
            raise HTTPException(status_code=503, detail=str(error)) from error
        return FileResponse(
            capture_path,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store"},
        )

    @application.delete(
        "/api/evaluations/{evaluation_id}",
        status_code=status.HTTP_204_NO_CONTENT,
    )
    async def delete_evaluation(
        evaluation_id: str,
        request: Request,
        evaluations: Annotated[
            EvaluationService, Depends(get_evaluation_service)
        ],
    ) -> Response:
        database: EvaluationStore | None = request.app.state.evaluation_database
        staged: tuple[Any, Any] | None = None
        try:
            if database is None:
                await asyncio.to_thread(evaluations.delete, evaluation_id)
            else:
                try:
                    staged = await asyncio.to_thread(
                        evaluations.stage_delete, evaluation_id
                    )
                except EvaluationNotFoundError:
                    staged = None
                deleted_from_database = await asyncio.to_thread(
                    database.delete_session, evaluation_id
                )
                if not deleted_from_database and staged is None:
                    raise EvaluationNotFoundError("La evaluación no existe.")
                if staged is not None:
                    await asyncio.to_thread(
                        evaluations.finalize_staged_delete, staged[1]
                    )
        except EvaluationNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except EvaluationStorageError as error:
            raise HTTPException(status_code=500, detail=str(error)) from error
        except EvaluationPersistenceError as error:
            if staged is not None:
                await asyncio.to_thread(
                    evaluations.restore_staged_delete, staged[0], staged[1]
                )
            raise HTTPException(status_code=503, detail=str(error)) from error
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @application.get("/api/camera/stream")
    async def camera_stream(
        camera: Annotated[CameraService, Depends(get_camera_service)],
    ) -> StreamingResponse:
        try:
            capture = await asyncio.to_thread(camera.open_stream)
        except CameraServiceError:
            LOGGER.warning(
                "No se pudo abrir el stream MJPEG; se usará la captura periódica."
            )
            try:
                first_frame = await camera.get_snapshot()
            except CameraServiceError as snapshot_error:
                raise HTTPException(
                    status_code=502, detail=str(snapshot_error)
                ) from snapshot_error
            return StreamingResponse(
                camera.iter_snapshot_frames(first_frame),
                media_type="multipart/x-mixed-replace; boundary=frame",
                headers={
                    "Cache-Control": "no-store",
                    "X-Video-Mode": "snapshot-fallback",
                },
            )
        return StreamingResponse(
            camera.iter_mjpeg_frames(capture),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers={"Cache-Control": "no-store", "X-Video-Mode": "opencv"},
        )

    frontend_assets = FRONTEND_DIST_DIR / "assets"
    if frontend_assets.is_dir():
        application.mount(
            "/assets",
            StaticFiles(directory=str(frontend_assets)),
            name="frontend-assets",
        )

    @application.get("/{path:path}", include_in_schema=False)
    async def frontend_route(path: str) -> Response:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="No se encontró la ruta.")
        frontend_root = FRONTEND_DIST_DIR.resolve()
        requested_file = (frontend_root / path).resolve()
        if frontend_root not in requested_file.parents:
            raise HTTPException(status_code=404, detail="No se encontró el archivo.")
        if requested_file.is_file():
            return FileResponse(requested_file)
        frontend_index = frontend_root / "index.html"
        if frontend_index.is_file():
            return FileResponse(frontend_index, media_type="text/html")
        raise HTTPException(status_code=404, detail="No se encontró la ruta.")

    return application


app = create_app()
