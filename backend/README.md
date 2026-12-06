# Backend Posture AI

Backend para consultar la ESP32, mostrar su video, solicitar capturas JPEG y
detectar landmarks corporales con MediaPipe Pose Landmarker. Las imágenes se
de vista previa y detección se procesan en memoria. Las fotos de una
evaluación se guardan localmente hasta que se elimine esa evaluación. La
evaluación geométrica es experimental, heurística y no constituye diagnóstico
médico ni recomendación clínica.

## Requisitos

- Python 3.11 o posterior.
- ESP32 encendida y accesible desde el equipo que ejecuta el backend.

## Interfaz React

La aplicación de producción se construye desde `frontend/` con
`npm ci` y `npm run build`. Cuando existe `frontend/dist`, FastAPI sirve el
cliente desde `/`; la interfaz embebida anterior permanece en `/legacy`. Si
todavía no se ha generado el build, `/` mantiene la interfaz anterior.

Para desarrollo, inicia FastAPI en `127.0.0.1:8000` y ejecuta `npm run dev`
desde `frontend/`. Vite escucha en `127.0.0.1:5173` y reenvía `/api` al backend.
Consulta [la guía del frontend](../frontend/README.md) para los comandos de
desarrollo y validación. La aplicación no tiene autenticación; debe permanecer
en loopback.

## Instalación en Windows (PowerShell)

Desde la carpeta raíz del proyecto:

```powershell
py -3 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
Copy-Item backend\.env.example backend\.env
New-Item -ItemType Directory -Force backend\models | Out-Null
Invoke-WebRequest `
  -Uri 'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task' `
  -OutFile 'backend\models\pose_landmarker_lite.task'
```

Para instalar únicamente las dependencias de ejecución, usa
`backend\requirements.txt`. `requirements-dev.txt` incluye ese archivo y añade
las herramientas de prueba.

## PostgreSQL e historial persistente

La persistencia SQL se activa al configurar las variables `POSTGRES_*` de
`backend\.env`. Copia `backend\.env.example` si todavía no tienes `.env` y
reemplaza `POSTGRES_PASSWORD` por una contraseña local segura. No la guardes en
el repositorio.

Desde la raíz del proyecto, inicia PostgreSQL 17 con la imagen oficial de
[pgvector](https://github.com/pgvector/pgvector):

```powershell
docker compose --env-file backend\.env -f backend\compose.yaml up -d
```

Aplica las migraciones y luego inicia el backend con ese mismo `.env`:

```powershell
Push-Location backend
.\.venv\Scripts\alembic.exe upgrade head
Pop-Location
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload --env-file backend\.env
```

El puerto PostgreSQL se enlaza únicamente a `127.0.0.1`; el volumen
`posture-postgres-data` conserva la base al reiniciar el contenedor. La
configuración antigua sigue funcionando sin las variables PostgreSQL; en ese
modo los endpoints conservan el almacenamiento local JSON existente. Con
PostgreSQL activo, las sesiones, fotos (rutas/hash), reportes JSONB, métricas y
observaciones quedan persistidos en SQL y los JPEG continúan en
`POSTURE_AI_EVALUATIONS_DIR`.

La migración `7a72b7c1d9e3` habilita `vector` y añade la tabla de embeddings.
Es aditiva y reversible para el esquema; al hacer downgrade conserva la
extensión instalada para no retirar una extensión que pudiera usar otro objeto
de la base. No borres el volumen al actualizar la imagen.

El historial aparece en “Evaluaciones guardadas”. La API acepta
`GET /api/evaluations?limit=20&offset=0` y
`GET /api/subjects/{subject_code}/evaluations?limit=20&offset=0`; abrir un
reporte guardado no vuelve a ejecutar MediaPipe si coinciden método,
umbrales y hashes de las fotografías.

### Visor histórico de landmarks

Al calcular una evaluación completa, el backend guarda en
`evaluation_pose_results` un snapshot inmutable de los 33 landmarks por
evaluación y fotografía, junto con la perspectiva, la versión local del
detector y el SHA-256 de la imagen. Se guardan solo coordenadas y campos de
confianza que el detector entrega; abrir una evaluación histórica nunca vuelve
a ejecutar MediaPipe. Las fotos y los landmarks se consultan mediante
`GET /api/evaluations/{evaluation_id}/photos?subject_code=P-...`; la ruta de
imagen requiere el mismo código pseudónimo. Los reportes/fotos importados de
versiones anteriores se muestran sin overlay cuando no tienen snapshots.

En el detalle de evaluación, selecciona una perspectiva para ampliar la foto,
activar el overlay SVG y seleccionar puntos. La imagen conserva su proporción;
usa rueda/controles de zoom y arrastra para desplazarte. El overlay se oculta
si el hash del archivo no corresponde a la evaluación versionada. El código
pseudónimo limita las consultas, pero no es autenticación; mantén el servicio
en loopback.

Para asociar una nueva sesión a un sujeto ya creado, selecciona su código
pseudónimo en la interfaz. La API también acepta
`POST /api/evaluations` con `{"subject_code":"P-<16 caracteres hexadecimales>"}`;
el código debe existir. Si se omite, se crea un sujeto nuevo.

La comparación usa solo versiones vigentes y acepta dos IDs de evaluación:

```text
POST /api/evaluations/compare
{"evaluation_ids":["<evaluation-uuid-1>","<evaluation-uuid-2>"]}
GET /api/subjects/{subject_code}/metrics/{metric_name}/evolution?view=front
```

Solo calcula diferencias si coinciden método, configuración, perspectiva,
unidad, umbral y landmarks. Los cambios de estado se describen como
heurísticos; los cambios numéricos no reciben una dirección clínica. El
endpoint de evolución devuelve valores ausentes y tramos no comparables para
que la interfaz no grafique series incompatibles.

## Búsqueda semántica local

El modelo fijado es `intfloat/multilingual-e5-small`, revisión
`614241f622f53c4eeff9890bdc4f31cfecc418b3` (384 dimensiones). Después de
instalar las dependencias, descarga los pesos una vez a la caché local, fuera
de OneDrive. En Windows, el valor predeterminado es
`%LOCALAPPDATA%\PostureAI\models\huggingface`; se puede cambiar con
`POSTURE_AI_EMBEDDING_MODEL_CACHE_DIR`:

```powershell
Push-Location backend
.\.venv\Scripts\python.exe -m pip install --index-url https://download.pytorch.org/whl/cpu "torch==2.15.0+cpu"
.\.venv\Scripts\python.exe -m pip install "sentence-transformers>=5.0,<6.0"
$env:POSTURE_AI_EMBEDDING_MODEL_CACHE_DIR = Join-Path $env:LOCALAPPDATA "PostureAI\models\huggingface"
.\.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download(repo_id='intfloat/multilingual-e5-small', revision='614241f622f53c4eeff9890bdc4f31cfecc418b3', cache_dir=r'$env:POSTURE_AI_EMBEDDING_MODEL_CACHE_DIR')"
Pop-Location
```

Si se configura una ruta diferente en `.env`, usa ese mismo valor para la
descarga. La descarga es explícita; al arrancar, el servicio consulta solo la
caché configurada (`local_files_only`) y no intenta descargar el modelo. La
inferencia usa CPU; no se envían observaciones, fotos ni consultas a servicios
externos. El modelo se carga una sola vez por proceso. Sin los pesos locales,
el job queda fallido con instrucciones para descargarlos y la API devuelve un
error explícito en vez de resultados vacíos.

Pulsa **Indexar observaciones pendientes** en la interfaz, o usa
`POST /api/embeddings/generate` con `{"batch_size":32}`. El job corre en un
worker de fondo y su progreso se consulta en `GET /api/embeddings/status`.
Busca con `POST /api/observations/search`, enviando un código pseudónimo y
texto; admite filtros `view`, `content_type` (`observation` o `summary`) y un
máximo de 20 resultados. Las entradas usan `query:` y los documentos usan
`passage:`, según E5. La indexación cubre todas las versiones conservadas y
busca únicamente dentro del sujeto solicitado.

Cada vector float32 ocupa 384 × 4 = 1.5 KiB sin contar texto, metadatos ni
estructura PostgreSQL; el espacio total depende de la longitud de las
observaciones y del número de versiones indexadas. Reserva aproximadamente
1 GB de RAM para inferencia CPU y mide el uso real en el equipo objetivo. No
se crea un índice HNSW/IVFFlat hasta que el volumen de datos justifique su
coste.

## Asistente RAG local

El asistente usa Ollama instalado en el mismo equipo que ejecuta FastAPI; no
se agrega un contenedor ni se descargan modelos durante el arranque. Instala
Ollama desde [ollama.com/download](https://ollama.com/download), inicia el
servicio local y descarga manualmente el modelo recomendado:

```powershell
ollama pull qwen2.5:3b
```

El modelo Qwen 2.5 de 3B cuantizado requiere aproximadamente 2 GB de
almacenamiento para sus pesos y varios GB de RAM durante la inferencia; se
recomiendan al menos 8 GB de RAM para el backend, MediaPipe y el modelo local.
La disponibilidad real depende del sistema y del nivel de cuantización
publicado por Ollama. Configura `POSTURE_AI_OLLAMA_URL`,
`POSTURE_AI_OLLAMA_MODEL` y `POSTURE_AI_OLLAMA_TIMEOUT_SECONDS` en el entorno.
La URL solo admite loopback (`localhost` o `127.0.0.1`); la aplicación no
redirige consultas a proveedores externos. La generación no bloquea el loop
asíncrono y un Ollama ausente, lento o sin el modelo se informa mediante el
estado y respuestas HTTP controladas.

La migración `c13f09a6b814` añade conversaciones, mensajes y referencias
estructuradas. Aplica la migración existente de forma aditiva, sin eliminar el
volumen:

```powershell
Push-Location backend
.\.venv\Scripts\alembic.exe upgrade head
Pop-Location
```

El asistente recupera métricas mediante SQL y observaciones mediante la búsqueda
pgvector filtrada por sujeto y evaluaciones vigentes. No envía fotos ni reportes
completos al modelo. Las conversaciones guardan preguntas, respuestas y claves
de referencia, no copias de reportes. La interfaz incluye el modelo disponible,
el sujeto/evaluación elegidos, citas y borrado de conversaciones.

Rutas: `GET /api/assistant/status`, `POST /api/assistant/chat`,
`GET /api/assistant/conversations?subject_code=P-...`,
`GET /api/assistant/conversations/{id}?subject_code=P-...` y
`DELETE /api/assistant/conversations/{id}?subject_code=P-...`.
Las conversaciones requieren un código pseudónimo y no pueden reutilizarse
desde otro código; esto es aislamiento de consultas, no autorización. El
proyecto todavía no tiene autenticación. Mantén FastAPI en `127.0.0.1` y no lo
expongas a la LAN o Internet; antes de un uso multiusuario se requiere
autenticación y autorización real por sujeto.

Edita `.env` si la ESP32 no resuelve como `posture-ai.local`. No incluyas
credenciales ni direcciones privadas en archivos versionados. El modelo se
descarga desde Google y no se incluye en el repositorio. La ruta se puede
personalizar mediante `POSTURE_AI_POSE_MODEL_PATH` en `.env`; las rutas
relativas se resuelven desde `backend`. Las fotos de evaluaciones se guardan
en `backend\data\evaluations` por defecto; cambia `POSTURE_AI_EVALUATIONS_DIR`
si necesitas otro directorio local.
El dataset piloto se guarda por separado en
`backend\data\posture_dataset_v1`; puedes cambiar la raíz mediante
`POSTURE_AI_DATASET_DIR`.

## Iniciar el backend y el monitor serial

Conecta y enciende la ESP32. Inicia los dos procesos en **dos terminales
separadas** desde la carpeta raíz del proyecto:

**Terminal 1 — backend FastAPI:**

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload --env-file backend\.env
```

El comando anterior es para PowerShell. Si usas **Git Bash**, ejecuta desde la
raíz del proyecto (usa `/`, no `\`):

```bash
source backend/.venv/Scripts/activate
python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

Si ya estás dentro de `backend`, usa en Git Bash:

```bash
source .venv/Scripts/activate
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

No agregues `--env-file` sin una ruta. Para crear la configuración local desde
la raíz del proyecto:

```bash
cp backend/.env.example backend/.env
```

Luego, desde la raíz añade `--env-file backend/.env` al comando, o desde
`backend` añade `--env-file .env`. Si no necesitas personalizar la
configuración, omite esa opción.

El comando enlaza exclusivamente `127.0.0.1`; no lo cambies a `0.0.0.0` ni
expongas esta API en una red pública. Deja esta terminal abierta. Abre
`http://127.0.0.1:8000` para la vista de cámara o
`http://127.0.0.1:8000/docs` para la documentación de la API.

**Terminal 2 — monitor serial de PlatformIO:**

```powershell
& "$env:USERPROFILE\.platformio\penv\Scripts\platformio.exe" device monitor -p COM8 -b 115200
```

`COM8` corresponde al puerto usado en esta configuración; si la placa aparece
con otro puerto, reemplázalo. El monitor serial permite ver los mensajes de
arranque y la IP asignada a la ESP32. Si el comando `pio` está disponible en
el PATH, también puedes ejecutar `pio device monitor -p COM8 -b 115200`.
Para cerrar el monitor, pulsa `Ctrl+C` en su terminal.

Si la ruta de `platformio.exe` no existe, abre el monitor desde la extensión
PlatformIO de VS Code o ajusta la ruta al ejecutable instalado en tu equipo.
No abras más de un monitor en el mismo puerto COM al mismo tiempo.

La ESP32 y el equipo que ejecuta el backend deben estar encendidos y tener
conectividad de red. El backend usa `http://posture-ai.local` por defecto;
si mDNS no funciona en tu red, actualiza `POSTURE_AI_CAMERA_URL` en
`backend\.env` con la IP que aparece en el monitor serial.

## Probar el backend

```powershell
Push-Location backend
.\.venv\Scripts\python.exe -m pytest
Pop-Location
```

## Rutas

| Método | Ruta | Propósito |
|---|---|---|
| `GET` | `/` | Vista previa del video y estado de la cámara |
| `GET` | `/api/health` | Disponibilidad del backend |
| `GET` | `/api/camera/status` | Estado informado por la ESP32 |
| `POST` | `/api/camera/state` | Cambiar estado operativo y LED RGB en la ESP32 |
| `GET` | `/api/camera/capture` | Obtener un snapshot JPEG |
| `GET` | `/api/camera/pose` | Detectar landmarks en un snapshot JPEG |
| `GET` | `/api/camera/stream` | Transmitir MJPEG; usa snapshots si otro cliente ocupa el stream de la ESP32 |
| `POST` | `/api/evaluations` | Crear una evaluación de pie |
| `GET` | `/api/evaluations` | Listar evaluaciones guardadas |
| `GET` | `/api/evaluations/{id}` | Consultar el progreso de una evaluación |
| `GET` | `/api/evaluations/{evaluation_id}/photos` | Consultar fotos históricas y snapshots de landmarks, filtrados por sujeto |
| `GET` | `/api/evaluations/{evaluation_id}/photos/{view}` | Servir una foto histórica validada por sujeto y hash |
| `GET` | `/api/subjects/{subject_code}/evaluations` | Historial paginado por código pseudónimo |
| `POST` | `/api/evaluations/compare` | Comparar dos versiones vigentes del mismo sujeto |
| `GET` | `/api/subjects/{subject_code}/metrics/{metric_name}/evolution` | Consultar la evolución paginada de una métrica y perspectiva |
| `POST` | `/api/embeddings/generate` | Indexar embeddings pendientes en segundo plano |
| `GET` | `/api/embeddings/status` | Consultar el estado de indexación |
| `POST` | `/api/observations/search` | Buscar texto similar, aislado por sujeto |
| `POST` | `/api/evaluations/{id}/captures/{view}` | Capturar y guardar la siguiente vista |
| `GET` | `/api/evaluations/{id}/captures/{view}` | Consultar una foto guardada |
| `DELETE` | `/api/evaluations/{id}` | Eliminar la evaluación y sus fotos |
| `POST` | `/api/dataset/consents` | Registrar que el operador verificó una autorización escrita |
| `POST` | `/api/dataset/sessions` | Crear una sesión usando el `consent_id` registrado |
| `GET` | `/api/dataset/sessions/{session_id}` | Consultar el estado de una sesión del dataset |
| `POST` | `/api/dataset/sessions/{session_id}/captures/{view}` | Capturar y registrar un intento para una vista canónica |
| `POST` | `/api/dataset/sessions/{session_id}/close` | Cerrar y validar las cuatro vistas y su evaluabilidad |

El encabezado `X-Video-Mode` indica si la respuesta usa OpenCV (`opencv`)
o capturas periódicas (`snapshot-fallback`).

`/api/camera/pose` devuelve landmarks normalizados, orientación estimada y
preparación del encuadre; no evalúa la postura.

Una evaluación guía las vistas en este orden: `front`, `left`, `back`,
`right`. La captura automática comprueba de forma provisional que se vean
cabeza, hombros, cadera, rodillas y tobillos, que el cuerpo quepa en el
encuadre y que se mantenga estable durante tres muestras consecutivas
(aproximadamente cuatro segundos), y que la orientación estimada corresponda
a la vista solicitada. También se ofrece captura manual.

Al consultar `GET /api/evaluations/{id}` con las cuatro fotos, el backend
calcula y persiste métricas geométricas por vista. `capture_session_complete`
indica que las cuatro fotografías están disponibles; `posture_evaluation_status`
puede ser `ready`, `needs_review` o `not_assessable`, independientemente de
esa completitud. `posture_evaluation_available` distingue un resultado ya
calculado de una sesión aún no evaluada. El resultado se invalida y recalcula
si cambia el SHA-256 de alguna foto o la configuración de umbrales. Los
umbrales son configurables y heurísticos, no clínicos.
`ready` solo significa que las métricas calculables están dentro de esos
umbrales y no equivale a una postura médicamente correcta.
La versión inicial mide inclinación de hombros y pelvis en las vistas frontal
y posterior; en la vista posterior añade diferencias bilaterales normalizadas
por la altura del torso. En perfiles selecciona el lado con landmarks más
visibles y mide desplazamientos relativos al tobillo y cambios angulares entre
segmentos. Los valores iniciales son visibilidad mínima `0.6`, inclinación
máxima `5°`, asimetría posterior `0.1` de la altura del torso, alineación de
perfil `0.12` de la altura visible y cambio angular entre segmentos `15°`.
Se configuran en `GeometricEvaluationThresholds`; son heurísticos iniciales,
no umbrales clínicos validados.
Las fotos de evaluaciones legadas se conservan localmente incluso al reiniciar
el backend y se eliminan con `DELETE` o desde la interfaz. El dataset piloto
persiste en su directorio local y aún no ofrece una ruta de borrado; gestiona
su retención fuera de la API. La aplicación no tiene autenticación; el comando
documentado limita el backend a loopback y no debe exponerse a otros equipos.

La API del dataset usa los identificadores `front`, `left_profile`, `back` y
`right_profile`, independientes de las vistas legadas `left` y `right`. Para
registrar la autorización, envía `participant_id`, `consent_form_version` y
`written_authorization_confirmed=true` a `/api/dataset/consents`. El backend
genera un `consent_id` aleatorio; luego crea la sesión con `participant_id`,
ese `consent_id` y `protocol_version`. La confirmación es un registro local de
la verificación del operador, no una firma digital ni una prueba legal del
consentimiento. Las fotografías de personas reales requieren autorización
previa para el uso previsto. No envíes nombres, correos ni otra información
personal innecesaria.
Cada intento requiere `capture_quality_status`,
`orientation_confirmation_source` y `select_for_view`; el contrato permite
registrar metadatos de configuración adicionales. El backend guarda los datos
del dataset en `POSTURE_AI_DATASET_DIR` (por defecto
`backend\data\posture_dataset_v1`), separados de las evaluaciones legadas. Cada
intento recibe un UUID y las imágenes se guardan bajo nombres que no se
sobrescriben al reintentar. Una transacción pendiente se reconcilia al iniciar
el backend; archivos temporales u huérfanos se detectan y registran en el log.
La fotografía original no se recomprime ni se reemplaza automáticamente.

El estado y resumen de sesión se vuelven a validar al consultarlos o cerrarlos.
`capture_session_complete` y `posture_evaluation_status` son distintos: cuatro
fotografías íntegras pueden completar la sesión aunque haya una vista `no_pose`
o un error de landmarks, lo que deja la evaluación como
`not_assessable`. El cierre repetido es seguro. Las versiones de cámara y
firmware solo se registran si el dispositivo las informa; el firmware actual
no expone su versión. La versión de software corresponde al backend.

Durante una evaluación, el LED RGB indica preparación (cian), captura (cian),
finalización (verde) y error (rojo). La falta de persona mantiene el LED
apagado y una detección demasiado pequeña lo pone azul. El control remoto
usa `POST /posture` y requiere un firmware que tenga habilitada la simulación
de estados; el firmware conectado actualmente reporta esa función activa.

El stream de la ESP32 usa el puerto 81. La cámara debe estar en una red
de confianza; el firmware todavía no implementa autenticación.
