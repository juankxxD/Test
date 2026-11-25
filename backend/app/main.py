from __future__ import annotations

import asyncio
import hashlib
import logging
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse

from app.config import Settings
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
from app.services.geometric_posture_evaluation_service import (
    GeometricPostureEvaluationService,
)
from app.services.posture_observation_service import PostureObservationService
from app.services.pose_service import (
    InvalidPoseImageError,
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
    .evaluation-photo h4, .evaluation-view h4 { margin: 0 0 8px; }
    .evaluation-metric { margin-top: 10px; padding-top: 10px;
                         border-top: 1px solid #26334d; }
    .evaluation-metric p, .evaluation-view p { margin: 6px 0; color: #cbd5e1; }
    .evaluation-meta { color: #cbd5e1; }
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
        <p id="posture-evaluation-state"></p>
        <ul id="evaluation-summary"></ul>
        <h4>Fotografías capturadas</h4>
        <div id="evaluation-photos" class="evaluation-photos"></div>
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
    const ledStatus = document.getElementById("led-status");
    const evaluationReport = document.getElementById("evaluation-report");
    let captureAudioContext = null;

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

    async function refreshEvaluations() {
      try {
        const evaluations = await requestJson("/api/evaluations");
        savedEvaluations.replaceChildren();
        if (evaluations.length === 0) {
          savedEvaluations.textContent = "Todavía no hay evaluaciones guardadas.";
          return;
        }
        for (const evaluation of evaluations) {
          const row = document.createElement("p");
          const label = document.createElement("span");
          label.textContent = evaluation.id + " · " +
            Object.keys(evaluation.captures).length + "/4 vistas · " +
            evaluation.status;
          const resumeButton = document.createElement("button");
          resumeButton.type = "button";
          resumeButton.textContent = "Abrir";
          resumeButton.addEventListener("click", async () => {
            try {
              await enableCaptureSound();
              showEvaluation(await requestJson("/api/evaluations/" + evaluation.id));
              await setDeviceState("processing");
              updatePose();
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
      } catch (error) {
        savedEvaluations.textContent =
          "No se pudieron cargar las evaluaciones: " + error.message;
      }
    }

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
        const data = await requestJson("/api/evaluations", { method: "POST" });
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
    refreshEvaluations();
    updatePose();
    setInterval(updatePose, 2000);
  </script>
</body>
</html>
"""
LOGGER = logging.getLogger(__name__)
APP_VERSION = "0.1.0"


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
                yield
            finally:
                await asyncio.to_thread(pose_service.close)

    application = FastAPI(
        title="Posture AI API",
        description="Video, capturas y landmarks corporales del ESP32.",
        version=APP_VERSION,
        lifespan=lifespan,
    )
    application.state.geometric_posture_evaluation_service = (
        GeometricPostureEvaluationService()
    )
    application.state.posture_observation_service = PostureObservationService()

    @application.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def index() -> HTMLResponse:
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
        evaluations: Annotated[
            EvaluationService, Depends(get_evaluation_service)
        ],
    ) -> dict[str, Any]:
        try:
            return await asyncio.to_thread(evaluations.create)
        except EvaluationStorageError as error:
            raise HTTPException(status_code=500, detail=str(error)) from error

    @application.get("/api/evaluations/{evaluation_id}")
    async def get_evaluation(
        evaluation_id: str,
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
        def add_observations(result: dict[str, Any]) -> dict[str, Any]:
            result["posture_observations"] = observation_service.generate(
                result["posture_evaluation"],
                posture_evaluation_available=(
                    result["posture_evaluation_available"] is True
                ),
            )
            return result

        try:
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
                return add_observations({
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
                return add_observations({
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
                return add_observations({
                    **evaluation,
                    "capture_session_complete": True,
                    "posture_evaluation_available": True,
                    "posture_evaluation_status": (
                        cached_report["posture_evaluation_status"]
                    ),
                    "posture_evaluation": cached_report,
                })

            pose_results: dict[str, dict[str, Any]] = {}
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
            return add_observations({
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

    @application.get("/api/evaluations")
    async def list_evaluations(
        evaluations: Annotated[
            EvaluationService, Depends(get_evaluation_service)
        ],
    ) -> list[dict[str, Any]]:
        try:
            return await asyncio.to_thread(evaluations.list)
        except EvaluationStorageError as error:
            raise HTTPException(status_code=500, detail=str(error)) from error

    @application.post(
        "/api/evaluations/{evaluation_id}/captures/{view}"
    )
    async def capture_evaluation_view(
        evaluation_id: str,
        view: str,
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
        evaluations: Annotated[
            EvaluationService, Depends(get_evaluation_service)
        ],
    ) -> FileResponse:
        try:
            capture_path = await asyncio.to_thread(
                evaluations.get_capture, evaluation_id, view
            )
        except EvaluationNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except InvalidEvaluationViewError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except EvaluationStorageError as error:
            raise HTTPException(status_code=500, detail=str(error)) from error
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
        evaluations: Annotated[
            EvaluationService, Depends(get_evaluation_service)
        ],
    ) -> Response:
        try:
            await asyncio.to_thread(evaluations.delete, evaluation_id)
        except EvaluationNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except EvaluationStorageError as error:
            raise HTTPException(status_code=500, detail=str(error)) from error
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

    return application


app = create_app()
