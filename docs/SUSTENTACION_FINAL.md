# Sustentación final de Posture AI

Guía de estudio, exposición y demostración para la asignatura de Internet de
las Cosas (IoT). Este documento describe el código y la configuración presentes
en el repositorio; no sustituye la verificación del equipo físico el día de la
presentación.

> **Alcance y seguridad:** Posture AI es un prototipo académico de observación
> geométrica experimental. No diagnostica, no determina una postura
> clínicamente correcta y no sustituye la valoración de un profesional. La
> aplicación local no tiene autenticación. No se debe exponer a Internet ni a
> redes compartidas.

## Cómo interpretar las afirmaciones de esta guía

| Marca | Significado |
|---|---|
| **Implementado** | La función aparece en el código o configuración inspeccionados. |
| **Comprobación puntual** | Se observó una respuesta concreta en el monitor o durante una prueba local; no equivale a una validación integral ni permanente. |
| **Pendiente** | Requiere una prueba del equipo, una decisión del grupo o confirmación fuera del repositorio. |

Durante la revisión de esta guía, el monitor serial aportado por el equipo
reportó el sensor OV5640 (PID `0x5640`), conexión Wi-Fi y disponibilidad de
mDNS. Además, una comprobación directa desde el computador obtuvo `cameraReady:
true` y una captura JPEG HTTP 200. Sin embargo, FastAPI todavía devolvía 502 en
sus rutas de cámara porque la IP configurada no coincidía con la IP del
dispositivo indicada por el monitor. La cámara debe volver a probarse a través
del backend después de corregir la configuración. No se confirmó en esa
comprobación el stream continuo, la evaluación completa de cuatro vistas ni la
demostración integral.

## 1. Presentación general

### ¿Qué es Posture AI?

Posture AI es un prototipo local que combina una cámara OV5640 conectada a un
ESP32-S3 con una aplicación web. La placa publica imágenes mediante HTTP en la
red local. Un computador ejecuta FastAPI, recibe las capturas, detecta
landmarks corporales con MediaPipe Pose Landmarker y aplica reglas geométricas
experimentales. React presenta las capturas, los resultados y el historial.
PostgreSQL puede persistir los registros estructurados; los archivos JPEG se
mantienen en almacenamiento local. De forma complementaria, pgvector y un
modelo E5 permiten buscar observaciones, mientras que Ollama puede responder
preguntas sobre el historial seleccionado.

El proyecto busca facilitar la observación organizada de cuatro perspectivas
corporales y conservar información para consultarla después. No mide fuerza,
presión, movimiento, distancias anatómicas reales ni parámetros clínicos. La
cámara es un sensor de imagen; las métricas son cálculos sobre coordenadas
estimadas por visión por computador.

### Usuarios potenciales y alcance

Podrían utilizarlo, como herramienta exploratoria, estudiantes, equipos de
investigación o personas interesadas en revisar registros visuales y comparar
observaciones a lo largo del tiempo. El repositorio no acredita una validación
clínica, un estudio con población representativa ni autorización para un uso
sanitario. El alcance defendible es el de un prototipo IoT local para capturar,
procesar, organizar y consultar información experimental.

**Qué hace:**

- Obtiene imágenes JPEG de cuatro perspectivas guiadas: frontal, perfil
  izquierdo, espalda y perfil derecho.
- Ejecuta la detección de pose y un conjunto de métricas geométricas en el
  computador, no en la ESP32.
- Devuelve estados `ready`, `needs_review` o `not_assessable` y observaciones
  explicativas.
- Permite consultar sesiones, reportes, fotografías y, cuando existe un
  snapshot compatible, landmarks históricos.
- Ofrece comparación histórica, búsqueda semántica y un asistente local como
  funciones complementarias.

**Qué no hace:**

- No emite diagnósticos ni recomendaciones médicas, tratamientos o ejercicios.
- No mide ángulos o longitudes físicas calibradas; la cámara no se calibra en
  unidades reales.
- No ejecuta MediaPipe ni las fórmulas geométricas dentro del microcontrolador.
- No usa MQTT, Bluetooth, nube, reconocimiento de identidad ni telemetría
  corporal por sensores inerciales.
- No convierte los colores del LED ni las categorías de simulación del
  firmware en resultados de la evaluación geométrica.

### Introducción oral de aproximadamente un minuto

> Buenos días. Nuestro proyecto se llama Posture AI y es un prototipo local de
> Internet de las Cosas para registrar imágenes de una persona desde cuatro
> perspectivas y organizar observaciones geométricas experimentales. El
> dispositivo utiliza una ESP32-S3 con una cámara OV5640 y transmite capturas
> JPEG por Wi-Fi mediante HTTP. El procesamiento ocurre en un computador:
> FastAPI coordina OpenCV, MediaPipe Pose Landmarker y un evaluador geométrico;
> React presenta las capturas y el historial. PostgreSQL conserva los
> resultados estructurados y pgvector permite buscar observaciones. También
> integramos un asistente local con Ollama para consultar datos registrados.
> Es importante aclarar que el sistema no es un dispositivo médico: detecta
> puntos aproximados de una pose y aplica reglas heurísticas que todavía
> requieren validación.

## 2. Problemática y justificación IoT

Observar la postura en un único instante o desde una sola fotografía limita la
información disponible. Una revisión manual puede variar según la persona que
observa, el encuadre, la iluminación y la forma de documentar el resultado.
Además, si las fotografías quedan dispersas o sin contexto, es difícil
recuperar la secuencia de observaciones para comparar sesiones.

Posture AI aborda esa dificultad práctica como un problema de captura y
organización de datos: utiliza un protocolo repetible de cuatro vistas,
registra imágenes, asocia un pseudónimo y conserva versiones de resultados.
MediaPipe aporta puntos de referencia estimados en la imagen, y las reglas
geométricas producen valores descriptivos que pueden consultarse después.

### ¿Por qué es IoT?

La placa es un dispositivo físico conectado a una red. La cámara entrega
fotogramas y el firmware ofrece servicios HTTP en la red local; el backend los
consume y coordina el procesamiento con el almacenamiento y la interfaz. Es
una arquitectura IoT de borde dividido: el dispositivo realiza adquisición y
comunicación, mientras que el computador cercano hace el procesamiento más
costoso.

No es simplemente una aplicación que recibe archivos cargados manualmente: en
el flujo principal, FastAPI solicita una captura JPEG fresca al dispositivo y
coordina las cuatro vistas. El stream se sirve aparte. La placa no es un
actuador de evaluación ni calcula si una postura es adecuada.

### Discurso sugerido

> La problemática que abordamos no es diagnosticar una condición, sino hacer
> más ordenado el registro de observaciones visuales desde varias
> perspectivas. Una aplicación que solo recibe una fotografía no controla el
> orden de captura ni garantiza que cada imagen esté vinculada a una sesión.
> En nuestro prototipo, la ESP32-S3 obtiene las imágenes y las transmite por
> Wi-Fi; FastAPI recibe las solicitudes, procesa las capturas y las relaciona
> con el historial. Por eso es pertinente hablar de IoT: un dispositivo físico
> conectado participa en un flujo de datos que continúa en una aplicación
> local. La ventaja es la integración entre captura y registro. La limitación
> es que el resultado depende de la cámara, la posición, la iluminación y la
> estimación de landmarks; no es una medición clínica.

## 3. Arquitectura e innovación

### Diagrama general

```mermaid
flowchart LR
  subgraph device["Capa de dispositivo"]
    cam["OV5640<br/>JPEG 640 x 480"]
    esp["ESP32-S3<br/>firmware Arduino"]
    wifi["Wi-Fi en red local"]
    cam --> esp --> wifi
  end

  subgraph backend["Computador local / backend"]
    api["FastAPI<br/>REST y coordinación"]
    camera["CameraService<br/>HTTP, OpenCV, MJPEG"]
    pose["PoseService<br/>OpenCV + MediaPipe Tasks"]
    geometry["GeometricPostureEvaluationService<br/>geometric_heuristic_v3"]
    observations["PostureObservationService<br/>reglas deterministas"]
    api --> camera
    api --> pose --> geometry --> observations
    camera --> pose
  end

  subgraph persistence["Persistencia local"]
    pg["PostgreSQL<br/>SQLAlchemy 2 + Alembic"]
    vector["pgvector<br/>vectores de 384 dimensiones"]
    files["Sistema de archivos<br/>JPEG y datos auxiliares"]
    pg --- vector
  end

  subgraph assistant["Funciones semánticas complementarias"]
    e5["multilingual-e5-small<br/>CPU / caché local"]
    ollama["Ollama + qwen2.5:3b<br/>loopback local"]
    search["Búsqueda semántica"]
    rag["Asistente RAG"]
    e5 --> search
    search --> rag
    ollama --> rag
  end

  subgraph ui["Presentación"]
    react["React + TypeScript<br/>Vite"]
    legacy["Interfaz anterior<br/>/legacy"]
  end

  wifi -->|"HTTP: estado, JPEG"| camera
  camera -->|"stream MJPEG / snapshots"| react
  react -->|"REST /api/*"| api
  observations --> pg
  geometry --> pg
  api --> files
  api --> pg
  pg --> vector
  pg --> search
  rag --> pg
  api --> react
  api --> legacy
```

### Secuencia de captura y procesamiento

```mermaid
sequenceDiagram
  autonumber
  actor Operador
  participant UI as React en el navegador
  participant API as FastAPI
  participant ESP as ESP32-S3 + OV5640
  participant Pose as OpenCV + MediaPipe
  participant Geo as Evaluador geométrico
  participant DB as PostgreSQL
  participant FS as Archivos locales

  Operador->>UI: Inicia nueva evaluación
  UI->>API: POST /api/evaluations [subject_code opcional]
  API->>FS: Crea sesión local y evaluation.json
  API->>DB: Asocia sesión y sujeto pseudónimo, si PostgreSQL está activo
  API-->>UI: UUID, estado y primera vista

  loop Preparación de cada perspectiva
    UI->>API: GET /api/camera/pose
    API->>ESP: GET /capture
    ESP-->>API: Fotografía JPEG
    API->>Pose: Decodifica imagen y detecta pose
    Pose-->>API: Landmarks, orientación y readiness
    API-->>UI: Estado de preparación
  end

  loop front, left, back, right
    Operador->>UI: Confirma la vista
    UI->>API: POST /api/evaluations/{id}/captures/{view}
    API->>ESP: GET /capture
    ESP-->>API: JPEG fresco
    API->>FS: Guarda JPEG y actualiza manifest
    API->>DB: Guarda ruta, hash, tamaño y fecha
    API-->>UI: Progreso y siguiente vista
  end

  UI->>API: GET /api/evaluations/{id}
  API->>FS: Lee las cuatro fotografías
  API->>Pose: Ejecuta inferencia sobre fotos guardadas
  Pose-->>API: Landmarks por vista
  API->>Geo: Calcula métricas heurísticas
  Geo-->>API: Estados, métricas y reporte
  API->>DB: Persiste versiones, vistas, métricas, observaciones y snapshots
  API-->>UI: Informe y observaciones por perspectiva
```

El stream de video es independiente del ciclo de captura. FastAPI intenta abrir
el MJPEG de la placa con OpenCV; si no puede abrirlo, la ruta de stream puede
generar fotogramas a partir de snapshots periódicos. El fallback no reemplaza
la captura del protocolo: las fotos de la evaluación se solicitan por
`/capture`.

### Responsabilidades por capa

| Capa | Responsabilidad comprobada | No es responsabilidad de esa capa |
|---|---|---|
| OV5640 y firmware | Producir JPEG, exponer rutas HTTP, reportar estado de cámara y mantener estado/LED. | No interpreta la postura ni genera métricas. |
| Backend FastAPI | Validar solicitudes, coordinar cámara, pose, evaluación, persistencia e historial. | No garantiza por sí solo condiciones clínicas ni elimina errores de captura. |
| OpenCV y MediaPipe | Decodificar JPEG y estimar landmarks de pose en modo imagen. | No clasifica una condición médica. |
| Evaluación geométrica | Aplicar fórmulas deterministas a landmarks visibles y producir valores/estados experimentales. | No aprende de los datos ni establece estándares clínicos. |
| PostureObservationService | Convertir métricas y estados existentes a observaciones deterministas. | No es un modelo generativo. |
| PostgreSQL y archivos | Persistir relaciones, reportes y metadatos; conservar JPEG en disco. | No cifra automáticamente los archivos ni implementa autenticación. |
| E5, pgvector y Ollama | Recuperar textos similares y redactar respuestas locales basadas en contexto controlado. | No forman parte de la inferencia inicial de MediaPipe ni reemplazan el evaluador. |
| React + TypeScript | Guiar capturas, mostrar resultados y consultar las rutas del backend. | No es fuente de verdad ni recalcula métricas. |

### Decisiones tecnológicas y viabilidad

- **ESP32-S3 + OV5640:** reúne una cámara física y conectividad Wi-Fi en un
  dispositivo compacto. El firmware mantiene el trabajo acotado a la captura
  JPEG y al servicio HTTP; el reconocimiento de pose se ejecuta en el PC.
- **HTTP local:** es una integración sencilla de inspeccionar con herramientas
  comunes. No se observó MQTT ni un intermediario en la nube.
- **FastAPI:** centraliza contratos HTTP y la composición de servicios Python.
  Es adecuado para conectar bibliotecas de visión y persistencia sin mover el
  procesamiento al microcontrolador.
- **MediaPipe Tasks y OpenCV:** separan la inferencia de pose de los cálculos
  geométricos del proyecto. El archivo del modelo se carga desde almacenamiento
  local.
- **React y TypeScript:** aportan una interfaz de navegación para captura,
  historial, visor, comparación, búsqueda y asistente; la API sigue siendo la
  fuente de verdad.
- **PostgreSQL y pgvector:** relacionan sujetos, sesiones, evaluaciones,
  fotografías y resultados; el tipo vectorial admite similitud semántica.
- **E5 y Ollama locales:** permiten embeddings multilingües y generación local
  sin enviar fotografías o preguntas a un proveedor externo en la configuración
  prevista.

La viabilidad económica depende del hardware ya disponible, el computador que
ejecuta MediaPipe/Ollama y la capacidad de almacenamiento local. La inferencia
del LLM consume más recursos que la API de captura; por eso el asistente y la
búsqueda deben ser complementarios, no el camino crítico de la demostración.
El proyecto no tiene una medición económica formal de costo total ni una
validación de rendimiento en distintos equipos.

### Aportes e innovación del prototipo

1. Integra captura física, flujo web y persistencia de evaluaciones.
2. Organiza cuatro vistas en un protocolo guiado y conserva las fotografías
   asociadas con metadatos verificables.
3. Distingue la detección de landmarks del análisis geométrico y de la
   interpretación en lenguaje natural.
4. Conserva versiones de evaluación y snapshots de pose asociados a hashes de
   imágenes.
5. Incorpora consultas semánticas y un asistente local con referencias
   controladas como funcionalidades posteriores al análisis.

Estas son decisiones de integración del prototipo, no afirmaciones de novedad
científica ni de superioridad frente a soluciones clínicas.

### Limitaciones actuales

- Los resultados dependen del encuadre, iluminación, oclusión, ropa,
  orientación, calidad de cámara y estimación de MediaPipe.
- Las coordenadas de imagen no están calibradas para obtener dimensiones
  anatómicas físicas.
- Los umbrales son heurísticos y no cuentan con validación clínica o poblacional
  descrita en el repositorio.
- El backend y el firmware se comunican por HTTP sin autenticación; el
  pseudónimo no controla identidad ni permisos reales.
- Los JPEG son archivos locales y pueden ser identificables; no se observa una
  capa de cifrado de aplicación.
- El protocolo no reemplaza una evaluación profesional ni prueba causalidad o
  mejora de salud.

## 4. Capa de dispositivo

### Microcontrolador y recursos

| Aspecto | Evidencia inspeccionada | Límite de lo que se afirma |
|---|---|---|
| Plataforma objetivo | `esp32-s3-devkitm-1` en `platformio.ini`. | La configuración del proyecto no demuestra por sí sola el modelo comercial exacto del módulo instalado. |
| Framework | Arduino, gestionado con PlatformIO. | No se usa un framework de aplicación IoT externo. |
| Flash configurada | `board_build.flash_size = 16MB`. | Es el valor declarado para el perfil; no es una lectura de memoria física desde el monitor. |
| PSRAM | Configuración OPI y memoria Arduino `qio_opi`; los framebuffers se ubican en PSRAM. | El repositorio no fija la capacidad exacta en MB del módulo físico. |
| Wi-Fi | El firmware configura modo estación, reintenta conexión y anuncia mDNS. | La calidad y estabilidad dependen del router, banda, cobertura y aislamiento de clientes. |
| Cómputo | La placa captura y sirve imágenes. | No se le atribuye ejecución de MediaPipe, embeddings ni evaluación geométrica. |

La familia ESP32-S3 se usa aquí como controlador conectado que accede a cámara
y Wi-Fi. Para la sustentación, el equipo debe confirmar la referencia impresa
de su módulo y la capacidad física de PSRAM; no se debe deducir esa capacidad
únicamente del archivo PlatformIO.

### Cámara OV5640

`src/camera_manager.cpp` configura el sensor para:

- JPEG, resolución VGA de `640 × 480`.
- Reloj XCLK de `20 MHz`.
- Calidad JPEG configurada en `12`.
- Dos buffers de fotogramas, ubicación PSRAM y modo `CAMERA_GRAB_LATEST`.
- Pines de control de alimentación y reset definidos como `-1`.
- Comprobación del identificador del sensor; PID esperado `0x5640`.

El monitor aportado por el equipo mostró `Sensor PID: 0x5640`. La función del
sensor es entregar imágenes; no mide inclinación, fuerza ni aceleración.

#### Pines de cámara configurados

| Señal | GPIO |
|---|---:|
| XCLK | 15 |
| SCCB / datos SDA (SIOD) | 4 |
| SCCB / reloj SCL (SIOC) | 5 |
| Y2 / D0 | 11 |
| Y3 / D1 | 9 |
| Y4 / D2 | 8 |
| Y5 / D3 | 10 |
| Y6 / D4 | 12 |
| Y7 / D5 | 18 |
| Y8 / D6 | 17 |
| Y9 / D7 | 16 |
| VSYNC | 6 |
| HREF | 7 |
| PCLK | 13 |
| PWDN / RESET | `-1` / `-1` |

Esta tabla corresponde a `camera_manager.cpp`; antes de manipular cableado, el
equipo debe contrastarla con la serigrafía de su módulo y su montaje real.

### Firmware y rutas del dispositivo

El `setup()` inicializa serial, LED, estado, cámara, Wi-Fi y servidores HTTP.
El `loop()` actualiza el estado de conexión Wi-Fi. El servidor principal usa el
puerto 80 y el servidor de video usa el puerto 81.

| Método | Ruta en ESP32 | Uso | Respuesta |
|---|---|---|---|
| `GET` | `/` | Página web mínima alojada en el dispositivo. | HTML. |
| `GET` | `/posture` | Consultar estado operativo y LED. | JSON. |
| `GET` | `/status` | Consultar cámara, sensor, resolución, IP local y estado. | JSON, incluye `cameraReady`. |
| `GET` | `/capture` | Obtener un snapshot actual. | JPEG; `503` si cámara o framebuffer no están disponibles. |
| `GET` | `/stream` en puerto 81 | Transmisión MJPEG multipart continua. | Flujo de fotogramas JPEG. |
| `POST` | `/posture` | Actualizar estado o resultado de prueba. | JSON; solo está compilado con `ENABLE_STATE_SIMULATION`. |

El firmware anuncia `posture-ai.local` con mDNS al conectarse. El monitor
serial es evidencia útil para obtener la IP asignada; si el computador no
resuelve mDNS, `POSTURE_AI_CAMERA_URL` debe apuntar a la IP vigente. Esta
variable es la URL base HTTP, por ejemplo `http://<IP-de-la-placa>`: no se le
añaden `/status`, `/capture` ni `:81/stream`. Reiniciar FastAPI es necesario
después de cambiar el entorno.

### Estados y LED

`posture_state.cpp` asocia colores con estados operativos: inicialización
cian, espera apagado, persona ausente apagado, demasiado cerca azul, demasiado
lejos violeta, orientación/calidad no adecuadas naranja, captura/proceso cian,
completado verde y error rojo. Los colores exactos dependen del código RGB
configurado. El endpoint de simulación también dispone de categorías de prueba
`acceptable`, `mild_deviation`, `marked_deviation` y `uncertain`.

**Aclaración esencial:** las categorías de resultado del LED solo se establecen
por la ruta de simulación del firmware. No son el resultado calculado por
`GeometricPostureEvaluationService`. En el firmware examinado, FastAPI no
calcula y devuelve automáticamente un resultado geométrico a la ESP32 para
encender el LED según sus métricas.

### Perspectivas

| Código usado por evaluaciones ordinarias | Qué aporta al registro |
|---|---|
| `front` | Vista frontal; se calculan inclinaciones geométricas de hombros y pelvis si los landmarks son visibles. |
| `left` | Perfil izquierdo; se observan alineaciones y segmentos laterales disponibles. |
| `back` | Vista posterior; incluye inclinaciones y diferencias bilaterales normalizadas, si pueden calcularse. |
| `right` | Perfil derecho; permite observar el otro perfil y resolver el lado seleccionable por landmarks. |

Las guías de captura describen orientación de la persona frente a la cámara;
no garantizan simetría perfecta ni una pose clínica normalizada. El flujo
ordinario utiliza `left` y `right`. El flujo independiente de exportación de
dataset usa los nombres canónicos `left_profile` y `right_profile`; no hay que
confundir ambos contratos.

### Guion de demostración física

1. Mostrar la placa, la cámara, la alimentación y el cableado sin desconectar
   componentes.
2. Abrir el monitor serial y explicar la inicialización, el PID del sensor y la
   conexión Wi-Fi; ocultar cualquier dato de red que el grupo no desee mostrar.
3. Consultar el estado de cámara desde la aplicación o desde
   `GET /api/camera/status`; confirmar que `cameraReady` sea `true`.
4. Mostrar la imagen en vivo en React. Explicar que el backend obtiene el
   stream MJPEG por separado de las fotografías de evaluación.
5. Iniciar una sesión y mostrar las guías de frontal, perfil izquierdo,
   espalda y perfil derecho.
6. Capturar las cuatro vistas y comprobar el contador de progreso; el sonido de
   captura de la interfaz es un aviso de navegador, no un sonido generado por
   la placa.
7. Esperar el procesamiento y explicar que la ESP32 envió JPEG y el PC ejecutó
   MediaPipe y las reglas geométricas.
8. Mostrar el resultado con sus estados experimentales, el historial y una
   fotografía guardada. No interpretar un estado `ready` como diagnóstico.

## 5. Capa de aplicación

### Flujo del frontend y backend

1. La interfaz React consulta estado de cámara y, si el usuario inicia una
   evaluación, consulta pose para preparar la captura.
2. `POST /api/evaluations` crea una sesión ordinaria. Si no se entrega sujeto,
   el backend crea un código pseudónimo `P-` más 16 caracteres hexadecimales.
   También se puede elegir un código existente.
3. En modo guiado, la interfaz revisa orientación/readiness y utiliza tres
   muestras estables para habilitar la captura automática. El control de
   estabilidad no equivale a una medición clínica.
4. `POST /api/evaluations/{id}/captures/{view}` solicita un JPEG nuevo a la
   placa; el navegador no envía la fotografía. La API solo acepta la vista
   siguiente del protocolo.
5. El servicio local guarda cada archivo como JPEG y actualiza
   `evaluation.json`. Con PostgreSQL, también persiste metadatos y relaciones
   en la base.
6. Una vez guardadas las cuatro vistas, la consulta del detalle ejecuta pose
   sobre las imágenes guardadas si no hay un reporte compatible en caché.
7. El evaluador produce `geometric_heuristic_v3`; `PostureObservationService`
   genera observaciones deterministas a partir de métricas/estados.
8. React presenta el resultado, y el historial permite abrir el detalle,
   consultar las fotos o comparar evaluaciones.

La evaluación geométrica utiliza landmarks 2D normalizados `x`, `y` y
`visibility`. Aunque PoseService también conserva `z` como estimación relativa
de profundidad para la respuesta de pose y la orientación, el evaluador
geométrico documentado utiliza `x`, `y` y visibilidad, no landmarks mundiales.

### Estados de evaluación

| Estado | Interpretación permitida |
|---|---|
| `ready` | Las métricas que se pudieron calcular quedaron dentro de los umbrales heurísticos configurados. No significa “postura correcta”. |
| `needs_review` | Hay una métrica que supera un umbral experimental o una comprobación incompleta que requiere revisión de la captura. |
| `not_assessable` | Faltan landmarks o condiciones necesarias para evaluar una o más perspectivas, o la sesión está incompleta. |

Los umbrales predeterminados que aparecen en el código son: visibilidad mínima
`0.6`, inclinación máxima `5°`, asimetría posterior `0.1`, alineación de perfil
`0.12` y desviación entre segmentos de perfil `15°`; también se configura una
relación de aspecto `4/3`. Estos valores son experimentales, no estándares
clínicos ni configuraciones validadas.

### Historial, comparación y visor

- **Historial:** tabla paginada de sesiones, fechas, sujeto, número de vistas y
  estado; se ofrece detalle y eliminación con confirmación.
- **Detalle histórico:** devuelve el reporte original, su versión, fotografías,
  observaciones y métricas disponibles.
- **Comparación:** compara exactamente dos evaluaciones vigentes del mismo
  sujeto. Un valor cero es distinto de un valor ausente; para la variación
  porcentual, el servicio marca una base cero en vez de dividir por cero.
- **Compatibilidad:** solo compara métricas si coinciden método, configuración,
  unidades, umbral y semántica de landmarks, y si ambos valores son evaluables
  y finitos. Si falta una métrica o no es comparable, informa el motivo.
- **Evolución:** consulta una métrica por sujeto y vista con paginación.
- **Fotografías:** el endpoint requiere el código pseudónimo; comprueba que la
  ruta quede dentro del directorio configurado y verifica hashes antes de
  servir la imagen.
- **Landmarks:** PostgreSQL conserva un snapshot por versión de evaluación y
  foto, con versión del detector y SHA-256. El overlay solo se dibuja si foto y
  snapshot coinciden. Las fotos legacy sin snapshot se muestran sin overlay y
  no se reprocesan automáticamente al abrir el visor.

Las expresiones “mejora heurística” o “cambio a revisar” describen un cambio
de estado geométrico del algoritmo, no una mejora o deterioro médico.

### Persistencia: archivos y PostgreSQL

La ruta predeterminada de las fotos de evaluaciones ordinarias es
`backend/data/evaluations`. Cada sesión local tiene un UUID, archivos por vista
y un `evaluation.json`. Los JPEG se guardan en el sistema de archivos: la base
no contiene el blob de imagen. PostgreSQL registra la ruta relativa, hash
SHA-256, tamaño y fecha de cada fotografía. El detalle se sirve desde rutas
API autorizadas por el código de sujeto, no como una ruta pública arbitraria.

Con `POSTURE_AI_DATABASE_URL` o las variables `POSTGRES_*` configuradas,
SQLAlchemy persiste sujetos, sesiones, evaluaciones versionadas, perspectivas,
métricas, observaciones, fotografías, snapshots de pose, embeddings y
conversaciones. Los reportes geométricos y de observaciones también se guardan
como JSONB en PostgreSQL para conservar la estructura original, mientras las
métricas y observaciones se normalizan en sus propias tablas para consultar y
comparar.

#### Modelo relacional simplificado

```mermaid
erDiagram
  SUBJECTS ||--o{ CAPTURE_SESSIONS : tiene
  CAPTURE_SESSIONS ||--o{ EVALUATIONS : versiona
  CAPTURE_SESSIONS ||--o{ EVALUATION_PHOTOS : guarda
  EVALUATIONS ||--o{ EVALUATION_VIEWS : contiene
  EVALUATION_VIEWS ||--o{ POSTURE_METRICS : mide
  EVALUATION_VIEWS ||--o{ POSTURE_OBSERVATIONS : explica
  EVALUATION_VIEWS o|--o| EVALUATION_PHOTOS : asocia
  EVALUATIONS ||--o{ EVALUATION_POSE_RESULTS : conserva
  EVALUATION_PHOTOS ||--o{ EVALUATION_POSE_RESULTS : origina
  SUBJECTS ||--o{ EVALUATION_EMBEDDINGS : aísla
  EVALUATIONS ||--o{ EVALUATION_EMBEDDINGS : indexa
  SUBJECTS ||--o{ ASSISTANT_CONVERSATIONS : conversa
  EVALUATIONS o|--o{ ASSISTANT_CONVERSATIONS : contexto
  ASSISTANT_CONVERSATIONS ||--o{ ASSISTANT_MESSAGES : contiene
  ASSISTANT_MESSAGES ||--o{ ASSISTANT_MESSAGE_REFERENCES : cita
  EVALUATIONS ||--o{ ASSISTANT_MESSAGE_REFERENCES : referencia

  SUBJECTS {
    uuid id PK
    string pseudonym UK
    datetime created_at
  }
  CAPTURE_SESSIONS {
    uuid id PK
    uuid subject_id FK
    string modality
    string status
    datetime created_at
  }
  EVALUATIONS {
    uuid id PK
    uuid session_id FK
    int version
    string status
    string method
    string source_fingerprint UK
    boolean is_current
    boolean is_legacy_snapshot
    jsonb report
    jsonb observation_report
  }
  EVALUATION_VIEWS {
    uuid id PK
    uuid evaluation_id FK
    string view
    string status
    jsonb details
  }
  POSTURE_METRICS {
    uuid id PK
    uuid view_id FK
    string name
    float value
    string unit
    float threshold
    string status
  }
  POSTURE_OBSERVATIONS {
    uuid id PK
    uuid view_id FK
    string title
    text text
    string severity
  }
  EVALUATION_PHOTOS {
    uuid id PK
    uuid session_id FK
    uuid view_id FK
    string view
    string file_path
    string sha256
    int size_bytes
  }
  EVALUATION_POSE_RESULTS {
    uuid id PK
    uuid evaluation_id FK
    uuid photo_id FK
    string detector_version
    string photo_sha256
    jsonb landmarks
  }
  EVALUATION_EMBEDDINGS {
    uuid id PK
    uuid evaluation_id FK
    uuid subject_id FK
    string content_type
    string source_key
    string content_hash
    string model_revision
    vector embedding
  }
  ASSISTANT_CONVERSATIONS {
    uuid id PK
    uuid subject_id FK
    uuid context_evaluation_id FK
  }
  ASSISTANT_MESSAGES {
    uuid id PK
    uuid conversation_id FK
    string role
    text content
  }
  ASSISTANT_MESSAGE_REFERENCES {
    uuid id PK
    uuid message_id FK
    uuid evaluation_id FK
    string source_type
    string source_key
  }
```

El diagrama es una vista de estudio, no un reemplazo de las migraciones. Las
relaciones de cascada relevantes están definidas en SQLAlchemy/migraciones;
por ejemplo, las evaluaciones dependen de su sesión y vistas, las métricas de
su vista y los mensajes de su conversación. La referencia de contexto de una
conversación a una evaluación puede quedar nula si esa evaluación se elimina.
Los archivos JPEG requieren coordinación con la eliminación del directorio en
disco: borrar una fila SQL no elimina por sí solo cualquier archivo arbitrario.

La secuencia de migraciones inspeccionada es:

1. `0759958bcd06` — persistencia relacional inicial.
2. `bd8d31ebd450` — marca snapshots importados como legacy.
3. `7a72b7c1d9e3` — extensión/tipo vector y tabla de embeddings.
4. `c13f09a6b814` — conversaciones, mensajes y referencias del asistente.
5. `d45c73e6a10f` — snapshots de landmarks por foto y versión.

La revisión de archivos confirma el encadenamiento de revisiones hasta
`d45c73e6a10f`; esta guía no ejecutó `alembic current` sobre la base de datos.

### Protección, respaldo y eliminación

- Las fotos y datos se guardan localmente; no se debe asumir que estén cifrados
  por la aplicación.
- PostgreSQL está configurado en Compose con la imagen
  `pgvector/pgvector:pg17`, puerto enlazado a `127.0.0.1` y volumen
  `posture-postgres-data`.
- Antes de una demostración, el responsable debe hacer un respaldo coordinado
  de la base y de `POSTURE_AI_EVALUATIONS_DIR`, en un medio protegido. Para
  PostgreSQL se puede usar `pg_dump` con el host/puerto/usuario/base locales y
  solicitar la contraseña de forma interactiva; nunca se debe escribir una
  contraseña en el documento, en el historial del shell o en Git.
- Para restaurar, primero se debe probar el respaldo en un entorno aislado y
  comprobar que las rutas de imágenes referenciadas existan y sus hashes
  coincidan.
- El endpoint de eliminación de evaluación es una acción destructiva sobre la
  sesión y sus fotografías; la interfaz solicita confirmación. No se debe
  usarlo como prueba sobre registros reales durante la defensa.
- El borrado de una conversación elimina el historial conversacional y sus
  referencias relacionadas según las relaciones persistentes.
- El repositorio no acredita un proceso automatizado de backup/restore
  programado ni una política institucional de retención. El equipo debe
  establecerla antes de usar datos de terceros.

### Búsqueda semántica con pgvector

`LocalMultilingualE5` utiliza `intfloat/multilingual-e5-small`, revisión fijada
`614241f622f53c4eeff9890bdc4f31cfecc418b3`, dimensión 384 e inferencia CPU.
La caché predeterminada en Windows es
`%LOCALAPPDATA%\PostureAI\models\huggingface`. El servicio carga el modelo con
`local_files_only=True`: el arranque no descarga pesos.

El indexador lee versiones de evaluaciones y construye documentos de dos
tipos: `summary` y `observation`. No indexa mensajes de chat ni fotografías.
Los textos documentales se codifican con `passage:`; las preguntas se codifican
con `query:`. El hash del texto permite detectar cambios y una restricción
única evita repetir la misma fuente para una versión del modelo.

`evaluation_embeddings` conserva sujeto, evaluación, tipo, fuente,
perspectiva, contenido, hash, modelo, revisión, dimensión, estado y vector. El
estado distingue `pending`, `ready` y `failed`. La búsqueda exige código de
sujeto y filtra además por sujeto/evaluación, modelo, revisión, dimensión y
estado listo; admite filtros de perspectiva y tipo. PostgreSQL calcula
distancia coseno; para pruebas SQLite el código dispone de una ruta de
similitud coseno local.

No se debe interpretar el puntaje de similitud textual como similitud clínica.
La guía de backend indica que no se crea un índice ANN (HNSW/IVFFlat) hasta que
el volumen lo justifique.

Endpoints relevantes:

| Método | Endpoint | Función |
|---|---|---|
| `POST` | `/api/embeddings/generate` | Inicia indexación de pendientes en segundo plano, con tamaño de lote configurable. |
| `GET` | `/api/embeddings/status` | Informa modelo, revisión, dimensión y cantidades por estado/job. |
| `POST` | `/api/observations/search` | Busca observaciones del sujeto requerido con filtros opcionales. |

### Asistente RAG local

El asistente combina recuperación de contexto y generación, no analiza
fotografías por sí mismo:

1. Recibe una pregunta, un código pseudónimo obligatorio y, opcionalmente, una
   evaluación o conversación.
2. Recupera hechos estructurados de PostgreSQL: métricas, estados y
   observaciones del sujeto. Para preguntas de observaciones intenta búsqueda
   semántica filtrada por sujeto y evaluaciones vigentes; puede usar
   observaciones estructuradas recientes como fallback si embeddings no están
   disponibles.
3. Limita la cantidad de evaluaciones, fuentes, historial y longitud del texto
   incluido en el prompt.
4. Envía al proveedor local Ollama el contexto seleccionado y exige un objeto
   JSON con respuesta, IDs de fuente citados e indicador de evidencia
   insuficiente.
5. Valida el JSON, que las referencias citadas pertenezcan a las fuentes
   proporcionadas y que los números de la respuesta estén respaldados por los
   hechos disponibles. Si falta evidencia, devuelve una respuesta explícita.
6. Persiste pregunta, respuesta y referencias estructuradas asociadas a la
   conversación.

El modelo predeterminado es `qwen2.5:3b` con Ollama en loopback
(`127.0.0.1:11434`) y timeout predeterminado de 90 segundos. El código de
configuración valida que el proveedor sea local. Las fotos no se envían al
modelo. El prompt prohíbe diagnóstico y valores inventados; estas validaciones
reducen riesgos, pero no garantizan infalibilidad.

El RAG y la búsqueda son funciones complementarias, posteriores a la
persistencia. La detección de pose y las fórmulas geométricas no dependen de
Ollama.

## 6. Guion completo de sustentación oral

Guion base para aproximadamente 12–15 minutos. Los tiempos son orientativos;
ajustarlos a la duración oficial y al número de expositores.

### 1. Saludo y presentación — 30 segundos

> Buenos días. Somos el equipo del proyecto Posture AI. Mi nombre es Juan
> Pablo Ospina, código 2411023, y hoy presentaremos el prototipo que
> desarrollamos para integrar captura con un dispositivo IoT, procesamiento
> de imágenes y persistencia local. [Cada integrante agrega su nombre y código
> antes de continuar.]

### 2. Introducción del proyecto — 1 minuto

> Posture AI organiza un registro visual de cuatro perspectivas. La cámara
> está conectada a una ESP32-S3, que entrega fotografías JPEG por Wi-Fi y HTTP.
> El computador ejecuta FastAPI y MediaPipe para estimar landmarks; después,
> reglas geométricas experimentales calculan métricas descriptivas. React
> muestra las capturas, resultados e historial. PostgreSQL conserva registros
> estructurados, y en una capa complementaria utilizamos pgvector para buscar
> observaciones y Ollama para un asistente local.
>
> El alcance es académico y exploratorio. No es un producto médico y sus
> umbrales no son estándares clínicos.

### 3. Problemática y justificación IoT — 1 minuto

> Una fotografía aislada no siempre facilita revisar el proceso ni comparar
> sesiones. También es posible perder el orden de las vistas o separar una
> imagen de su resultado. Nuestro prototipo intenta hacer más repetible el
> registro: guía cuatro orientaciones, conserva los JPEG por sesión y asocia
> los resultados con un sujeto pseudónimo.
>
> La parte IoT es la integración de un dispositivo físico conectado con el
> backend. La cámara produce las imágenes; el computador las procesa. No
> afirmamos que la ESP32 evalúe la postura. Esa separación permite usar una
> placa con recursos acotados y ejecutar MediaPipe en una máquina local.

### 4. Arquitectura — 1 minuto y 30 segundos

> La arquitectura tiene cuatro bloques. Primero, la ESP32-S3 y la OV5640
> capturan y exponen JPEG y MJPEG por HTTP. Segundo, `CameraService` conecta
> FastAPI con la placa. Tercero, `PoseService` usa OpenCV y MediaPipe para
> obtener landmarks. Luego el evaluador geométrico y el servicio de
> observaciones producen el reporte. Finalmente, React muestra la información,
> y PostgreSQL junto con los archivos locales conservan el historial.
>
> Embeddings y RAG no están en la ruta crítica. E5 indexa texto de observaciones
> y resúmenes; pgvector recupera contexto. Ollama redacta respuestas locales
> basadas en esos datos.

**Transición:** “Ahora explicaré qué hace realmente el dispositivo y qué
información transmite.”

### 5. Capa de dispositivo — 2 minutos

> El firmware está organizado con PlatformIO y framework Arduino. La
> configuración apunta a `esp32-s3-devkitm-1`, declara 16 MB de flash y
> configuración OPI para PSRAM. La OV5640 se configura en JPEG VGA, 640 por
> 480, con dos framebuffers en PSRAM. La placa publica `/status` y `/capture`
> por HTTP en puerto 80; el stream `/stream` utiliza puerto 81.
>
> En el monitor serial podemos mostrar el arranque, el PID del sensor, la
> conexión Wi-Fi y la IP asignada. La placa anuncia `posture-ai.local` por
> mDNS, aunque el nombre puede no resolverse desde todos los computadores; si
> ocurre, usamos su IP local vigente en la configuración del backend.
>
> Las cuatro vistas son frontal, perfil izquierdo, espalda y perfil derecho.
> No representan una medición de inclinación por hardware: son fotografías.
> El LED presenta estados operativos; las categorías `acceptable` y similares
> pertenecen a una ruta de simulación y no equivalen a los resultados del
> evaluador geométrico.

**Transición:** “Con las imágenes recibidas, el procesamiento y la
persistencia ocurren en la aplicación.”

### 6. Capa de aplicación — 2 minutos

> Al crear una evaluación, el backend entrega un UUID y crea un código
> pseudónimo si no seleccionamos uno existente. La interfaz guía las cuatro
> capturas y solicita a la ESP32 una nueva imagen JPEG para cada una. Después
> de completar las vistas, MediaPipe se ejecuta en el computador sobre las
> fotos guardadas. Los landmarks son coordenadas estimadas, no puntos físicos
> medidos con precisión.
>
> El evaluador geométrico utiliza una versión identificada como
> `geometric_heuristic_v3`. Puede clasificar la evaluación como `ready`,
> `needs_review` o `not_assessable`. Explicamos estos estados como resultados
> del algoritmo, no como diagnóstico. El servicio de observaciones transforma
> las métricas en texto determinista.
>
> Los JPEG permanecen en el sistema de archivos; PostgreSQL conserva metadatos,
> hashes, relaciones, reportes JSONB y vistas normalizadas. Así podemos volver
> al historial, abrir fotos y mostrar landmarks guardados cuando el hash
> coincide.

### 7. Demostración funcional — 2 a 4 minutos

> Primero comprobaremos que la API responde y que el estado de cámara informa
> que está lista. Después crearemos una evaluación, mostraremos el video y
> capturaremos las cuatro vistas. Cuando el procesamiento termine, explicaremos
> una métrica y su umbral sin llamarlos criterios clínicos. Abriremos el
> historial y, si el tiempo lo permite, consultaremos una fotografía histórica
> o una comparación del mismo sujeto.
>
> La búsqueda semántica y el asistente son opcionales. Si no están disponibles,
> eso no impide demostrar la captura y el procesamiento principal.

### 8. Innovación y aportes — 1 minuto

> El aporte principal es la integración: una cámara conectada, un protocolo de
> captura, procesamiento local, persistencia de versiones y consulta de
> información histórica. También desarrollamos una capa semántica local que
> permite buscar observaciones y consultar fuentes del propio historial. No
> presentamos esto como una nueva técnica médica; es un prototipo de ingeniería
> que reúne componentes IoT, visión por computador y software de datos.

### 9. Limitaciones y trabajo futuro — 1 minuto

> Las limitaciones incluyen la dependencia de iluminación, encuadre y
> visibilidad; los umbrales son experimentales; la cámara no está calibrada en
> unidades físicas; el sistema no tiene autenticación y todavía requiere
> validación física integral. Para evolucionarlo proponemos ampliar pruebas,
> calibrar el protocolo de cámara, definir privacidad y retención, evaluar
> precisión con un diseño de investigación aprobado y agregar controles de
> acceso antes de cualquier uso institucional. Ninguna mejora futura debe
> presentarse como implementada hoy.

### 10. Conclusiones — 30 segundos

> En conclusión, Posture AI demuestra un flujo local desde la captura de una
> imagen con un dispositivo IoT hasta su procesamiento, almacenamiento y
> consulta. La arquitectura separa adquisición, detección, reglas geométricas
> y lenguaje. El resultado actual es un prototipo académico para observación,
> no una herramienta clínica. Gracias; estamos listos para responder preguntas.

### Cómo reducirlo si el docente limita el tiempo

- **5 minutos:** un minuto de problema/alcance, un minuto de arquitectura, dos
  minutos de demo física y un minuto de limitaciones.
- **8 minutos:** conservar las secciones 1–6 en versión resumida; omitir RAG
  salvo pregunta y hacer solo un recorrido breve por el historial.
- **12–15 minutos:** usar el guion completo y dejar búsqueda/RAG como
  demostración adicional.

## 7. Distribución del trabajo en equipo

Los roles son una propuesta adaptable; no se inventan los datos de otros
integrantes.

| Integrante | Intervención sugerida | Dominio técnico que debe preparar | Tarea durante demo | Preguntas que debe poder responder |
|---|---|---|---|---|
| Juan Pablo Ospina – 2411023 | Arquitectura, API y persistencia. | FastAPI, flujo de sesión, esquema relacional, JSONB, hashes y restricciones locales. | Mantener backend/React listos y explicar la ruta de datos. | ¿Qué recibe el backend? ¿Qué queda en PostgreSQL y qué en disco? ¿Cómo se controla el sujeto? |
| [Nombre y código] | Hardware y firmware. | Pines, configuración JPEG, Wi-Fi/mDNS, HTTP y LED. | Mostrar placa, monitor serial e IP local sin revelar credenciales. | ¿Qué hace la ESP32? ¿Qué rutas publica? ¿Qué significa el LED? |
| [Nombre y código] | Visión y evaluación. | OpenCV, MediaPipe, landmarks y estados heurísticos. | Explicar preparación, captura y reporte. | ¿Qué es un landmark? ¿Qué significa `not_assessable`? ¿Por qué no es diagnóstico? |
| [Nombre y código] | Frontend, historial y funciones semánticas. | React, comparación, visor, embeddings y RAG. | Navegar resultados e historial; omitir RAG si retrasa la demo. | ¿Cómo se aíslan las búsquedas? ¿Qué respalda una cita del asistente? |

Si hay menos integrantes, se pueden combinar roles; si hay más, dividir
Frontend/Persistencia o Hardware/Red. Cada persona debe conocer el flujo
completo, la limitación de no autenticación y la diferencia entre procesamiento
de pose y evaluación geométrica.

## 8. Banco de preguntas técnicas

### Problemática e IoT

1. **¿Por qué es un proyecto IoT?**
   Porque un dispositivo físico con cámara se conecta por Wi-Fi y publica
   datos que consume un backend local. La captura forma parte del flujo de la
   aplicación.

2. **¿Qué aporta el microcontrolador?**
   Controla la cámara, mantiene conectividad y ofrece endpoints HTTP. No
   ejecuta la evaluación geométrica.

3. **¿En qué se diferencia de una aplicación que sube fotos?**
   La API solicita snapshots frescos a la placa y la interfaz coordina un
   protocolo de cuatro perspectivas; no depende solo de cargar archivos a mano.

4. **¿Quién podría utilizarlo?**
   En su alcance actual, estudiantes o equipos que necesiten estudiar un flujo
   de captura y observación. No se valida como herramienta clínica.

5. **¿Qué problema resuelve?**
   Organiza la toma de varias perspectivas y conserva fotos y resultados para
   su consulta. No demuestra que reduzca lesiones ni que mejore la salud.

### Hardware y firmware

6. **¿Por qué ESP32-S3?**
   Es el objetivo de hardware declarado en PlatformIO y proporciona el
   microcontrolador conectado que coordina cámara y Wi-Fi. La elección no
   significa que procese MediaPipe.

7. **¿Por qué OV5640?**
   Es el sensor identificado por la configuración y por el PID observado en el
   monitor. Entrega imágenes JPEG que procesa el backend.

8. **¿Qué resolución utiliza el firmware?**
   JPEG VGA, `640 × 480`, según `camera_manager.cpp`.

9. **¿Qué protocolo utiliza la comunicación?**
   HTTP en la red local: puerto 80 para estado/captura y puerto 81 para MJPEG.
   No se encontró MQTT en el flujo principal.

10. **¿Cómo se transmite la fotografía?**
    FastAPI solicita `GET /capture` al dispositivo; este devuelve un JPEG y el
    backend guarda los bytes asociados a la vista.

11. **¿Cómo se transmite el video?**
    La placa transmite multipart MJPEG en `/stream` puerto 81. FastAPI intenta
    leerlo con OpenCV; según la ruta de backend puede servir snapshots como
    fallback.

12. **¿Qué sucede si se pierde Wi-Fi?**
    El firmware detecta desconexión y vuelve a intentar con espera creciente.
    Mientras no recupere conectividad, las rutas de cámara remotas no estarán
    disponibles.

13. **¿Qué significa `posture-ai.local`?**
    Es el nombre anunciado por mDNS. Puede no resolverse en todas las redes o
    sistemas; se puede configurar el host con la IP local actual de la placa.

14. **¿Cómo se obtienen las cuatro perspectivas?**
    La interfaz guía al operador y el backend exige el orden `front`, `left`,
    `back`, `right`. La cámara no gira ni selecciona una vista automáticamente.

15. **¿El LED muestra el resultado real del algoritmo?**
    No necesariamente. En el firmware inspeccionado, categorías como
    `acceptable` son parte del endpoint de simulación; no son las métricas
    calculadas por el backend.

16. **¿Qué memoria tiene exactamente el dispositivo?**
    El proyecto declara 16 MB de flash y PSRAM OPI en PlatformIO, pero no fija
    la capacidad física de PSRAM en el módulo. Hay que verificar la etiqueta
    del hardware antes de afirmarla.

### Backend y visión por computador

17. **¿Qué hace FastAPI?**
    Expone rutas HTTP y coordina cámara, pose, evaluación, persistencia,
    comparación, búsqueda y asistente.

18. **¿Qué hace OpenCV?**
    Decodifica JPEG y prepara la imagen para la inferencia; también se utiliza
    para leer MJPEG desde la cámara.

19. **¿Qué es un landmark?**
    Es un punto corporal estimado por el modelo, con identificador y
    coordenadas normalizadas; puede incluir visibilidad y presencia. No es un
    marcador físico colocado sobre el cuerpo.

20. **¿Cuántos landmarks devuelve Pose Landmarker?**
    El servicio trabaja con hasta 33 puntos del modelo de pose.

21. **¿MediaPipe calcula las métricas de Posture AI?**
    No. MediaPipe estima landmarks; `GeometricPostureEvaluationService` aplica
    las fórmulas geométricas después.

22. **¿Cómo se calcula una métrica?**
    Por ejemplo, las vistas front/back calculan inclinación entre pares de
    landmarks visibles; perfiles calculan alineaciones/segmentos. Los valores
    se obtienen de coordenadas de imagen y no son longitudes físicas.

23. **¿Qué sucede si un punto no es visible?**
    El evaluador aplica el mínimo de visibilidad configurado. Si faltan puntos
    requeridos, marca la métrica o perspectiva como no evaluable y evita
    presentar un valor inexistente como cero.

24. **¿Por qué se utilizan umbrales?**
    Para clasificar los valores respecto a reglas experimentales del prototipo.
    No se deben atribuir a normas clínicas.

25. **¿Por qué no es un diagnóstico médico?**
    No tiene calibración anatómica, validación clínica, sensibilidad/especificidad
    demostradas ni supervisión profesional; aplica heurísticas sobre imágenes.

26. **¿Qué significa `ready`?**
    Que las métricas calculables están dentro de los umbrales definidos. No
    significa que una postura sea “correcta” o saludable.

### Persistencia e historial

27. **¿Por qué PostgreSQL?**
    Permite relacionar sujetos, sesiones, evaluaciones, vistas, métricas,
    observaciones y referencias con integridad relacional y consultas
    históricas.

28. **¿Qué aporta JSONB?**
    Preserva el reporte original como documento estructurado, sin impedir que
    métricas y observaciones estén normalizadas para búsquedas y comparaciones.

29. **¿Dónde se guardan las fotografías?**
    En el sistema de archivos local. PostgreSQL conserva ruta, hash, tamaño y
    fecha asociados.

30. **¿Cómo se verifica que una foto corresponde al reporte?**
    Se compara SHA-256 del archivo con los hashes esperados en el reporte y se
    valida la ruta dentro del directorio autorizado.

31. **¿Cómo funciona el historial de versiones?**
    La evaluación conserva un número de versión y una huella de método,
    umbrales y hashes de origen. Existe una versión vigente por sesión; los
    snapshots legacy tienen una marca separada.

32. **¿Cómo se comparan dos evaluaciones?**
    Solo compara dos evaluaciones vigentes del mismo sujeto y métricas
    compatibles. Informa métricas nuevas/ausentes y no comparables.

33. **¿Qué ocurre con un valor base cero en una comparación porcentual?**
    El servicio evita dividir por cero y registra que la variación porcentual
    no se calcula por tener una base cero; la diferencia absoluta aún puede
    describirse si la métrica es comparable.

34. **¿La eliminación de una evaluación borra fotos?**
    La interfaz confirma el borrado y el flujo de almacenamiento elimina la
    carpeta correspondiente. La coherencia entre base y archivos debe probarse
    con fixtures, no borrando evaluaciones reales durante la demo.

### Embeddings, búsqueda y asistente

35. **¿Qué es pgvector?**
    Una extensión/tipo de PostgreSQL para almacenar vectores y consultar
    distancias, usado aquí para buscar textos semánticamente relacionados.

36. **¿Qué modelo genera los embeddings?**
    `intfloat/multilingual-e5-small`, fijado a una revisión del repositorio y
    con dimensión 384; la inferencia está configurada en CPU.

37. **¿Por qué E5 usa prefijos?**
    El código antepone `passage:` a documentos y `query:` a preguntas, como
    requiere el formato de uso del modelo.

38. **¿Qué se indexa?**
    Resúmenes y observaciones derivados de evaluaciones. No se indexan fotos ni
    mensajes del asistente.

39. **¿Cómo se evita mezclar sujetos?**
    La búsqueda requiere código pseudónimo y la consulta SQL filtra por sujeto,
    verifica que el sujeto del embedding coincida con el de la sesión y evalúa
    estado/modelo/revisión. El pseudónimo no es autenticación.

40. **¿Qué diferencia hay entre búsqueda convencional y semántica?**
    Una búsqueda textual suele depender de coincidencia de palabras; la
    semántica ordena textos por distancia entre embeddings. El puntaje no es una
    probabilidad ni similitud clínica.

41. **¿Cómo funciona el RAG?**
    Recupera hechos estructurados y observaciones del sujeto seleccionado,
    limita el contexto y solicita a Ollama una respuesta JSON con fuentes. El
    servicio valida formato, referencias y cifras.

42. **¿Qué modelo generativo se usa?**
    El valor predeterminado del backend es `qwen2.5:3b` servido por Ollama
    local. La disponibilidad física del servicio debe comprobarse el día de la
    defensa.

43. **¿Qué pasa si Ollama no está disponible?**
    El estado del proveedor lo informa y las rutas de chat devuelven un error
    controlado. La captura, MediaPipe e historial no dependen del LLM.

44. **¿El asistente puede inventar una métrica?**
    El servicio limita afirmaciones a fuentes recuperadas, valida referencias
    permitidas y rechaza números no respaldados. Aun así, el LLM puede fallar;
    por eso las respuestas deben revisarse y no presentarse como infalibles.

45. **¿Se envían las fotos a Ollama?**
    No: el contexto descrito usa métricas, observaciones y referencias
    estructuradas, no fotografías. El proveedor está configurado para loopback.

### Seguridad, limitaciones y escalabilidad

46. **¿Cómo se protegen los datos?**
    El backend se documenta en `127.0.0.1`, PostgreSQL enlaza su puerto a
    loopback, y el asistente se limita a Ollama local. No hay autenticación y
    los archivos no tienen cifrado de aplicación confirmado.

47. **¿El código pseudónimo es una contraseña?**
    No. Sirve como identificador/filtro de consultas, pero cualquiera que lo
    conozca podría utilizar rutas que no requieren credenciales. Por eso no se
    debe exponer el prototipo.

48. **¿Qué limitaciones tiene la captura?**
    Resolución, iluminación, encuadre, distancia, perspectiva, oclusiones y
    estabilidad del Wi-Fi afectan la calidad. El equipo debe fijar el entorno
    de demostración y probar las cuatro vistas.

49. **¿Cómo podría escalarse?**
    Primero habría que añadir autenticación/autorización real, gestión segura
    de archivos, auditoría, retención y respaldos; después evaluar carga,
    índices y almacenamiento con datos representativos. No basta con publicar
    el puerto en una red.

50. **¿Qué cambiaría para un uso institucional?**
    Revisión ética/legal, consentimiento y gobernanza de datos, cifrado,
    control de acceso, eliminación verificable, monitoreo, validación
    metodológica y revisión por profesionales. Todo eso excede el prototipo
    actual.

## 9. Plan de demostración en vivo

### Secuencia cronológica

| Paso | Acción | Qué observa el público | Qué explica el expositor | Resultado esperado |
|---:|---|---|---|---|
| 1 | Mostrar equipo y monitor serial. | Sensor detectado y Wi-Fi conectado. | La placa captura y sirve HTTP; no ejecuta el algoritmo de pose. | Firmware arrancado y cámara identificada. |
| 2 | Abrir `http://127.0.0.1:8000` y estado de cámara. | Interfaz y cámara lista. | FastAPI hace de puente local con la ESP32. | `/api/health` 200 y `/api/camera/status` con cámara disponible. |
| 3 | Ver stream. | Fotogramas en vivo. | MJPEG se consulta por separado de las fotos. | Imagen que se actualiza sin bloqueo. |
| 4 | Crear evaluación. | Código pseudónimo, sesión y primera vista. | El backend crea un UUID; el pseudónimo no es identidad autenticada. | Sesión en curso. |
| 5 | Capturar front, left, back y right. | Cambios de guía y avance 1/4–4/4. | Cada captura es un nuevo JPEG de `/capture`. | Cuatro fotos registradas. |
| 6 | Esperar resultado. | Métricas y observaciones por vista. | MediaPipe genera landmarks; el servicio geométrico aplica reglas. | Estado `ready`, `needs_review` o `not_assessable`, según las capturas. |
| 7 | Abrir historial. | Registro y detalle. | Los reportes se versionan y pueden conservar JSONB. | Detalle de la nueva sesión. |
| 8 | Abrir visor de una foto. | JPEG y overlay si es compatible. | El overlay usa landmarks persistidos y hash verificado, no una nueva inferencia. | Fotografía asociada a la perspectiva. |
| 9 | Mostrar comparación, si hay dos evaluaciones válidas del mismo sujeto. | Diferencias compatibles. | Solo son cambios heurísticos. | Métricas comparables o razones de incompatibilidad. |
| 10 | Mostrar búsqueda/RAG, solo si hay tiempo y están disponibles. | Resultados con sujeto/fuentes o estado local. | Son funciones complementarias, no requisito del flujo de captura. | Respuesta local con referencias; no diagnóstico. |

### Imprescindible y complementario

- **Imprescindible:** cámara lista, captura real de cuatro perspectivas,
  respuesta de evaluación y explicación de límites.
- **Importante si hay tiempo:** historial, detalle fotográfico y overlay
  verificado.
- **Complementario:** comparación (requiere dos evaluaciones compatibles),
  búsqueda semántica (requiere embeddings listos) y asistente (requiere
  PostgreSQL, contexto y Ollama disponible).

### Plan alternativo

| Falla | Acción inmediata | Qué decir y cómo continuar |
|---|---|---|
| Wi-Fi perdido | Revisar conexión de la placa y del computador a la misma red; esperar reintentos; verificar la IP del monitor. | Explicar que el dispositivo requiere red local; continuar con historial ya guardado si no vuelve. |
| Cámara sin imagen | Consultar primero `/status`, luego `/capture`; comprobar `cameraReady`, alimentación y cableado sin desconectar durante la demo. | Mostrar una evaluación histórica; no afirmar que se capturó en vivo. |
| Stream congelado | Esperar reconexión breve; probar snapshot `/api/camera/capture`; usar fallback si el backend lo ofrece. | Explicar que stream y endpoint de captura son rutas separadas. |
| API/backend falla | Revisar que Uvicorn inició sin excepción y que `/api/health` responde. Reiniciar solo el backend desde su terminal si está autorizado. | No tocar la base o volúmenes durante la sustentación; mostrar registro histórico y explicar el componente que no pudo verificarse. |
| PostgreSQL no disponible | Confirmar health del contenedor sin recrear volúmenes; usar historial en modo compatible solo si la instalación local lo permite. | Aclarar que persistencia avanzada, comparación/RAG pueden quedar deshabilitados. |
| Ollama no disponible | Omitir chat; probar `/api/assistant/status` si no interrumpe el flujo. | Continuar demo principal: la captura y evaluación no dependen de Ollama. |
| Embeddings pendientes | No iniciar indexación justo antes de exponer; usar una consulta conocida solo si el estado indica documentos listos. | Omitir búsqueda semántica y explicar que su índice es complementario. |
| Demostración excede el tiempo | Detener recorridos no esenciales y saltar a resultado e historial. | Priorizar captura, separación de capas y no-diagnóstico. |

## 10. Checklist de preparación

### El día anterior

- [ ] Confirmar que ESP32-S3 y OV5640 arrancan sin errores en serial.
- [ ] Confirmar el PID OV5640 y el estado `cameraReady`.
- [ ] Verificar que la placa y el computador están en la misma red local.
- [ ] Comparar la IP actual del monitor con `POSTURE_AI_CAMERA_URL`; no asumir
  que DHCP conserva la misma IP. Si se edita `.env`, no compartirlo y reiniciar
  FastAPI.
- [ ] Probar desde el mismo computador `/status`, `/capture` y el stream
  `/stream` en puerto 81.
- [ ] Probar los endpoints del backend `/api/health`,
  `/api/camera/status`, `/api/camera/capture` y `/api/camera/pose`.
- [ ] Capturar una sesión de prueba con las cuatro perspectivas y revisar
  orientación, iluminación, distancia y enfoque.
- [ ] Abrir resultado, historial, una fotografía histórica y landmarks si
  existen.
- [ ] Probar comparación solo con dos evaluaciones vigentes del mismo sujeto.
- [ ] Confirmar Compose/PostgreSQL saludables y la revisión Alembic aplicada,
  sin recrear ni borrar volúmenes.
- [ ] Comprobar que frontend y backend locales se sirven correctamente.
- [ ] Verificar estado de embeddings y Ollama únicamente si se mostrarán las
  funciones complementarias.
- [ ] Acordar qué evaluación pseudónima se utilizará; no mostrar nombres ni
  datos personales.
- [ ] Hacer backup coordinado de base y directorio de fotos, y confirmar que
  puede abrirse en un entorno aislado.
- [ ] Asignar roles, practicar transiciones y preparar un plan sin stream/RAG.
- [ ] Confirmar alimentación, cable USB, soporte físico, espacio, iluminación y
  una red Wi-Fi adecuada para el entorno.

### El día de la sustentación

- [ ] Conectar la ESP32 y comprobar que el monitor usa el puerto serial correcto.
- [ ] Confirmar Wi-Fi, dirección vigente y acceso desde el computador.
- [ ] Arrancar PostgreSQL sin eliminar el volumen existente.
- [ ] Iniciar FastAPI en `127.0.0.1`; no cambiarlo a `0.0.0.0`.
- [ ] Iniciar React/Vite en loopback si se usa modo desarrollo, o abrir el build
  servido localmente.
- [ ] Verificar que no queda otro backend obsoleto usando el puerto 8000.
- [ ] Confirmar `cameraReady`, snapshot JPEG y stream.
- [ ] Tener listo el encuadre para las cuatro vistas y mostrar solo a una
  persona que haya consentido participar.
- [ ] No iniciar generación de embeddings ni descargas de modelos durante la
  exposición.
- [ ] Mantener Ollama como opcional; no detener el flujo principal para
  solucionar el asistente.
- [ ] No usar `docker compose down -v`, no borrar la base ni eliminar
  evaluaciones reales como parte de una prueba.
- [ ] No exponer servicios locales a Internet o a una red pública.

### Arranque local de referencia

Desde Git Bash en la raíz, el formato de ruta usa `/`:

```bash
backend/.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload --env-file backend/.env
```

En PowerShell, usa rutas Windows:

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload --env-file backend\.env
```

Si el puerto ya está ocupado, detén desde su propia terminal únicamente la
instancia que el equipo reconoce como su backend; no finalices procesos por
nombre. Tras cambiar variables de entorno, detén e inicia el backend para que
las vuelva a cargar.

## 11. Conclusiones y trabajo futuro

### Resultados que sí se pueden defender

- Existe firmware PlatformIO/Arduino para ESP32-S3 que inicializa una OV5640 y
  ofrece endpoints HTTP para estado, JPEG y MJPEG.
- El backend local integra FastAPI, OpenCV, MediaPipe Pose Landmarker,
  evaluación geométrica heurística y observaciones deterministas.
- El flujo ordinario organiza cuatro vistas y conserva la sesión y las fotos
  localmente.
- El esquema relacional contempla sujetos pseudónimos, sesiones, evaluaciones
  versionadas, perspectivas, métricas, observaciones, fotografías, pose,
  embeddings y conversaciones.
- El cliente React ofrece rutas de captura, historial, detalle, visor,
  comparación, búsqueda semántica, asistente y configuración.
- E5 y Ollama están configurados para ejecución local en la arquitectura del
  proyecto; su disponibilidad debe comprobarse antes de mostrarlos.
- La revisión puntual de esta guía confirmó respuesta directa del dispositivo
  para estado y captura JPEG, pero encontró que la ruta de cámara a través del
  backend requería actualizar la IP configurada y reiniciar FastAPI.

### Trabajo futuro propuesto, no implementado

1. Repetir pruebas físicas con protocolo de encuadre, distancia, iluminación y
   posición documentados.
2. Evaluar reproducibilidad y error de landmarks en condiciones definidas,
   mediante un protocolo académico aprobado.
3. Calibrar cámara si se requieren unidades físicas; no inferirlas de
   coordenadas normalizadas sin calibración.
4. Definir consentimiento informado, finalidad, retención y eliminación de
   fotos.
5. Implementar autenticación y autorización por sujeto antes de cualquier
   instalación multiusuario.
6. Añadir backups automatizados, restauración probada y monitoreo de integridad
   de archivos.
7. Evaluar los algoritmos con datasets representativos y revisión profesional
   antes de formular cualquier afirmación clínica.
8. Medir carga y capacidad del computador para MediaPipe, PostgreSQL, E5 y el
   modelo local de lenguaje.

## Datos que el equipo debe completar o confirmar

- [ ] Nombres y códigos de los demás integrantes.
- [ ] Duración oficial asignada por el docente y distribución definitiva de
  intervenciones.
- [ ] Modelo exacto impreso en el módulo ESP32-S3/WROOM y capacidad física de
  flash/PSRAM del hardware utilizado.
- [ ] Condiciones de red del lugar, banda Wi-Fi admitida por la placa,
  restricciones de aislamiento entre clientes y estabilidad de mDNS.
- [ ] IP vigente del dispositivo y valor correcto de
  `POSTURE_AI_CAMERA_URL` en la configuración local. No incluir esas
  direcciones ni secretos en diapositivas o repositorio.
- [ ] Resultado de volver a probar `/api/camera/status`, `/api/camera/capture`
  y `/api/camera/stream` después de actualizar esa URL y reiniciar FastAPI.
- [ ] Confirmación física de stream continuo y captura de las cuatro
  perspectivas en el lugar y con la iluminación de la exposición.
- [ ] Confirmación de funcionamiento del evaluador con las capturas de
  demostración y revisión de su salida `ready`, `needs_review` o
  `not_assessable`.
- [ ] Revisión de salud del PostgreSQL, extensión pgvector y migración aplicada
  en el equipo que se usará; esta guía inspeccionó archivos de migración, pero
  no consultó el estado de la base en vivo.
- [ ] Confirmación de qué funciones adicionales se mostrarán: visor,
  comparación, embeddings/búsqueda y asistente Ollama.
- [ ] Consentimiento de cualquier persona que aparezca en fotografías o en la
  demostración; uso de códigos pseudónimos y ninguna información personal.
- [ ] Disponibilidad de alimentación, cables, soporte, espacio, privacidad y
  respaldo local durante la sustentación.

## Fuentes del repositorio consultadas

- `README.md`, `docs/README.md`,
  `docs/ARQUITECTURA_DEL_SISTEMA.md`,
  `docs/COMPONENTES_Y_RESPONSABILIDADES.md`,
  `docs/HEURISTICAS_Y_EVALUACION_POSTURAL.md`.
- `platformio.ini`, `src/main.cpp`, `src/camera_manager.cpp`,
  `src/wifi_manager.cpp`, `src/http_server.cpp`, `src/posture_state.cpp`,
  `include/web_ui.h`.
- `backend/README.md`, `backend/compose.yaml`, `backend/app/config.py`,
  `backend/app/main.py`, `backend/app/db/models.py`,
  `backend/app/db/store.py`.
- `backend/app/services/camera_service.py`,
  `backend/app/services/evaluation_service.py`,
  `backend/app/services/pose_service.py`,
  `backend/app/services/geometric_posture_evaluation_service.py`,
  `backend/app/services/posture_observation_service.py`,
  `backend/app/services/evaluation_comparison_service.py`.
- `backend/app/services/local_embedding_model.py`,
  `backend/app/services/semantic_search_service.py`,
  `backend/app/services/ollama_local_provider.py`,
  `backend/app/services/posture_assistant_service.py`.
- Migraciones Alembic `0759958bcd06`, `bd8d31ebd450`,
  `7a72b7c1d9e3`, `c13f09a6b814`, `d45c73e6a10f`.
- `frontend/README.md`, `frontend/src/app/App.tsx`,
  `frontend/src/features/capture/CapturePage.tsx`,
  `frontend/src/features/history/HistoryPage.tsx`,
  `frontend/src/features/viewer/ViewerPage.tsx`,
  `frontend/src/features/comparison/ComparisonPage.tsx`,
  `frontend/src/features/search/SearchPage.tsx`,
  `frontend/src/features/assistant/AssistantPage.tsx`,
  `frontend/src/lib/api.ts`.

No se copiaron ni expusieron credenciales o variables secretas; no se modificó
código/firmware, no se consultó ni modificó la base de datos, no se ejecutaron
migraciones, no se borraron datos y no se realizaron commits. Las
comprobaciones de cámara descritas son puntuales y no sustituyen una prueba
integral en el lugar de la sustentación.
