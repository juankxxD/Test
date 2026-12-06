# Diseño de persistencia e IA local

## Alcance y principios

Este documento propone la evolución del backend actual hacia PostgreSQL,
SQLAlchemy 2, Alembic y pgvector. Es un diseño, no una implementación. Se
preservan el flujo de captura, los contratos públicos que ya consume la
interfaz y los resultados experimentales; no se modifican MediaPipe, las
fórmulas ni los umbrales.

Principios:

- Ejecutar API, base de datos, generación de embeddings y, si se incorpora,
  el modelo generativo localmente. No enviar fotografías ni datos de
  participantes a servicios externos.
- Mantener los JPEG originales como archivos locales y conservar su SHA-256.
- Mantener cada informe original completo e inmutable en JSONB; extraer
  métricas/observaciones a tablas solo para consultar, comparar e indexar.
- Tratar los estados como resultados de software experimentales, no como
  diagnósticos ni recomendaciones clínicas.
- Migrar de forma aditiva: mantener las rutas actuales y validar
  compatibilidad antes de retirar el almacenamiento JSON/CSV.
- Mantener separado el contrato de landmarks del dataset. La Fase 5 añade
  snapshots de pose para el flujo interactivo en una tabla propia, ligados a
  una versión concreta de evaluación y al hash de su fotografía; no reutiliza
  ni mezcla los artefactos de exportación del dataset.

## 1. Arquitectura actual inspeccionada

### Componentes y flujo

El backend FastAPI concentra las rutas, dependencias e interfaz HTML/JavaScript
en [`backend/app/main.py`](../backend/app/main.py). Durante su ciclo de vida
crea `CameraService`, `PoseService`, `EvaluationService` y
`DatasetExportService`. `GeometricPostureEvaluationService` y
`PostureObservationService` son servicios deterministas separados.

El flujo de evaluación guiada es:

1. `POST /api/evaluations` genera un UUID y crea un directorio con
   `evaluation.json`, estado `in_progress`, modalidad `standing` y mapa de
   capturas vacío.
2. `POST /api/evaluations/{id}/captures/{view}` obtiene un JPEG de la cámara y
   persiste las vistas, en orden, `front`, `left`, `back`, `right`. Cada JPEG
   se escribe como `{view}.jpg`; el manifest registra hora y tamaño. Cuatro
   fotos cambian el estado de captura a `completed`.
3. `GET /api/evaluations/{id}` lee las cuatro fotos, calcula SHA-256, pasa las
   imágenes guardadas por `PoseService`, evalúa landmarks y guarda
   `posture_evaluation` en `evaluation.json`. Reutiliza el resultado guardado
   si coinciden método `geometric_heuristic_v3`, umbrales, hashes y estado.
   Si algo cambia, recalcula y reemplaza el resultado persistido actual.
4. `PostureObservationService.generate()` construye el resumen y las
   observaciones de respuesta. Hoy estas observaciones no se persisten.
5. `GET /api/evaluations` lista por fecha y
   `DELETE /api/evaluations/{id}` elimina su directorio completo.

El segundo flujo, separado, es el dataset piloto. Sus rutas `/api/dataset/*`
requieren registrar primero una autorización escrita verificada por operador,
crean sesiones con `participant_id` de forma `P-...` y aceptan intentos
repetibles por vista. `DatasetExportService` guarda consentimientos y sesiones
como JSON, filas de intentos en `metadata/manifest.csv`, JPEG originales bajo
`images/{participant_id}/{session_id}/`, y respuestas MediaPipe versionadas
como JSON de landmarks. Usa journal de captura, escritura atómica, SHA-256,
recuperación al reiniciar y validación de contratos JSON Schema. El cierre
genera un resumen derivado de integridad/completitud y de landmarks; no es el
mismo informe geométrico que entrega la evaluación guiada.

La configuración en [`backend/app/config.py`](../backend/app/config.py) define
rutas locales por defecto `backend/data/evaluations` y
`backend/data/posture_dataset_v1`, configurables por entorno. El repositorio
contiene cinco directorios de evaluación con `evaluation.json` y fotos
parciales o completas. En la inspección no se encontraron artefactos bajo
`backend/data/posture_dataset_v1`.

### Contratos reales de servicios

- `PoseService.detect(image_bytes: bytes) -> dict`: incluye `pose_detected`,
  `landmarks` (hasta 33; cada punto actual incluye `id`, `x`, `y`, `z` y
  `visibility`), `connections` y `readiness`. Las coordenadas `x/y` son
  normalizadas respecto a la imagen y `z` es profundidad relativa estimada,
  no una medida métrica. No se devuelven world landmarks en el contrato
  actual.
- `GeometricPostureEvaluationService.evaluate(poses_by_view, *,
  capture_session_complete, unavailable_reasons=None) -> dict`: el informe
  actual contiene `capture_session_complete`,
  `posture_evaluation_status`, `method`, `medical_disclaimer`, `thresholds`,
  `views`, `summary` y, al guardarse para evaluación, `source_sha256`.
  Cada vista aporta estado, métricas y observaciones geométricas. El método
  que se inspeccionó declara `geometric_heuristic_v3`.
- `PostureObservationService.generate(geometric_evaluation, *,
  posture_evaluation_available) -> dict`: devuelve `status`,
  `capture_session_complete`, `posture_evaluation_available`, `summary`,
  `aspects_observed`, `views_requiring_review`, agrupación `views` y
  `disclaimer`. Cada observación incluye título, descripción, severidad,
  métricas relacionadas y vista.
- `EvaluationService` persiste el JSON de sesión y las cuatro imágenes
  legadas; `DatasetExportService` persiste intentos y artefactos de dataset.
  Actualmente no existe un repositorio SQL.

### Pruebas y dependencias

Las pruebas están en `backend/tests/`: `test_api.py`,
`test_geometric_posture_evaluation_service.py`,
`test_posture_observation_service.py`, `test_dataset_contracts.py`,
`test_dataset_export_service.py` y `test_dataset_export_api.py`. Cubren
contratos de respuesta, orden de vistas, cache por hashes/método/umbrales,
errores de almacenamiento, integridad, reintentos, autorización, recuperación
de capturas y validación de schemas. Usan fakes para cámara/pose, directorios
temporales, JPEG de prueba y `httpx`/ASGI.

[`backend/requirements.txt`](../backend/requirements.txt) contiene FastAPI,
httpx, jsonschema, MediaPipe, NumPy, OpenCV y Uvicorn; el archivo dev añade
pytest. No están declarados SQLAlchemy, Alembic, driver PostgreSQL ni pgvector.
No se encontró `Dockerfile`, `docker-compose.yml`/`compose.yaml` ni carpeta
Alembic en la estructura inspeccionada.

### Diferencias de contrato que debe preservar la migración

| Aspecto | Evaluación guiada | Dataset piloto |
|---|---|---|
| Vistas | `front`, `left`, `back`, `right` | `front`, `left_profile`, `back`, `right_profile` |
| Estado de captura | `in_progress`, `completed` | `open`, `closed`; cada intento tiene su propio estado |
| Estados de evaluación | `ready`, `needs_review`, `not_assessable` | resumen derivado: `pending`, `ready`, `not_assessable` |
| Reintentos | Un único JPEG por vista y orden fijo | Múltiples intentos; se selecciona uno por vista |
| Resultado | Informe geométrico v3 y observaciones derivadas | Landmarks y validez/integridad de captura |
| Consentimiento | No se registra en este flujo actual | Consentimiento local asociado a participante |

No mapear `left`/`right` silenciosamente a los nombres canónicos en el
almacenamiento. Mantener el valor de origen y hacer una traducción explícita
en la frontera API si la interfaz futura unifica nombres. Para compatibilidad,
el UUID legado debe resolverse mediante `legacy_id` en las rutas actuales;
nuevas evaluaciones pueden tener UUID propio y distinto de la sesión.

## 2. Arquitectura propuesta

```mermaid
flowchart LR
  UI["Interfaz web actual"] --> API["FastAPI: rutas y esquemas"]
  API --> SVC["Servicios existentes<br/>cámara, pose, geometría, observaciones"]
  API --> APP["Servicios de aplicación / repositorios"]
  APP --> ORM["SQLAlchemy 2"]
  ORM --> DB[("PostgreSQL + pgvector<br/>Docker Compose local")]
  APP --> FS["Almacén local de archivos<br/>JPEG y artefactos"]
  OBS["Observaciones persistidas"] --> EMB["Worker local de embeddings<br/>384 dimensiones"]
  EMB --> DB
  CHAT["Asistente RAG local"] --> APP
  CHAT --> DB
  CHAT --> LLM["Modelo generativo local opcional"]
```

Separar por responsabilidad, no duplicar la lógica geométrica:

- **API:** conservar FastAPI y las rutas actuales; añadir esquemas Pydantic para
  las nuevas operaciones.
- **Aplicación:** orquestar transacciones, creación/cierre de sesiones,
  historial, comparaciones, búsqueda y autorización de alcance.
- **Persistencia:** repositorios SQLAlchemy para entidades/tablas y migraciones
  Alembic. No hacer consultas SQL desde el modelo conversacional.
- **Archivos:** servicio de almacenamiento local con rutas relativas, hashes,
  escritura atómica y reconciliación de archivos pendientes/huérfanos.
- **IA local:** generación de embeddings en el backend o worker local. Un
  servidor/modelo generativo local es opcional; no debe ser necesario para
  capturar o consultar evaluaciones normales.

Compose debe fijar versiones de PostgreSQL y de la imagen pgvector, exponer
PostgreSQL solo a loopback, usar volumen persistente para datos SQL y un
directorio/volumen local para fotos. La API puede ejecutarse inicialmente
fuera de Docker y conectarse al puerto local de Compose, o añadirse como
servicio Compose tras verificar MediaPipe, acceso a cámara/ESP32 y rutas de
archivos en Windows/Docker Desktop. No incluir claves o contraseñas en
versionamiento; usar `.env` local ignorado por Git.

## 3. Modelo relacional propuesto

UUID como claves primarias; timestamps con zona UTC; restricciones CHECK,
unicidad e índices en claves foráneas. Nombres de estado y vista de origen se
almacenan tal como se reciben. El pseudónimo no debe incluir nombre, correo ni
otra identidad directa.

```mermaid
erDiagram
  PERSON ||--o{ CONSENT : autoriza
  PERSON ||--o{ CAPTURE_SESSION : participa
  CONSENT ||--o{ CAPTURE_SESSION : habilita
  CAPTURE_SESSION ||--o{ CAPTURE_ATTEMPT : contiene
  CAPTURE_ATTEMPT ||--o{ FILE_ASSET : produce
  CAPTURE_SESSION ||--o{ EVALUATION : recibe
  EVALUATION ||--|{ EVALUATION_PERSPECTIVE : desglosa
  EVALUATION_PERSPECTIVE ||--o{ METRIC : cuantifica
  EVALUATION_PERSPECTIVE ||--o{ OBSERVATION : describe
  CAPTURE_ATTEMPT ||--o{ EVALUATION_PERSPECTIVE : fuente
  FILE_ASSET ||--o{ EVALUATION_PERSPECTIVE : imagen_fuente
  OBSERVATION ||--o| OBSERVATION_EMBEDDING : vectoriza
```

### Entidades, campos y relaciones

| Tabla | Campos/restricciones recomendados | Relaciones y finalidad |
|---|---|---|
| `person` | `id UUID PK`, `pseudonym UNIQUE NOT NULL`, `created_at`, `retention_status`; sin campos de identidad civil | Un participante pseudónimo. `participant_id` del dataset se conserva como alias de origen único hasta resolver su mapeo. |
| `consent` | `id UUID PK`, `person_id FK`, `form_version`, `status`, `recorded_at`, `revoked_at`, `scope JSONB` mínimo | Conserva la trazabilidad del flujo existente de autorización escrita. No guardar la imagen del formulario ni considerar `written_authorization_confirmed` prueba criptográfica. |
| `capture_session` | `id UUID PK`, `person_id FK NULLABLE durante importación histórica`, `consent_id FK NULLABLE solo para legado`, `source` (`guided`/`dataset`/`import`), `modality`, `protocol_version`, `status`, `created_at`, `closed_at`, `legacy_id UNIQUE` | Une los flujos. El `NULL` temporal permite importar evaluaciones legadas que no tienen persona/consentimiento; toda sesión nueva debe aplicar la decisión de consentimiento que se tome. El `legacy_id` conserva el UUID que hoy usa la API como ID de evaluación/sesión. |
| `capture_attempt` | `id UUID PK`, `session_id FK`, `view_original`, `protocol_order`, `attempt_number`, `capture_status`, `quality_status`, `selected_for_view`, `orientation_source`, timestamps, `metadata JSONB` | Un registro por intento, incluyendo fallidos y fallas de cámara/storage. `UNIQUE(session_id, view_original, attempt_number)`. Para el flujo guiado existe un intento exitoso por vista; para dataset puede haber varios. |
| `file_asset` | `id UUID PK`, `attempt_id FK`, `kind` (`photo`, `landmarks`, `report_export`), `relative_path UNIQUE`, `mime_type`, `sha256`, `size_bytes`, `width`, `height`, `integrity_status`, `retention_status`, `created_at` | Vincula archivos a su captura y, por transitividad, sesión/evaluación. Mantiene manifiesto de integridad; el contenido binario no va a PostgreSQL. |
| `evaluation` | `id UUID PK`, `session_id FK`, `legacy_id UNIQUE NULL`, `status`, `capture_session_complete`, `method`, `thresholds JSONB`, `source_sha256 JSONB`, `report_schema_version`, `report JSONB NOT NULL`, `created_at`, `supersedes_id FK NULL`, `is_current` | Una fila por versión de cálculo. Permite conservar informes previos en vez de sobreescribir al detectar cambio de fotos/método/umbrales. `report` guarda el objeto completo exacto con método, umbrales, vistas, resumen y disclaimer. |
| `evaluation_perspective` | `id UUID PK`, `evaluation_id FK`, `view_original`, `status`, `capture_attempt_id FK`, `source_asset_id FK`, `details JSONB`; `UNIQUE(evaluation_id, view_original)` | Relaciona cada perspectiva de un informe con captura/archivo usados y guarda el detalle de vista necesario para comparar. |
| `metric` | `id UUID PK`, `perspective_id FK`, `name`, `value DOUBLE PRECISION NULL`, `unit`, `threshold DOUBLE PRECISION NULL`, `status`, `details JSONB` | Extracción consultable de cada métrica. `details` preserva `label`, `landmark_ids`, texto original y campos futuros; el reporte JSONB sigue siendo canónico. |
| `observation` | `id UUID PK`, `perspective_id FK`, `title`, `text`, `severity`, `related_metrics JSONB`, `source_schema_version`, `created_at` | Snapshot de las observaciones que hoy se generan en cada GET, para histórico/semántica reproducibles. Asociar a una evaluación concreta. |
| `observation_embedding` | `observation_id PK/FK`, `embedding vector(384)`, `model_name`, `model_revision`, `text_sha256`, `created_at` | Exactamente un vector por versión de texto/modelo; regenerar si cambia cualquiera de esos datos. |

La perspectiva puede referenciar `capture_attempt` y `file_asset` directamente
para conservar de forma inequívoca el JPEG utilizado. La base no debe depender
de nombres de archivo para reconstruir relaciones. Almacenar el JSON original
de evaluación antes de descomponer métricas: validar en escritura que las filas
extraídas y estados concuerdan con `report`, y conservar `report_schema_version`
para futuras versiones.

### Persistencia de fotografías y reportes

- Conservar los JPEG originales byte por byte, como hace hoy el exportador del
  dataset. Propuesta de raíz local configurable,
  `backend/data/objects/{primeros_2_caracteres_hash}/{asset_uuid}.jpg`;
  la base guarda solo ruta relativa, tipo MIME, tamaño, dimensiones y SHA-256.
  Evitar incluir `participant_id` en nombres/rutas nuevas.
- Guardar primero a staging con escritura temporal/fsync y renombrado atómico;
  validar JPEG y hash; luego insertar/confirmar filas. Si falla el commit,
  limpiar staging; si se interrumpe el proceso, reconciliar journal y
  huérfanos al iniciar. Mantener patrón de recuperación existente del dataset.
- La inserción SQL y el filesystem no forman una transacción ACID conjunta.
  Definir estados `pending`/`stored`/`failed` y job de reconciliación; no
  devolver éxito hasta que el activo sea verificable.
- Responder fotos solo por endpoint con autorización de alcance y
  `Cache-Control: no-store`; no exponer rutas absolutas.
- Preservar el objeto JSON completo del informe en `evaluation.report` JSONB.
  Tabla `metric` y `observation` son proyecciones para uso eficiente, nunca
  sustitutos del informe recibido/emitido.

### SQLAlchemy 2 y Alembic

Añadir una capa `db` con engine/sessionmaker, modelos declarativos tipados y
repositorios que usen `select()` y transacciones explícitas. Inyectar sesión de
base por dependencia FastAPI; no compartir una `Session` entre requests ni
reutilizar una sesión síncrona en operaciones concurrentes. Para primera
entrega, driver síncrono Psycopg 3 y sesiones SQLAlchemy síncronas ejecutadas
por rutas síncronas o mediante el pool de hilos de FastAPI; adoptar async solo
si el backend completo lo necesita. Alembic administra todas las revisiones;
`create_all()` no sustituye migraciones.

La primera migración crea tablas, constraints e índices; la siguiente instala
pgvector mediante `CREATE EXTENSION vector` en migración versionada. Requerir
imagen de PostgreSQL que ya incluya la extensión; no descargarla desde Internet
en el arranque. Migraciones separadas deben soportar actualizar y documentar
downgrade siempre que sea seguro.

## 4. Historial y comparación

El historial lista evaluaciones por persona con cursor, orden descendente
`created_at, id`, filtros de fecha/estado y tamaño de página limitado. Incluir
estado de captura distinto del estado postural y exponer método/versionado para
interpretar cada registro. No ejecutar MediaPipe ni recalcular geometría al
listar.

La comparación acepta IDs de evaluación y verifica que todos pertenezcan a la
misma persona/ámbito autorizado. Para cada métrica, solo calcular delta si
coinciden `name`, perspectiva canónica resuelta, unidad y semántica de cálculo.
Mostrar valor original, valor posterior, delta firmado y `comparable: false`
con razón si faltan datos o difieren métodos/protocolos. `not_assessable`, null,
perspectiva ausente o distinta configuración no deben convertirse en cero ni
en equivalencia. La comparación es descriptiva y no interpreta mejora/declive
clínico. Mantener a la vista `medical_disclaimer`.

La primera implementación de comparación histórica usa las versiones vigentes
(`is_current`) de dos evaluaciones y consulta las filas normalizadas por sujeto,
perspectiva y nombre de métrica. La diferencia porcentual no se calcula con
valor anterior cero. Solo se describe una mejora o empeoramiento heurístico si
el estado cambia entre `exceeds_threshold` y `within_threshold`; los cambios de
valor sin ese cambio de estado no reciben una dirección. Esto no es una
interpretación clínica. La evolución temporal incluye también registros donde
la métrica está ausente o no es comparable, para impedir gráficos engañosos.

Nueva evaluación no reemplaza la anterior: añadir fila relacionada mediante
`supersedes_id`, conservar hashes, thresholds y reporte de la versión previa.
Marcar el cálculo vigente por sesión, sin borrar historia; una reevaluación por
cambio de entrada/configuración produce un nuevo snapshot.

## 5. Endpoints propuestos

Conservar los endpoints actuales durante la transición. Mantener el contrato
actual de `/api/evaluations/{id}` y su `posture_observations`, adaptando
internamente su almacenamiento. Las rutas sugeridas son aditivas:

| Método y ruta propuesta | Uso |
|---|---|
| `POST /api/people` | Crear participante con pseudónimo generado/validado; nunca recibe datos civiles. |
| `POST /api/people/{person_id}/consents` | Registrar versión/estado de autorización y alcance antes de asociar sesiones nuevas. |
| `POST /api/sessions` | Crear sesión de captura vinculada a persona, consentimiento y protocolo. |
| `GET /api/sessions/{session_id}` | Estado y perspectivas/intentos sin cargar archivos binarios. |
| `GET /api/people/{person_id}/evaluations?from=&to=&status=&cursor=&limit=` | Historial paginado; resumen mínimo sin fotografías. |
| `GET /api/evaluations/{evaluation_id}` | Detalle completo compatible: informe JSON, observaciones, métricas y URLs de fotos autorizadas. |
| `POST /api/evaluations/{evaluation_id}/revisions` | Solicitar evaluación explícita bajo versión de método/configuración; crea nuevo snapshot. |
| `POST /api/evaluations/compare` | Body con IDs; respuesta con detalles por métrica, valores, delta, compatibilidad y disclaimer. |
| `GET /api/subjects/{subject_code}/metrics/{metric_name}/evolution?view=` | Evolución paginada de una métrica en una perspectiva. |
| `POST /api/observations/search` | Búsqueda semántica filtrada por persona, fechas, perspectivas y top-k limitado; devuelve texto fuente, score y evaluación. |
| `POST /api/assistant/ask` | Body con pregunta, persona/ámbito y filtros/IDs; devuelve respuesta, citas exactas y límites. No acepta SQL, ruta de archivo ni URL de modelo. |
| `DELETE /api/people/{person_id}` | Eliminación coordinada/registrada de sesiones, fotos, evaluaciones, embeddings y estado de consentimiento conforme a retención. |
| `GET /api/evaluations/{evaluation_id}/captures/{view}` | Mantener ruta existente, reforzar comprobación de autorización antes de `FileResponse`. |

Usar Pydantic para limitar cuerpo, longitud de pregunta, filtros y top-k;
validar UUIDs y errores con códigos claros. Para historial y resultados
semánticos, soportar paginación y no devolver todos los informes en una sola
respuesta. No hacer que las nuevas rutas dependan de cambios a la interfaz
actual.

## 6. Embeddings y pgvector

Generar vectores exclusivamente para texto de observaciones y resúmenes
deterministas; nunca para fotografías, landmarks ni valores numéricos de
métricas. El modelo inicial implementado es `intfloat/multilingual-e5-small`,
384 dimensiones, revisión fijada
`614241f622f53c4eeff9890bdc4f31cfecc418b3` (licencia MIT según la ficha del
modelo). Se descargan los pesos bajo demanda del operador; la inferencia se
ejecuta localmente en CPU con `local_files_only`, sin enviar consultas ni
reportes fuera del equipo.

Normalizar texto mediante Unicode NFKC y espacios estables; usar los prefijos
E5 `passage:` para documentos y `query:` para consultas. Registrar hash del
contenido, modelo/revisión, fecha y dimensión, guardando `vector(384)`. Usar
distancia coseno `<=>`; la búsqueda exacta es suficiente inicialmente y no se
añade HNSW hasta medir un volumen que lo justifique. La dimensión es un
contrato: otra salida exige migración/versionado, no truncar ni rellenar.

La indexación se ejecuta por lotes en un worker de fondo y reutiliza una única
carga del modelo por proceso. Los documentos tienen estados `pending`, `ready`
y `failed`, son idempotentes por evaluación/tipo/fuente/modelo/revisión, y se
regeneran si cambia el hash o la revisión. La búsqueda filtra obligatoriamente
por sujeto y permite perspectiva/tipo; devuelve evaluación y versión fuente.
El score no es una probabilidad ni diagnóstico. Se excluyen fotografías e
identificadores del texto embebido y se limita la longitud.

## 7. Asistente RAG con acceso controlado

Pipeline local propuesto:

1. Validar identidad local y autorización; resolver ámbito `person_id` desde
   sesión autenticada, no confiar en un ID arbitrario del body.
2. Rechazar preguntas fuera del ámbito y limitar longitud, filtros y número
   de fuentes.
3. Buscar por embedding solo sobre observaciones autorizadas. Opcionalmente
   aplicar búsqueda léxica local y combinar resultados para nombres de métricas
   exactos.
4. Recuperar filas fuente y el fragmento necesario del reporte/métricas con
   SQLAlchemy. Consultas parametrizadas/read-only; jamás ejecutar texto SQL,
   herramientas arbitrarias, shell, URLs o consultas generadas por el LLM.
5. Si se usa generador, ejecutarlo localmente. Incluir en contexto solo las
   observaciones/métricas necesarias, su fecha y citas ID; no cargar JPEGs.
6. Responder únicamente con referencias trazables a evaluaciones y
   perspectivas. Si el soporte es insuficiente, indicar que no hay datos
   suficientes. Separar hechos registrados de explicación redactada.
7. Devolver `answer`, `sources` (evaluation ID/fecha/vista/métrica/fragmento),
   `insufficient_evidence` y disclaimer. No presentar categorías como
   diagnóstico, causalidad, plan terapéutico ni recomendación médica.

El modelo no tiene acceso directo a la base, filesystem, cámara, ni API de
captura. Un modelo generativo externo no se habilita por configuración por
defecto; cualquier cambio exigiría evaluación de privacidad y consentimiento
explícito, pero no es parte de esta arquitectura local.

La API actual no implementa autenticación. `127.0.0.1` evita escuchar en la
LAN, pero no constituye control de acceso entre procesos/usuarios locales.
Antes de habilitar datos por persona, definir autenticación local y verificar
autorización en todas las rutas de detalle/foto/historial/búsqueda/chat. No
exponer el contenedor PostgreSQL ni FastAPI a `0.0.0.0` sin una decisión
explícita de seguridad.

### Implementación local del asistente (fase 4)

La implementación usa Ollama local mediante HTTP en loopback. `qwen2.5:3b` es
el valor inicial configurable; la aplicación comprueba el servicio y el modelo
sin descargar pesos durante el arranque. Las preguntas numéricas se resuelven
con métricas SQL; las observaciones se recuperan con pgvector filtrando por el
sujeto y por evaluaciones vigentes. El generador recibe un contexto compacto,
sin fotografías ni reportes completos. La salida JSON valida las fuentes
devueltas y rechaza valores numéricos no respaldados por el contexto.

Las conversaciones y mensajes se almacenan en tablas separadas con sus claves
de cita; eliminar una evaluación elimina sus referencias estructuradas y
eliminar una conversación elimina sus mensajes. Los códigos pseudónimos y UUID
no son autenticación: la aplicación sigue siendo solo para uso local hasta que
se implemente autorización real.

## 8. Respaldo, restauración y borrado

- **Respaldo:** PostgreSQL mediante `pg_dump` formato custom con versión,
  fecha y checksum; incluir todos los archivos de fotos/artefactos y
  configuración necesaria. Los IDs/rutas en la base y los archivos deben
  representar el mismo punto lógico: pausar escrituras o usar un procedimiento
  consistente (staging/snapshot + marcador) y validar inventario/hash.
- **Protección:** cifrar backups y disco según el riesgo del dispositivo,
  mantenerlos localmente, controlar acceso y documentar retención. No incluir
  `.env`, secrets ni artefactos de depuración innecesarios.
- **Restauración:** restaurar primero a un entorno aislado, aplicar/confirmar
  migraciones compatibles, validar constraints, filas, integridad SHA-256 y
  referencias a archivos; probar lectura de evaluaciones y fotos antes de
  reabrir el servicio. Ensayar periódicamente, no solo crear backups.
- **Borrado de persona:** transacción que marca estado de borrado y elimina o
  anonimiza consentimiento/filas según política; después purgar embeddings y
  eliminar archivos conocidos con seguridad de ruta; registrar resultado sin
  conservar el pseudónimo o metadatos personales eliminados. Reconciliar fallos
  parciales de filesystem.
- **Retención de backups:** el borrado en tablas/archivos activos no elimina
  automáticamente copias, WAL ni backups antiguos. Definir plazo de expiración
  documentado y verificación de purga; no prometer borrado inmediato de copias
  inmutables. Si se exige borrado rápido, estudiar cifrado por persona y
  destrucción de claves antes de implementarlo.
- **Desinstalación:** separar volumen de PostgreSQL y directorio de fotos del
  contenedor para no perderlos al recrearlo; eliminación de volumen solo con
  operación explícita y confirmada.

## 9. Estructura de carpetas propuesta

```text
backend/
  Dockerfile                         # opcional tras validar MediaPipe en contenedor
  compose.yaml                      # PostgreSQL/pgvector local; API opcional
  alembic.ini
  migrations/
    env.py
    versions/
  app/
    db/
      base.py
      session.py
      models/
      repositories/
    schemas/                         # Pydantic: historial, comparación, IA
    api/                             # routers nuevos, manteniendo rutas actuales
    services/
      history_service.py
      comparison_service.py
      semantic_search_service.py
      assistant_service.py
      file_storage_service.py
      embedding_service.py
    ...                              # servicios existentes se mantienen
  data/
    evaluations/                     # legado durante migración
    posture_dataset_v1/              # legado durante migración
    objects/                         # nuevo almacén local de activos
    models/                          # modelos locales, no subir pesos al repo
```

Mantener `main.py` sin convertirlo de una vez en una refactorización amplia:
extraer rutas solo junto con las nuevas funcionalidades o cuando haga falta
para inyectar dependencias con claridad. La UI actual no se reemplaza.

## 10. Riesgos y decisiones pendientes

1. **Vínculo de identidad:** el flujo guiado actual no tiene persona ni
   consentimiento; el dataset sí tiene `participant_id` y consentimiento.
   Definir si se requiere consentimiento para toda foto nueva, cómo mapear
   pseudónimos existentes y si una persona puede tener múltiples protocolos.
2. **Compatibilidad de perspectivas/estados:** hay aliases legacy y estados
   distintos entre flujo guiado y dataset. Resolver en esquema/API sin perder
   información de origen; no etiquetar `pending` como un resultado geométrico.
3. **Legado:** el ejemplo persistido incluye `geometric_heuristic_v2`; el
   servicio actual es v3. La migración no debe recalcular silenciosamente ni
   afirmar que todos los datos antiguos tienen el formato v3.
4. **Histórico vs recalculado:** el servicio actual actualiza su JSON al
   invalidar cache. El nuevo modelo propone snapshots inmutables; especificar
   cuál se presenta como actual y cómo se solicita una reevaluación.
5. **Volumen de archivos/backups:** no se conoce tamaño/retención o número
   esperado de personas; medir antes de fijar políticas e índices.
6. **Docker en Windows:** verificar resolución de `posture-ai.local` desde
   contenedor, acceso a ESP32 en la LAN, rutas montadas y compatibilidad CPU/
   librerías MediaPipe/OpenCV. Compose solo con DB es el primer paso de menor
   riesgo.
7. **Privacidad y seguridad:** autenticación, permisos, CORS/CSRF, cifrado en
   reposo, retención y política de borrado no existen todavía en la API.
   Loopback no reemplaza autenticación local.
8. **pgvector/modelos:** pin de versión de extensión e imagen; licencias,
   pesos, revisión y evaluación del modelo multilingüe; memory/CPU de la
   inferencia.
9. **Observaciones históricas:** definir si persistir snapshots de
   `PostureObservationService` (recomendado para auditar respuestas) o
   regenerarlas con versión registrada. Una versión de reglas futura puede
   cambiar el texto aunque los valores geométricos no cambien.
10. **Artefactos del dataset:** decidir si landmarks también se importan a
    JSONB, se mantienen como archivo vinculado o ambas cosas. No confundirlos
    con datos usados para recalcular una evaluación guiada.
11. **Borrado de backups:** acordar periodo y evidencia aceptable de eliminación
    antes de aceptar datos reales.

## 11. Plan de implementación por fases

1. **Decisiones/contratos:** cerrar consentimiento, pseudónimo, vistas,
   estados, retención y autenticación; fijar JSON API versionado y reglas de
   comparabilidad.
2. **Infraestructura local:** Compose con PostgreSQL+pgvector fijados,
   volumen persistente, credenciales locales y healthcheck; documentar
   inicio/parada/respaldo sin cambiar la ruta por defecto del backend.
3. **ORM/migraciones:** añadir SQLAlchemy 2, Psycopg, Alembic y extensión
   vector; crear esquema y pruebas de migración/constraints, sin modificar
   servicios de geometría/pose.
4. **Importador legado:** importar evaluaciones JSON y dataset CSV/JSON con
   IDs originales, hashes, rutas y JSON intactos; validar conteos,
   duplicados, vistas, timestamps, estados y hashes. Mantener modo lectura
   comparativo hasta reconciliar.
5. **Escritura dual controlada:** persistir nuevas operaciones en DB y archivos
   con journal/reconciliación; comparar respuestas contra contratos actuales.
   No quitar almacenamiento legado hasta probar recuperación y restauración.
6. **Historial/detalle/comparación:** añadir endpoints paginados e informes
   históricos; cobertura para estados incompletos, versiones distintas,
   nulls/unidades y permisos.
7. **Embeddings/búsqueda:** generar vectores locales, evaluar búsqueda en
   español y filtros, proteger el ámbito y validar el endpoint semántico sin
   depender del generador.
8. **RAG local:** integrar modelo generativo local opcional, citas verificables,
   límites de uso y pruebas de no acceso cruzado/no diagnóstico; mantener
   respuesta de abstención para evidencia insuficiente.
9. **Operación/retirada gradual:** probar restauración y borrado, fijar
   retención, observar fallos de migración y solo entonces declarar obsoletos
   los archivos JSON/CSV, con exportación de vuelta documentada.

## Resumen de inspección y decisiones recomendadas

Se inspeccionaron `backend/app/main.py`, `config.py`, los servicios de
evaluación geométrica, observaciones, pose y exportación/contratos del dataset;
los seis archivos de prueba bajo `backend/tests`; `requirements.txt`,
`requirements-dev.txt`, `backend/README.md`; los schemas raíz
`session.schema.json`, `landmarks.schema.json` y `manifest.schema.json`; un
`evaluation.json` de muestra; `docs/ARQUITECTURA_DEL_SISTEMA.md`,
`docs/README.md`; configuración y directorios de datos del backend.

Decisiones recomendadas: PostgreSQL/pgvector local; SQLAlchemy 2 + Psycopg y
Alembic; UUID y pseudónimos sin datos civiles; sesiones y evaluaciones
separadas; captura como intento con activo hashado; informe original íntegro
en JSONB y proyecciones métricas/observaciones normalizadas; imágenes fuera de
la base; snapshots históricos inmutables; modelo multilingüe local candidato
de 384 dimensiones; recuperación RAG con scope relacional y citas.

Incompatibilidades confirmadas durante la auditoría inicial: faltaban
scaffolding Docker/DB/ORM/migraciones;
los dos flujos actuales tienen convenciones diferentes de vista, estado,
reintentos y consentimiento; las fotos de evaluaciones ordinarias no tienen
relación con persona; las observaciones no se persisten; la revalidación
geométrica puede reemplazar el informe anterior; la API actual no autentica.
La migración debe resolverlas explícitamente, no ocultarlas mediante
normalización implícita.

## Fase 5 implementada: visor histórico de landmarks

La tabla aditiva `evaluation_pose_results` conserva los landmarks detectados
por cada evaluación versionada y fotografía: UUID de evaluación y foto,
perspectiva interactiva (`front`, `left`, `back`, `right`), versión del modelo
MediaPipe, SHA-256 de la imagen, indicador de detección y JSON de coordenadas
normalizadas `x/y`, profundidad relativa `z` y confidencias presentes. Las
filas se eliminan por cascada al borrar la evaluación o la sesión/foto. La
migración `d45c73e6a10f` depende de `c13f09a6b814` y puede revertirse sin
modificar filas de evaluaciones existentes; aplícala con `alembic upgrade head`.

Los snapshots se guardan en la misma transacción que el reporte, solo después
de una detección ya realizada para las cuatro fotos. La unicidad por
`evaluation_id`/`photo_id` hace idempotente el guardado y prohíbe reemplazar
landmarks anteriores. Cada snapshot se comprueba contra el hash del reporte y
la foto registrada. Al servir una fotografía, el backend resuelve únicamente
la ruta relativa almacenada, comprueba que permanezca dentro de
`POSTURE_AI_EVALUATIONS_DIR` y no acepta rutas del cliente. El overlay se omite
si el archivo cambió y ya no coincide con el snapshot.

Rutas añadidas:

- `GET /api/evaluations/{evaluation_id}/photos?subject_code=P-...`: devuelve
  metadatos de fotos y landmarks para el sujeto indicado. Fotografías legadas
  que no tienen snapshots responden con `landmarks_available: false`.
- `GET /api/evaluations/{evaluation_id}/photos/{view}?subject_code=P-...`:
  entrega el JPEG local si la evaluación y el sujeto coinciden y el hash de
  foto sigue siendo el de esa versión.

La interfaz existente usa SVG para dibujar las conexiones ya empleadas por
MediaPipe y los 33 puntos normalizados, permite seleccionar puntos y ver
índice, nombre, coordenadas y confidencias existentes; conserva orientación y
proporción mediante el tamaño natural de la imagen. Admite zoom y
desplazamiento sin modificar el JPEG. No recalcula pose al abrir el historial.
La ausencia de puntos, un resultado sin pose y una foto que no coincide se
informan por separado.

Los códigos pseudónimos y UUID no sustituyen autenticación: estos endpoints
aplican aislamiento lógico por sujeto, pero la aplicación sigue siendo de uso
local. Una evaluación anterior sin landmarks no recibe inferencia retroactiva
automática; solo un cálculo futuro explícito generará un snapshot para esa
versión.
