# Componentes y responsabilidades

Las rutas mencionadas son relativas a la raíz del repositorio. La
configuración inspeccionada y los nombres de campos se describen sin valores
de red privados ni credenciales.

## Componentes principales

| Componente | Archivo(s) | Responsabilidad y funciones clave | Entrada | Salida / relación |
|---|---|---|---|---|
| Configuración PlatformIO | [`platformio.ini`](../platformio.ini) | Define ESP32-S3, Arduino, dependencias y perfil de simulación | Variables de compilación/entorno | Firmware base y entorno con `ENABLE_STATE_SIMULATION` |
| Arranque del firmware | [`src/main.cpp`](../src/main.cpp) | `setup()` inicializa serial, LED, cámara, Wi-Fi y servidores; `loop()` actualiza Wi-Fi | Inicio del microcontrolador | Estado inicial y servicios del dispositivo |
| Cámara del ESP32 | [`src/camera_manager.cpp`](../src/camera_manager.cpp), [`include/camera_manager.h`](../include/camera_manager.h) | `initializeCamera()`, `isCameraReady()` configuran OV5640 para JPEG VGA y consultan readiness | Cámara y configuración de pines | Fotogramas para los endpoints del firmware |
| Wi-Fi y mDNS | [`src/wifi_manager.cpp`](../src/wifi_manager.cpp), [`include/wifi_manager.h`](../include/wifi_manager.h) | `beginWifiManager()`, `updateWifiManager()` conectan de forma no bloqueante, reintentan y anuncian mDNS | SSID/clave proporcionados localmente | Red disponible para los servidores del dispositivo |
| HTTP del dispositivo | [`src/http_server.cpp`](../src/http_server.cpp), [`include/http_server.h`](../include/http_server.h) | `startHttpServers()` registra `indexHandler`, `statusHandler`, `captureHandler`, `streamHandler` y estado | Solicitudes HTTP | JSON, JPEG, MJPEG o HTML |
| Estado y presentación LED | [`src/posture_state.cpp`](../src/posture_state.cpp), [`include/posture_state.h`](../include/posture_state.h) | `setOperationalState()`, `setPostureResult()`, `getPostureSnapshot()` y parsers de enum | Estado operativo o categoría simulada | Snapshot de estado, mensaje y RGB |
| LED RGB | [`src/led.cpp`](../src/led.cpp), [`include/led.h`](../include/led.h) | `ledInit()`, `ledSet()` | Canales RGB | Cambio físico del LED |
| UI del dispositivo | [`include/web_ui.h`](../include/web_ui.h) | HTML y funciones JavaScript que consultan `/posture` y muestran video/estado | `/posture`, video MJPEG | Página alojada en el ESP32; distinta de la UI de evaluación |
| Ejemplo de secretos | [`include/secrets.example.h`](../include/secrets.example.h) | Muestra nombres de constantes que se configuran localmente | Valores locales del usuario | Plantilla; no se documentan ni copian secretos |
| Configuración backend | [`backend/app/config.py`](../backend/app/config.py), [`backend/.env.example`](../backend/.env.example) | `Settings.from_environment()`, validación y `stream_url` | Variables `POSTURE_AI_*` o defaults | `Settings` validado para los servicios |
| API y UI de evaluación | [`backend/app/main.py`](../backend/app/main.py) | `create_app()`/lifespan crea servicios; rutas FastAPI; `updatePose()`, `checkCaptureReadiness()`, `captureCurrentView()` y `renderEvaluationReport()` en `INDEX_HTML` | Peticiones HTTP y servicios inyectados | Respuestas API, informe y HTML |
| Comunicación con cámara | [`backend/app/services/camera_service.py`](../backend/app/services/camera_service.py) | `get_status()`, `get_snapshot()`, `open_stream()`, iteradores MJPEG y `set_operational_state()` | HTTP del dispositivo | Bytes JPEG, JSON de estado o fotogramas MJPEG |
| Inferencia de pose | [`backend/app/services/pose_service.py`](../backend/app/services/pose_service.py) | `detect()`, `classify_orientation()`, `evaluate_readiness()`, `_get_landmarker()` | JPEG | Hasta 33 landmarks, conexiones, orientación y readiness |
| Evaluación geométrica | [`backend/app/services/geometric_posture_evaluation_service.py`](../backend/app/services/geometric_posture_evaluation_service.py) | `evaluate()`, `_horizontal_angle_metric()`, `_back_asymmetry_metrics()`, `_profile_metrics()` | Landmarks por vista + completitud | Informe versionado `geometric_heuristic_v3` |
| Interpretación | [`backend/app/services/posture_observation_service.py`](../backend/app/services/posture_observation_service.py) | `generate()` y reglas privadas por tipo de métrica | Informe geométrico y disponibilidad | `posture_observations`, métricas relacionadas y aviso |
| Sesiones fotográficas | [`backend/app/services/evaluation_service.py`](../backend/app/services/evaluation_service.py) | `create()`, `save_capture()`, `get()`, `save_posture_evaluation()`, `list()`, `delete()` | UUID, vista y JPEG | Estado de captura, fotos y evaluación persistida |
| Dataset piloto | [`backend/app/services/dataset_export_service.py`](../backend/app/services/dataset_export_service.py) | `create_consent_record()`, `create_session()`, `capture()`, `close_session()`, `get_session()`; `_process_landmarks()` y `_recover_pending_captures()` | Metadata validada y JPEG | CSV, archivos de sesión, imágenes y JSON de landmarks |
| Validación de dataset | [`backend/app/services/dataset_contract_service.py`](../backend/app/services/dataset_contract_service.py) | `validate_capture_session()`, verificación de imagen y landmarks | Manifest, resumen de sesión y almacenamiento | Resultado `is_valid`, issues y estado derivado |
| Contratos JSON | [`manifest.schema.json`](../manifest.schema.json), [`landmarks.schema.json`](../landmarks.schema.json), [`session.schema.json`](../session.schema.json), [`annotations.schema.json`](../annotations.schema.json) | Definen forma y enumeraciones de registros del dataset | Objetos de manifest/sesión/landmarks/anotación | Validación estructural; el schema de anotaciones no tiene endpoint de escritura en la API actual |
| Dependencias backend | [`backend/requirements.txt`](../backend/requirements.txt) | Declara FastAPI, MediaPipe, OpenCV, NumPy, HTTPX y validación JSON Schema | Instalación local | Entorno de ejecución |

`backend/app/main.py` contiene la interfaz de evaluación: cámara, avance de
captura, fotografías guardadas, observaciones y métricas técnicas. Las vistas
del firmware en `include/web_ui.h` solo muestran la pantalla alojada por la
ESP32 y su estado/LED.

## Configuración relevante

`Settings.from_environment` define los defaults y valida:

| Variable / atributo | Default de código | Uso |
|---|---|---|
| `POSTURE_AI_CAMERA_URL` | `http://posture-ai.local` | Base HTTP del dispositivo |
| `POSTURE_AI_CAMERA_TIMEOUT_SECONDS` | `5` | Timeout de peticiones a cámara |
| `POSTURE_AI_STREAM_OPEN_TIMEOUT_MS` | `5000` | Apertura del stream OpenCV |
| `POSTURE_AI_STREAM_READ_TIMEOUT_MS` | `5000` | Lectura del stream OpenCV |
| `POSTURE_AI_MAX_CAPTURE_BYTES` | `10000000` | Tamaño máximo de snapshot |
| `POSTURE_AI_POSE_MODEL_PATH` | `models/pose_landmarker_lite.task` bajo `backend` | Asset local para MediaPipe |
| `POSTURE_AI_EVALUATIONS_DIR` | `data/evaluations` bajo `backend` | Persistencia de evaluaciones ordinarias |
| `POSTURE_AI_DATASET_DIR` | `data/posture_dataset_v1` bajo `backend` | Persistencia del dataset piloto |

El ejemplo de `.env` no contiene la variable del dataset; `config.py` sí acepta
`POSTURE_AI_DATASET_DIR`. No se deben versionar secretos de Wi-Fi: el firmware
incluye `include/secrets.h` local y la plantilla versionable
`include/secrets.example.h`.

## Endpoints del firmware ESP32

El servidor principal escucha en puerto 80; `/stream` usa el servidor de video
en puerto 81.

| Método | Ruta | Entrada / parámetros | Respuesta | Consumidor |
|---|---|---|---|---|
| `GET` | `/` | Ninguna | HTML de `include/web_ui.h` | Navegador directo |
| `GET` | `/posture` | Ninguna | Estado, resultado opcional, mensaje, simulación y LED | UI del dispositivo / backend de estado |
| `GET` | `/status` | Ninguna | Tipo de dispositivo/sensor, readiness de cámara, resolución, estado/LED y campo IP local | `CameraService.get_status` |
| `GET` | `/capture` | Ninguna | Fotograma JPEG fresco | `CameraService.get_snapshot` |
| `GET` | `/stream` | Ninguna | MJPEG multipart continuo | OpenCV en `CameraService.open_stream` |
| `POST` | `/posture` | JSON con exactamente uno de `state` o `result` | Estado y LED resultantes | Solo cliente de prueba/backend cuando se habilita simulación |

La ruta `POST /posture` existe únicamente con `ENABLE_STATE_SIMULATION`. El
campo `result` acepta categorías de prueba; el firmware no calcula esas
categorías a partir de las fotos. No se incluyen valores concretos de IP en
esta documentación.

## API FastAPI

Las rutas `/api/*` están definidas en `backend/app/main.py`. Los errores de
conexión al dispositivo se traducen a respuestas HTTP de error; la aplicación
no implementa autenticación.

| Método | Ruta | Propósito / parámetros relevantes | Respuesta y consumidor |
|---|---|---|---|
| `GET` | `/` | Página web de evaluación | HTML/JS para el navegador |
| `GET` | `/api/health` | Comprobar disponibilidad | `{"status":"ok"}` |
| `GET` | `/api/camera/status` | Consultar estado de ESP32 | JSON recibido del dispositivo; UI |
| `POST` | `/api/camera/state` | JSON `{"state": ...}`; estado operativo permitido por `OperationalStateRequest` | Estado y LED de ESP32; UI. El firmware debe admitir el endpoint de simulación |
| `GET` | `/api/camera/capture` | Solicitar una imagen actual | JPEG; clientes backend/UI |
| `GET` | `/api/camera/pose` | Snapshot actual + inferencia | `pose_detected`, landmarks, orientación, conexiones y readiness; UI de captura |
| `GET` | `/api/camera/stream` | Video de la cámara | MJPEG; incluye `X-Video-Mode` (`opencv` o `snapshot-fallback`) |
| `POST` | `/api/evaluations` | Crear sesión fotográfica vacía | `201`, UUID, estado, orden y vista siguiente; navegador |
| `GET` | `/api/evaluations` | Listar sesiones ordinarias | Lista de progreso/estado; UI de sesiones guardadas |
| `POST` | `/api/evaluations/{evaluation_id}/captures/{view}` | Capturar la siguiente `front`, `left`, `back` o `right`; sin cuerpo de imagen desde el cliente | Guarda un snapshot del dispositivo y devuelve progreso/URL |
| `GET` | `/api/evaluations/{evaluation_id}` | Leer estado y, al completar las fotos, calcular o reutilizar la evaluación geométrica | Fotos/metadata, `posture_evaluation` y `posture_observations`; UI |
| `GET` | `/api/evaluations/{evaluation_id}/captures/{view}` | Leer fotografía guardada | JPEG; UI y navegador |
| `DELETE` | `/api/evaluations/{evaluation_id}` | Eliminar sesión ordinaria | `204`; UI |
| `POST` | `/api/dataset/consents` | `participant_id`, `consent_form_version`, `written_authorization_confirmed=true` | `201`, registro local `consent_id`; herramienta/operador del dataset |
| `POST` | `/api/dataset/sessions` | `participant_id`, `consent_id`, `protocol_version` | `201`, sesión de dataset abierta |
| `GET` | `/api/dataset/sessions/{session_id}` | Consultar y recalcular resumen/validación | Sesión, summary, `is_valid` e issues |
| `POST` | `/api/dataset/sessions/{session_id}/captures/{view}` | Vista canónica (`front`, `left_profile`, `back`, `right_profile`) y metadata de calidad/orientación/selección; opcionalmente mediciones de setup y notas | Captura/registro; el backend toma el JPEG y procesa landmarks |
| `POST` | `/api/dataset/sessions/{session_id}/close` | Cerrar y derivar completitud/estado a partir de manifest y archivos | Resumen validado e issues |

`DatasetCaptureRequest` requiere `capture_quality_status`,
`orientation_confirmation_source` y `select_for_view`. Permite añadir estado de
medición de setup, distancia/altura/inclinación de cámara y notas de
iluminación, fondo o ropa/oclusión. Para seleccionar una foto como vista se
requiere estado `usable` y orientación confirmada. La API actual no expone una
ruta para borrar sesiones del dataset ni para descargar un paquete exportado.

Las sesiones ordinarias usan `left`/`right`; el contrato del dataset usa
`left_profile`/`right_profile`. Son dos flujos separados. El consentimiento
registrado es la confirmación del operador de que existe autorización escrita;
el código no verifica documentos legales, identidad ni firma digital.

## Estados y artefactos persistidos

- La evaluación ordinaria almacena cada JPEG y `evaluation.json` bajo
  `POSTURE_AI_EVALUATIONS_DIR`. La foto tiene metadatos de captura y el informe
  geométrico puede guardar `method`, `thresholds`, `source_sha256` y métricas.
- El dataset piloto se almacena bajo `POSTURE_AI_DATASET_DIR`: imágenes JPEG,
  `metadata/manifest.csv`, JSON de consentimientos/sesiones/resúmenes y JSON de
  landmarks en carpetas separadas.
- En el flujo de dataset, la calidad de captura, almacenamiento, integridad y
  procesamiento de landmarks son estados independientes. Una foto
  seleccionada debe estar almacenada y tener integridad verificada; el
  procesamiento MediaPipe se registra aparte.
- Los schemas de dataset son borradores versionados `1.0.0-draft`. El schema
  `annotations.schema.json` define un contrato para revisión humana, pero no
  existe un endpoint actual para crear esas anotaciones.
- Las fotos de evaluaciones pueden eliminarse con su ruta `DELETE`; las rutas
  del dataset no ofrecen borrado. El backend debe usarse localmente y la
  política de retención requiere cuidado.
