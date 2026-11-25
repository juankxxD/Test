# Instrucciones para GitHub Copilot — Posture AI

> Ubicación en el repositorio: `.github/copilot-instructions.md`
> Copilot lee este archivo automáticamente en cada conversación del repositorio.
> Contexto completo del proyecto: `docs/PROJECT.md` (documento maestro).

## 1. Qué es este proyecto

**Posture AI** es un prototipo académico de evaluación postural asistido por visión artificial.
Una ESP32-S3 con cámara OV5640 captura a una persona **de pie** desde **cuatro vistas**
(frente, izquierda, atrás, derecha) y un backend Python analiza las imágenes:
MediaPipe Pose → características geométricas → clasificador → informe + estado del LED RGB.

- **No es un dispositivo médico.** Nunca generes textos, nombres de variables, mensajes de UI ni
  documentación que hablen de "diagnóstico", "enfermedad" o "patología". Usa "evaluación orientativa",
  "desviación", "observación".
- La modalidad principal es **de pie**. La modalidad **sentado** es futura y debe poder añadirse
  sin mezclar umbrales ni modelos con los de pie.

## 2. Idioma y estilo

- Responde y comenta en **español**.
- Identificadores de código (variables, funciones, clases, endpoints, campos JSON) en **inglés**.
- Mensajes visibles al usuario final en español.
- Commits en formato Conventional Commits (`feat:`, `fix:`, `refactor:`, `docs:`, `test:`, `chore:`).
- Prefiere cambios pequeños y revisables. Explica brevemente el porqué de cada refactor.

## 3. Estructura del repositorio

```
PostureAI/
├── firmware/esp32-camera/   # PlatformIO + Arduino (C++)
│   ├── platformio.ini
│   ├── src/                 # main.cpp y módulos
│   └── include/secrets.h    # NO versionar (ver sección 8)
├── backend/                 # Python (FastAPI)
│   ├── app/{main.py, api/, services/, models/, schemas/, storage/}
│   ├── tests/
│   └── requirements.txt
├── dataset/{raw, processed, annotations}
├── training/{notebooks, train.py, evaluate.py, models}
└── docs/
```

Si la estructura real difiere, propón el ajuste antes de mover archivos.

## 4. Hardware — NO MODIFICAR sin verificar

Estos valores fueron probados en la placa real. **No los cambies** ni "optimices" los pines.

- Placa: ESP32-S3-WROOM (`esp32-s3-devkitm-1`), PSRAM 8 MB, CPU 240 MHz.
- Cámara OV5640 integrada (PID `0x5640`). Resolución probada: 640×480 (VGA), JPEG.
- Pines de cámara: PWDN −1, RESET −1, XCLK 15, SIOD 4, SIOC 5,
  Y2 11, Y3 9, Y4 8, Y5 10, Y6 12, Y7 18, Y8 17, Y9 16, VSYNC 6, HREF 7, PCLK 13.
- LED RGB integrado: GPIO 48, NeoPixel, vía `neopixelWrite(48, r, g, b)`.
- Plataforma: Espressif32 7.1.3, framework Arduino, monitor serial a 115200.

## 5. Firmware (C++ / PlatformIO)

### Estado actual
Firmware modular con inicialización de cámara, Wi-Fi, servidores HTTP en el puerto 80
(`/`, `/posture`, `/status`, `/capture`), servidor MJPEG en el puerto 81 (`/stream`),
interfaz en `include/web_ui.h` y simulación disponible solo en el entorno explícito
`esp32-s3-devkitm-1-simulation`.

### Reglas para código nuevo y refactor
1. **Separar en módulos** dentro de `src/`: `camera`, `wifi_manager`, `led`, `posture_state`,
   `http_server`, `web_ui`. `main.cpp` solo orquesta `setup()`/`loop()`.
2. **Estados con `enum class`** (`PostureState`) y una tabla/función que mapee estado → mensaje, color LED
   y nombre de cadena. Eliminar la cadena de `if/else if` sobre `String`.
3. **Los estados operativos y los resultados posturales son cosas distintas** (ver sección 7).
   El firmware debe poder representar los estados operativos: `initializing`, `waiting`, `no_person`,
   `too_close`, `too_far`, `wrong_orientation`, `poor_quality`, `capturing`, `processing`,
   `completed`, `error`, y los resultados `acceptable`, `mild_deviation`, `marked_deviation`, `uncertain`.
4. **`too_close` y `too_far` deben tener colores LED distintos** (hoy comparten el mismo). Mantener la
   tabla de colores en un solo lugar y consistente con la interfaz web. El color nunca sustituye
   al mensaje textual.
5. **Credenciales fuera del código:** leer `WIFI_SSID` / `WIFI_PASSWORD` desde `include/secrets.h`
   (en `.gitignore`) y ofrecer `secrets.example.h` versionado.
6. **Cambiar estado con `POST`**, no con `GET /posture?state=...`. Dejar `GET /posture` solo para consulta.
   La ruta de simulación debe poder desactivarse con un flag de compilación (`-DENABLE_STATE_SIMULATION`).
7. **Endpoint de captura:** añadir `GET /capture` que devuelva un único JPEG (snapshot) para que el
   backend pida una foto por vista sin consumir el stream completo.
8. **JSON seguro:** construir las respuestas con **ArduinoJson** en lugar de concatenar `String`
   (evita JSON inválido por comillas y fragmentación de heap).
9. **HTML/CSS/JS fuera de `main.cpp`:** moverlo a `data/` (LittleFS) o a un archivo `.h`/`.cpp` en `PROGMEM`.
10. **Wi-Fi robusto:** no bloquear indefinidamente; reintentos con backoff, reconexión automática en `loop()`,
    mDNS (`posture-ai.local`) para no depender de la IP DHCP.
11. **Concurrencia del stream:** el stream MJPEG debe manejar desconexión de clientes sin dejar
    buffers de frame sin devolver (`esp_camera_fb_return` siempre). Considerar límite de clientes.
12. Evitar `delay()` largos en `loop()`; usar `millis()` para tareas periódicas.
13. Logs por `Serial` con prefijo de módulo (`[CAM]`, `[WIFI]`, `[HTTP]`) y niveles; sin datos sensibles.
14. Comprobar que cada cambio **compila** con `pio run` antes de proponerlo como terminado.
15. Los datos delicados como nombre del wifi, contraseña, token o IP del backend **no deben estar en el diff**. Si se exponen, propon
    moverlos a `secrets.h` y rotarlos.

## 6. Backend (Python)

### Stack
Python 3.11+, **FastAPI + Uvicorn**, **OpenCV**, **NumPy**, **MediaPipe Pose Landmarker**,
**scikit-learn** (Random Forest), **XGBoost** (opcional, comparación), **SQLite** o CSV al inicio.
Gestión de dependencias con `requirements.txt` (o `pyproject.toml`) y entorno virtual.

### Convenciones
- Tipado estático completo (`mypy`-friendly), **Pydantic v2** para esquemas de entrada/salida.
- Formato y lint con **ruff** (+ `ruff format`); pruebas con **pytest**.
- Arquitectura por capas: `api/` (rutas finas) → `services/` (lógica) → `models/` / `storage/`.
  Las rutas **no** contienen lógica de visión ni de ML.
- Servicios previstos: `camera_service.py` (leer stream/snapshot del ESP32), `pose_service.py`
  (MediaPipe), `feature_service.py` (ángulos/distancias/simetrías), `evaluation_service.py`
  (reglas + clasificador).
- Configuración por variables de entorno (`.env`, con `pydantic-settings`); nada hardcodeado
  (IP del ESP32, rutas, umbrales).
- Manejo explícito de errores: timeouts al conectar con el ESP32, stream caído, cuerpo no detectado.
  Usar excepciones propias y respuestas HTTP coherentes.
- Funciones puras y testeables para la geometría (sin I/O). Tests con imágenes/landmarks de ejemplo.
- Logging estructurado (`logging`), no `print`.

### API inicial implementada

La API en `backend/app/` incluye una verificación de disponibilidad, estado
de cámara, snapshot JPEG y stream MJPEG. El análisis y las sesiones de
evaluación aún no están implementados.

| Método | Ruta | Propósito |
|---|---|---|
| GET | `/api/health` | Disponibilidad |
| GET | `/api/camera/status` | Estado informado por la ESP32 |
| GET | `/api/camera/capture` | Snapshot JPEG |
| GET | `/api/camera/stream` | Stream leído con OpenCV |

Las rutas para sesiones, análisis e informes siguen pendientes.

La evaluación **no puede continuar** si falta una vista obligatoria o la imagen no permite
detectar suficientemente el cuerpo.

## 7. Dominio: estados, calidad y evaluación

- **Estados operativos ≠ clases posturales.** `no_person` no es "postura incorrecta": significa
  datos insuficientes. Nunca mezclar ambos conjuntos en un mismo enum.
- Antes de capturar cada vista, validar: cuerpo completo en encuadre, cabeza y pies visibles,
  persona centrada, orientación compatible con la vista pedida, iluminación, nitidez,
  landmarks con visibilidad suficiente y sin oclusiones importantes.
- **El sistema debe poder abstenerse** (`uncertain`) cuando los datos no sean confiables.
- Las características se **normalizan** respecto a dimensiones corporales (p. ej. ancho de hombros,
  altura del torso). **No usar píxeles absolutos** como característica.
- Características por vista:
  - Frontal/posterior: diferencia de altura de hombros y caderas, inclinación de línea de hombros y pelvis,
    alineación aparente de rodillas y tobillos.
  - Laterales: alineación oreja–hombro–cadera–rodilla–tobillo, inclinación del tronco,
    cabeza adelantada respecto al torso.
- **No inventes umbrales ni los presentes como estándares clínicos.** Déjalos como constantes
  configurables, con comentario `TODO(umbral): definir con bibliografía/asesoría y validar con datos`.
- Primera versión: reglas geométricas transparentes (línea base) + clasificador supervisado + reglas de calidad.

## 8. Seguridad y privacidad (obligatorio)

- **Nunca** escribas contraseñas, SSID reales, tokens ni IPs privadas fijas en código o ejemplos.
  Usa `secrets.h` / `.env` (ambos en `.gitignore`) y archivos `*.example`.
- Si ves una credencial en el código, señálalo y propón moverla; recuerda que debe **rotarse**
  si ya estuvo expuesta.
- Proteger endpoints antes de permitir que otros dispositivos cambien estados o envíen capturas
  (token simple o API key como mínimo).
- Identificadores de participantes **seudónimos**. No guardar imágenes identificables si no son
  necesarias; preferir guardar solo landmarks/características. Definir retención y acceso.
- Las fotografías de participantes requieren **consentimiento informado**.
- Registrar versión del dataset, del modelo y de los criterios usados.

## 9. Dataset y ML

- Un registro = una captura + una vista + un participante.
  Campos: `session_id`, `participant_id`, `posture_mode`, `view`, `landmarks`, `features`, `label`,
  `capture_quality`, `annotation_source`, `created_at`.
- Etiquetas: `acceptable`, `mild_deviation`, `marked_deviation`, `uncertain`.
  Se asignan según un protocolo documentado, **no** por apariencia subjetiva.
- **Dividir train/val/test por participante**, nunca solo por imagen (evita fuga de datos).
- Modelos: Random Forest primero; XGBoost para comparar; reglas geométricas como línea base.
  No asumir que un modelo es mejor sin métricas.
- Reportar accuracy, precision, recall, F1, matriz de confusión y métricas **por clase y por vista**.
  Con clases desbalanceadas, no usar accuracy como única métrica.
- La salida del modelo incluye: clase, confianza, vista, características relevantes e indicador de
  incertidumbre. Una confianza alta **no** equivale a certeza clínica.
- No entrenar hasta validar la captura, los landmarks y el protocolo de etiquetado.

## 10. Hoja de ruta (en orden)

1. **Fase 2 — Backend y video:** crear `backend/`, entorno virtual, FastAPI, leer el stream/snapshot
   del ESP32 con OpenCV, mostrar fotogramas, manejar errores de conexión. *(Siguiente paso inmediato.)*
2. **Fase 3 — Detección corporal:** integrar MediaPipe Pose, dibujar landmarks, verificar cuerpo completo
   en las cuatro orientaciones, definir umbrales de visibilidad.
3. **Fase 4 — Protocolo de captura:** sesiones, guía por vista, validación y guardado de cada captura.
4. **Fase 5 — Dataset y criterios:** bibliografía, características por vista, etiquetas, consentimiento, recolección.
5. **Fase 6 — Clasificador:** línea base, Random Forest, XGBoost, métricas, versionado del modelo.
6. **Fase 7 — Integración y reporte:** resultados → interfaz, LED automático, informe por vista y resumen.
7. **Fase 8 — Modalidad sentado:** criterios, protocolo, dataset y modelo propios.

La refactorización inicial de firmware está implementada; quedan pendientes la validación en hardware
y la integración con el backend.

## 11. Decisiones de diseño que deben mantenerse

1. Evaluación principal de pie.
2. Cuatro vistas: frente, izquierda, atrás, derecha.
3. Cámara fija; la persona gira. Una sola cámara.
4. MediaPipe como detector preentrenado; no se entrena un detector de articulaciones desde cero.
5. El modelo propio clasifica características posturales.
6. Sentado es una modalidad diferenciada.
7. Estados de captura separados de clases posturales.
8. El sistema puede abstenerse de evaluar.
9. Resultados orientativos, no diagnósticos.
10. La evaluación todavía no está conectada al backend; la simulación del firmware solo se habilita
    con el entorno `esp32-s3-devkitm-1-simulation`.

## 12. Cómo quiero que trabajes

- Antes de refactorizar, **resume el plan** (archivos afectados y riesgos) y espera confirmación si el
  cambio toca hardware, protocolos HTTP o formatos de datos.
- No elimines funcionalidad verificada (streaming, LED, `/posture`, `/status`) sin reemplazo equivalente.
- Cada tarea nueva debe incluir: código, tests (backend) o instrucciones de compilación/prueba (firmware),
  y actualización breve de `docs/` si cambia un contrato.
- Si algo es ambiguo (umbrales, etiquetas, formato de captura), **pregunta o deja un `TODO` explícito**;
  no lo inventes.
- Prefiere dependencias estándar y mantenidas; justifica cualquier librería nueva.

## 13. Definición de "terminado"

- Compila (`pio run`) / pasa `ruff`, `mypy` y `pytest`.
- Sin secretos en el diff.
- Estados y colores consistentes entre firmware, backend e interfaz.
- Documentación y contratos de API actualizados.