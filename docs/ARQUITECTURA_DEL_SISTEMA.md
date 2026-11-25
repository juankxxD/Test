# Arquitectura del sistema

Posture AI combina un dispositivo de captura con un backend local. La cámara
entrega fotografías JPEG; la inferencia de pose, la evaluación geométrica, la
interpretación textual, el almacenamiento y la interfaz de la evaluación
ocurren en el equipo que ejecuta FastAPI. El ESP32 no ejecuta MediaPipe ni las
fórmulas posturales.

## Diagrama de extremo a extremo

```mermaid
flowchart LR
  subgraph iot["Capa IoT"]
    esp["ESP32-S3"]
    cam["OV5640<br/>JPEG VGA 640x480"]
    fw["Firmware Arduino<br/>Wi-Fi, HTTP, estados y LED"]
    esp --> fw
    esp --> cam
    cam -->|"fotogramas de cámara"| fw
  end

  subgraph processing["Capa de recepción y procesamiento"]
    api["FastAPI<br/>endpoints y coordinación"]
    cameraService["CameraService<br/>HTTP y OpenCV"]
    poseService["PoseService<br/>OpenCV + MediaPipe Tasks"]
    model["pose_landmarker_lite.task<br/>modelo preentrenado local"]
    landmarks["33 landmarks<br/>x, y, z y visibility"]
    api --> cameraService
    cameraService --> poseService
    poseService --> model
    poseService --> landmarks
  end

  subgraph analysis["Capa de análisis"]
    geometry["GeometricPostureEvaluationService<br/>geometric_heuristic_v3"]
    observations["PostureObservationService<br/>reglas de lenguaje natural"]
    landmarks --> geometry
    geometry --> observations
  end

  subgraph storage["Capa de almacenamiento local"]
    evaluationService["EvaluationService"]
    evaluationFiles["JPEG + evaluation.json<br/>por evaluación"]
    datasetService["DatasetExportService"]
    datasetFiles["manifest.csv, sesiones, consentimientos,<br/>imágenes y JSON de landmarks"]
    evaluationService --> evaluationFiles
    datasetService --> datasetFiles
  end

  subgraph presentation["Capa de presentación"]
    evaluationUI["Navegador / interfaz de evaluación<br/>HTML y JS embebidos en main.py"]
    deviceUI["Interfaz del firmware<br/>video y estado/LED"]
  end

  evaluationUI -->|"REST /api/*"| api
  api --> evaluationService
  api --> datasetService
  api --> geometry
  api --> observations
  observations --> evaluationUI
  evaluationService --> evaluationUI
  cameraService -->|"stream MJPEG / fallback"| evaluationUI
  cameraService -->|"HTTP: /status, /capture,<br/>/stream, /posture"| fw
  fw -->|"JSON, JPEG y MJPEG"| cameraService
  fw --> deviceUI

  classDef iot fill:#17324d,stroke:#4aa3df,color:#fff
  classDef processing fill:#24334f,stroke:#8ab4f8,color:#fff
  classDef ai fill:#193b32,stroke:#55c2a3,color:#fff
  classDef geometry fill:#49351e,stroke:#f0b35a,color:#fff
  classDef storage fill:#3b294b,stroke:#c49aea,color:#fff
  classDef presentation fill:#19374a,stroke:#5bc0de,color:#fff
  class esp,cam,fw iot
  class api,cameraService processing
  class poseService,model,landmarks ai
  class geometry,observations geometry
  class evaluationService,evaluationFiles,datasetService,datasetFiles storage
  class evaluationUI,deviceUI presentation
```

La cadena de captura de evaluación está dirigida principalmente por el
navegador y FastAPI: el navegador solicita muestras de pose, valida orientación
y estabilidad, y solicita guardar cada vista. La ESP32 responde a las
solicitudes HTTP y suministra fotogramas; no decide que una evaluación
geométrica haya terminado.

## Secuencia de una evaluación de cuatro vistas

```mermaid
sequenceDiagram
  autonumber
  actor Persona
  participant UI as Navegador / main.py
  participant API as FastAPI
  participant Cam as CameraService
  participant ESP as ESP32-S3 + OV5640
  participant Pose as PoseService / MediaPipe
  participant Eval as EvaluationService
  participant Geom as GeometricPostureEvaluationService
  participant Obs as PostureObservationService
  participant Disk as Almacenamiento local

  Persona->>UI: Inicia evaluación
  UI->>API: POST /api/evaluations
  API->>Eval: create()
  Eval->>Disk: Crear directorio y evaluation.json
  Eval-->>API: id, estado in_progress, vista siguiente
  API-->>UI: Sesión creada

  loop Mientras se prepara cada vista (muestras cada ~2 s)
    UI->>API: GET /api/camera/pose
    API->>Cam: get_snapshot()
    Cam->>ESP: GET /capture (HTTP)
    ESP-->>Cam: JPEG fresco
    Cam-->>API: bytes JPEG validados
    API->>Pose: detect(JPEG)
    Pose-->>API: pose, orientación, readiness y landmarks
    API-->>UI: Resultado de pose
    UI->>UI: Validar orientación y estabilidad de 3 muestras
    opt Actualización de estado/LED del dispositivo
      UI->>API: POST /api/camera/state
      API->>ESP: POST /posture (si el firmware admite simulación)
      ESP-->>API: Estado y LED
      API-->>UI: Estado del dispositivo
    end
  end

  Persona->>UI: Mantiene la posición; o solicita captura manual
  UI->>API: POST /api/evaluations/{id}/captures/{view}
  API->>Eval: Comprobar que sea la siguiente vista
  API->>Cam: get_snapshot()
  Cam->>ESP: GET /capture
  ESP-->>Cam: JPEG de la captura
  Cam-->>API: bytes JPEG
  API->>Eval: save_capture(id, view, JPEG)
  Eval->>Disk: Guardar JPEG y actualizar manifest
  Eval-->>API: Progreso y siguiente vista
  API-->>UI: Captura guardada

  Note over UI,API: El flujo se repite en front, left, back, right
  UI->>API: GET /api/evaluations/{id} después de la cuarta foto
  API->>Eval: Leer manifest y las cuatro fotografías
  Eval->>Disk: Leer JPEG y evaluación en caché
  alt Método, umbrales y SHA-256 coinciden con el informe guardado
    Eval-->>API: Informe geométrico en caché
  else Informe ausente o invalidado
    loop Para cada fotografía guardada
      API->>Pose: detect(JPEG guardado)
      Pose-->>API: Landmarks de esa fotografía
    end
    API->>Geom: evaluate(landmarks por vista)
    Geom-->>API: Métricas, estados y método v3
    API->>Eval: save_posture_evaluation()
    Eval->>Disk: Persistir evaluación geométrica
  end
  API->>Obs: generate(informe geométrico)
  Obs-->>API: Resumen y observaciones
  API-->>UI: Fotos, evaluación y observaciones
  UI-->>Persona: Mostrar detalle por perspectiva
```

La previsualización y el análisis final son inferencias separadas. Al consultar
el informe, el backend vuelve a pasar cada fotografía guardada por
`PoseService` si no existe un resultado válido en caché; no reutiliza como
resultado final las muestras de previsualización. La captura automática exige
readiness, orientación coincidente y tres muestras estables; la opción manual
comprueba la orientación actual, pero no espera la secuencia de estabilidad.
En ambos casos, la foto guardada procede de una nueva solicitud `/capture`.

El video visible se solicita por separado a `GET /api/camera/stream`. El
backend intenta leer el MJPEG de la ESP32 con OpenCV; si no puede abrir ese
stream, genera un MJPEG desde snapshots periódicos.

## Capa IoT: hardware, firmware y responsabilidades

El firmware de PlatformIO configura una placa `esp32-s3-devkitm-1` con
framework Arduino y una cámara OV5640. [`camera_manager.cpp`](../src/camera_manager.cpp)
inicializa el sensor para JPEG, resolución VGA (`640x480`), reloj de 20 MHz,
dos frame buffers y PSRAM. [`wifi_manager.cpp`](../src/wifi_manager.cpp)
conecta la placa como estación Wi-Fi, reintenta con espera creciente y anuncia
`posture-ai.local` mediante mDNS.

[`http_server.cpp`](../src/http_server.cpp) publica endpoints HTTP para la
página del dispositivo, estado, snapshot JPEG y stream MJPEG. El servidor
principal usa puerto 80 y el stream puerto 81. La cámara devuelve imágenes;
el firmware no detecta los 33 landmarks y no ejecuta la evaluación
geométrica.

[`posture_state.cpp`](../src/posture_state.cpp) mantiene estados operativos y
colores/mensajes del LED RGB. Sus enum de resultado (`acceptable`,
`mild_deviation`, `marked_deviation`, `uncertain`) son categorías de prueba
controlables por el endpoint de simulación; no son el resultado que genera
`GeometricPostureEvaluationService`. La solicitud `POST /posture` del firmware
solo se registra con `ENABLE_STATE_SIMULATION`.

La pantalla del dispositivo está en [`include/web_ui.h`](../include/web_ui.h):
muestra su video y estado/LED. Es distinta de la interfaz de evaluación, que
está embebida en [`backend/app/main.py`](../backend/app/main.py).

## Capa de IA y procesamiento geométrico

[`PoseService`](../backend/app/services/pose_service.py) decodifica el JPEG con
OpenCV, lo convierte de BGR a RGB y llama a MediaPipe Tasks
`PoseLandmarker` en modo `IMAGE`, con `num_poses=1`. La configuración carga el
asset local `backend/models/pose_landmarker_lite.task`. Es un modelo
preentrenado: el repositorio no entrena ni ajusta sus pesos.

La respuesta del servicio contiene hasta 33 landmarks con `id`, `x`, `y`,
`z` y `visibility`, además de conexiones de dibujo, orientación y `readiness`.
`x`/`y` son coordenadas normalizadas de imagen; `z` es una estimación relativa
de profundidad y el proyecto no guarda world landmarks. La visibilidad es la
puntuación reportada por el modelo para cada punto, no una garantía de que la
coordenada sea una medición física precisa.

La IA se limita a detectar una pose. El evaluador geométrico aplica
matemáticas y reglas fijas del proyecto a las coordenadas. El servicio de
observaciones convierte estados y valores ya calculados a texto determinista.
Ninguna de estas dos últimas capas es un modelo de diagnóstico.

## Presentación, sesiones y almacenamiento

El backend crea servicios durante el ciclo de vida de FastAPI:
`CameraService`, `PoseService`, `EvaluationService` y
`DatasetExportService`. El servicio de pose se cierra al apagar la aplicación.
`Settings` toma URL de cámara, límites y rutas de variables de entorno; el
modelo, las fotos de evaluación y los datos del dataset se guardan en rutas
locales configurables.

Una evaluación ordinaria guarda las fotos `front.jpg`, `left.jpg`, `back.jpg`
y `right.jpg`, junto con `evaluation.json` en un directorio identificado por
UUID. El manifest conserva progreso, metadatos de capturas y, cuando existe,
el informe geométrico. El evaluador calcula SHA-256 de las cuatro fotos y
reutiliza un informe persistido solo cuando coinciden método
`geometric_heuristic_v3`, configuración de umbrales, hashes y estado válido.
Cada captura nueva invalida el informe geométrico previo. Las observaciones en
lenguaje natural se generan al responder la API; no cambian el esquema del
informe geométrico persistido.

El flujo del dataset es independiente. Registra confirmación de autorización
escrita, sesiones, intentos de captura, manifiesto CSV, fotos y JSON de
landmarks. El cierre y la consulta vuelven a validar selección, integridad,
landmarks y completitud con los contratos/schema. Los estados de esa sesión
no son intercambiables con los estados del informe geométrico de una
evaluación.

La API no tiene autenticación en el código inspeccionado. El README del
backend documenta iniciarla en loopback; no debe exponerse como servicio
público. Las fotografías pueden contener datos personales: el almacenamiento
es local, no cifrado por una capa de la aplicación, y la retención debe
gestionarse con cuidado. Esta documentación no contiene fotografías,
identificadores de sesiones ni credenciales.
