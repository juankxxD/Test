# Diseño del exportador del dataset Posture AI

**Estado:** implementación piloto disponible como API local separada del flujo legado. No está conectada a la interfaz web y no tiene autenticación; Uvicorn se inicia enlazado a `127.0.0.1`. No exponerla a otros equipos ni a Internet.  
**Objetivo:** convertir cada captura autorizada en una imagen original, resultado de pose trazable y fila de manifest; mantener juntas las cuatro vistas sin alterar el flujo actual.

## Contrato de entrada y salida

**Entrada:** bytes JPEG obtenidos mediante `CameraService`, junto con el participante, un `consent_id` emitido por el registro local de autorización, versión del protocolo, vista y confirmación de orientación por participante/operador. El backend asigna `session_id`, `capture_id` y el número de intento.

**Salida por intento:**

- JPEG original, si se recibió y la política permite conservarlo.
- Un JSON de resultado asociado a esa imagen cuando el procesamiento/registro produzca uno; un error al guardar ese JSON no debe cambiar el estado del JPEG.
- Una fila en `manifest.csv` con los datos que realmente se conocen.
- Una fila por vista faltante al cerrar una sesión incompleta, sin fabricar archivo, hash, dimensiones, hora de captura ni landmarks.
- Un resumen de sesión validado contra filas, JSON y archivos, con `capture_session_complete` y `posture_evaluation_status`.

Las clases/etiquetas posturales no son responsabilidad del exportador. Las anotaciones calificadas se guardan por separado y referencian `capture_id`/vista.

`manifest_example.csv` y `landmarks_example.json` son ejemplos sintéticos para revisar la forma del registro. Sus hashes, tamaños, coordenadas y versiones de software son marcadores de ejemplo, no mediciones ni archivos de una persona real; el SHA debe recalcularse desde los bytes reales en toda captura.

## Estados independientes y selección

- `capture_status` describe la adquisición: `captured` si se recibieron los bytes de la toma, `failed` si la adquisición no produjo una imagen y `missing` si no hubo intento.
- `storage_status` describe el JPEG: `stored`, `write_failed`, `discarded_by_policy`, `not_received` o `not_attempted`. Una escritura fallida conserva `capture_status=captured`; no se etiqueta como timeout ni como descarte por política.
- `integrity_status` describe la comprobación del archivo: `pending`, `verified`, `sha256_mismatch`, `verification_error` o `not_applicable`. Un desacuerdo de hash no cambia los estados de captura o almacenamiento.
- `landmark_status` describe procesamiento/detección: `not_run`, `pending`, `succeeded`, `no_pose` o `error`. `no_pose` significa que MediaPipe respondió correctamente, pero no detectó pose. Un fallo de procesamiento tampoco cambia los estados anteriores.
- `capture_quality_status` es una valoración técnica de la foto. No significa que su orientación esté confirmada, que se haya almacenado o que sea evaluable posturalmente.
- `image_retention_status` se conserva por compatibilidad con los datos borrador; `storage_status` es el estado autoritativo de escritura.

`selected_for_view=true` exige captura recibida, calidad técnica `usable`, orientación confirmada, JPEG almacenado y `integrity_status=verified`, con ruta y metadatos presentes. **No exige `landmark_status=succeeded` ni un `landmarks_path`**. Así se puede conservar y seleccionar una vista con `no_pose` o error de MediaPipe. Esa vista puede completar la sesión de captura, aunque la evaluación conjunta resulte no evaluable.

## Sesión de captura y evaluación conjunta

El resumen de sesión usa [session.schema.json](./session.schema.json):

- `capture_session_complete=true` solo si para el mismo participante y sesión hay exactamente una captura seleccionada por `front`, `left_profile`, `back` y `right_profile`, y cada archivo existe, es el JPEG original almacenado y su hash se ha verificado contra los bytes.
- Los reintentos, capturas no seleccionadas y fallidas pueden coexistir. No cuentan como vistas seleccionadas ni hacen incompleta una sesión que ya tiene una selección válida por orientación.
- `posture_evaluation_status` es independiente: `pending` mientras falte procesamiento/validación; `ready` si la sesión está completa y las cuatro salidas de pose se pueden analizar; `not_assessable` si la sesión está cerrada incompleta o si alguna vista completa no tiene detección/resultado utilizable o su JSON no corresponde a la imagen.
- Por tanto, una sesión puede tener `capture_session_complete=true` y `posture_evaluation_status=not_assessable`. Esto describe disponibilidad técnica, no una categoría clínica ni un diagnóstico.
- El JSON Schema valida la forma del resumen y que `ready` requiera captura completa. `backend/app/services/dataset_contract_service.py` implementa `verify_stored_image` y `validate_capture_session` para recalcular y contrastar el resumen con el manifest, los landmarks y los archivos. El exportador invoca esas funciones al cerrar y al consultar una sesión con resumen; una consulta vuelve a calcular los estados desde los archivos actuales.

## Flujo implementado

1. **Precondiciones:** `POST /api/dataset/consents` registra `participant_id`, versión del formulario y confirmación del operador de que existe autorización escrita. Devuelve un `consent_id` UUID; `POST /api/dataset/sessions` requiere ese ID, el participante correspondiente y `protocol_version`. Es una trazabilidad local de una comprobación humana, no una firma digital ni una verificación legal. No se almacenan el formulario ni identidad directa. `POST /api/dataset/sessions/{session_id}/captures/{view}` requiere calidad, confirmación de orientación y metadatos de configuración opcionales. La orientación se registra como confirmación humana; nunca se da por reconocida por el modelo.
2. **Recibir snapshot:** el endpoint solicita el snapshot a `CameraService` y registra si se recibieron bytes. Un error de cámara sin bytes crea un intento `failed`; bytes JPEG corruptos se registran como captura recibida descartada y no se confunden con timeout.
3. **Validar y guardar:** comprobar formato/decodificación y dimensiones sin modificar los bytes. Crear un journal antes de escribir en un temporal y hacer rename atómico. La ruta incluye el `capture_id` UUID, por lo que un reintento no sobrescribe la foto anterior. Registrar `storage_status=write_failed` si la escritura falla, manteniendo `capture_status=captured`. No representar ese fallo como `not_received` o `discarded_by_policy`.
4. **Calcular y verificar integridad:** una vez guardado el archivo, calcular `sha256` leyendo los bytes del JPEG original en disco. Reabrir el archivo almacenado y calcular `integrity_observed_sha256`. `verified` requiere que ambos hashes coincidan; de lo contrario registrar `sha256_mismatch` o `verification_error`. No calcular el hash solo desde el buffer de entrada y asumir que describe lo que quedó escrito.
5. **Procesar landmarks por separado:** pasar a `PoseService` los mismos bytes del JPEG almacenado, con modo `IMAGE` y una pose. Registrar `succeeded`, `no_pose` o `error` sin cambiar captura, almacenamiento o integridad. `no_pose` conserva el resultado normal de MediaPipe (`pose_detected=false`, `landmarks=[]`, `connections`, `readiness`). Un error produce un JSON de error si puede guardarse; si falla guardar el JSON, el manifest sigue registrando el error de procesamiento con `landmarks_path=null`.
6. **Separar coordenadas:** en la salida actual, cada landmark contiene exactamente `id`, `x`, `y`, `z` y `visibility`. `x/y` son coordenadas normalizadas de imagen; `z` es profundidad relativa estimada por el modelo, no distancia métrica ni coordenada de mundo. La respuesta actual de `PoseService` no incluye `presence` ni landmarks de mundo; no agregarlos como si se hubieran medido. Si una futura versión del servicio los produce, incorporarlos mediante una versión nueva del schema y conservar explícitamente la distinción entre landmarks de imagen y de mundo.
7. **Registrar manifest:** generar `capture_id` UUID único y una fila por intento. Registrar por separado captura, calidad, almacenamiento, integridad, orientación, procesamiento y los códigos de error por etapa. Los campos de procedencia distinguen valores reportados por el dispositivo, la versión runtime del backend y valores no disponibles; no se inventa una versión de firmware. Si un metadato no se midió, guardar null/no registrado; nunca rellenar con un valor de piloto como si fuera una medición.
8. **Cerrar/validar sesión:** `POST /api/dataset/sessions/{session_id}/close` comprueba conjuntamente las cuatro capturas seleccionadas e íntegras. Registra la completitud de captura independientemente de la evaluabilidad postural; un `no_pose` o error de MediaPipe no elimina ni deselecciona automáticamente la foto.
9. **Auditar referencias:** para cada landmarks JSON comparar `capture_id`, participante, sesión, vista, ruta, dimensiones y SHA con el manifest y el JPEG original. Registrar errores de referencia como no evaluabilidad, sin alterar los estados de captura/almacenamiento/integridad ya comprobados.

## Códigos de error persistidos

`manifest.schema.json` y `landmarks.schema.json` comparten el mismo catálogo de códigos. Los campos `capture_error_code`, `storage_error_code`, `integrity_error_code`, `landmark_error_code` y `session_error_code` mantienen los fallos por etapa sin que uno sobrescriba a otro. El `error_code`/`error_stage` singular se conserva solo para migrar registros borrador anteriores.

Mapeo de excepciones actuales de `PoseService`:

| Excepción de origen | Código persistido |
|---|---|
| `PoseModelUnavailableError` | `pose_model_unavailable` |
| `InvalidPoseImageError` | `invalid_pose_image` |
| `PoseServiceError` sin subtipo más específico | `pose_service_error` |
| Excepción inesperada en el adaptador | `other` |

`no_pose` no es un error: `PoseService.detect()` devuelve normalmente `pose_detected=false`, `landmarks=[]`, `connections` y `readiness`. No se debe fabricar un código de error para ese resultado.

## Invariantes de validación conjunta

Los JSON Schemas validan forma y estados de cada registro. `validate_capture_session` valida las referencias seleccionadas contra el manifest y los archivos; el exportador lo invoca al cerrar la sesión. El validador:

- Agrupar por `participant_id + session_id` y contar únicamente filas `selected_for_view=true`. Para `capture_session_complete=true` exige exactamente una por cada vista canónica; admite intentos adicionales no seleccionados y capturas fallidas.
- Verificar que cada selección tenga `capture_status=captured`, calidad `usable`, orientación confirmada, `storage_status=stored` e integridad verificada. Un fallo en procesamiento no anula ninguno de esos estados.
- Leer cada JPEG seleccionado, recalcular su SHA-256 desde los bytes del archivo, comprobar `integrity_observed_sha256`, tamaño y dimensiones decodificadas. JSON Schema solo comprueba formato de los hashes, no igualdad con bytes.
- Cuando exista un landmarks JSON, comparar `capture_id`, participante, sesión, vista, path, SHA y dimensiones con manifest y JPEG. Un JSON ausente tras error de escritura no cambia el estado de la imagen; sí impide evaluación conjunta.
- Para un resumen de sesión, validar IDs distintos y que cada referencia pertenezca a una captura seleccionada de la misma sesión/participante, con vista y hash coincidentes. JSON Schema exige vistas únicas, pero no puede cruzar referencias con el manifest; el validador realiza ese cruce. Las anotaciones `four_view` tienen schema para vistas canónicas únicas, pero su cruce con manifest debe invocarse explícitamente antes de aceptar una anotación.
- Derivar `posture_evaluation_status` separadamente. `no_pose`, error de procesamiento, landmarks incompletos/no listos o discrepancia de referencia pueden producir `not_assessable` con `capture_session_complete=true`.

## Casos de prueba de conformidad

Las pruebas de `backend/tests/test_dataset_contracts.py` ejercitan el validador y los schemas con archivos temporales. Las capturas son JPEG sintéticos; no representan una captura real de la ESP32.

| Caso | Entrada | Resultado requerido |
|---|---|---|
| Cuatro vistas canónicas | Una selección por `front`, `left_profile`, `back`, `right_profile`, hashes y pose válidos | Captura completa y evaluación `ready` |
| Vista faltante/duplicada | Menos de cuatro vistas o más de una selección de la misma vista | Incompleta o rechazada; nunca `ready` |
| IDs repetidos | `capture_id` repetido entre referencias o filas seleccionadas | Rechazar la sesión |
| Participante/sesión diferentes | Una fila o referencia no coincide con los IDs del resumen | Rechazar la sesión |
| Captura inexistente o referencia incorrecta | ID no presente en manifest, vista distinta o SHA distinto | Rechazar la sesión |
| `no_pose` o error de landmarks | Cuatro JPEG íntegros y un resultado no evaluable | Captura completa; evaluación `not_assessable` |
| JPEG íntegro | JPEG sintético válido guardado; SHA recalculado desde el archivo | Verificar hash, tamaño y dimensiones sin modificar el original |
| JPEG alterado | Bytes del JPEG guardado modificados después de registrar el hash | `sha256_mismatch` |
| Archivo ausente, ilegible o JPEG no decodificable | Lectura/resolución/decode fallido | `verification_error`, distinto de un mismatch |

`verify_stored_image` es de solo lectura y comunica el estado mediante `DatasetIntegrityError.status`. El exportador los usa al cerrar y consultar las sesiones, además de verificar la imagen tras escribirla.

## Integración con la arquitectura actual

El backend ya tiene:

- `CameraService.get_snapshot()`, que recibe y valida el JPEG.
- `PoseService.detect(image_bytes)`, que decodifica y devuelve 33 landmarks de imagen con `x`, `y`, `z` y `visibility`.
- `EvaluationService`, que genera UUID por evaluación, impone el orden legado `front`, `left`, `back`, `right`, escribe los bytes del JPEG a un `.jpg` y actualiza `evaluation.json` mediante un archivo temporal y rename.
- `verify_stored_image` y `validate_capture_session`, validadores reutilizables que `DatasetExportService` invoca al verificar capturas, cerrar sesiones y recalcular resúmenes; no están integrados con `EvaluationService`.
- Configuración de almacenamiento por `POSTURE_AI_EVALUATIONS_DIR`, con valor predeterminado `backend/data/evaluations`.

El almacenamiento legado de evaluaciones sigue separado y no se migra. El exportador usa `POSTURE_AI_DATASET_DIR`, por defecto `backend/data/posture_dataset_v1`, para guardar imágenes, JSON de landmarks, `metadata/manifest.csv`, sesiones y resúmenes. Procesa los mismos bytes JPEG que almacena; no combina la foto con una detección de otro snapshot. El vocabulario legado `left`/`right` no se convierte automáticamente a `left_profile`/`right_profile`.

### Estado y versión de los contratos

En el repositorio local, `1.0.0-draft` aparece en los cuatro schemas, los ejemplos sintéticos y las pruebas; no se encontró un consumidor del manifest/session schema en el código de producción ni registros del dataset que dependan de esa versión. No hay evidencia local de una versión publicada anterior; tampoco se puede inferir si existen consumidores externos. Por tanto, se conserva el identificador de borrador durante la revisión y se recomienda `1.0.0` como versión inicial publicada cuando se apruebe el contrato. Esta recomendación no afirma compatibilidad con datos externos no inspeccionados.

### Separación respecto de evaluaciones legadas

`EvaluationService` conserva su propio formato y directorio. El exportador usa `backend/data/posture_dataset_v1` (o `POSTURE_AI_DATASET_DIR`) y no migra evaluaciones ni fotos legadas: les faltan referencias de autorización y procedencia exigidas por el flujo nuevo. Cada sesión del dataset recibe sus propios IDs de participante, sesión y captura.

## Persistencia, recuperación y límites operativos

- Escribir imágenes y JSON a archivos temporales y renombrarlos atómicamente; actualizar manifest mediante una estrategia que evite truncarlo ante fallo. Para CSV, bloquear escrituras concurrentes o usar un único escritor.
- No guardar secretos, formularios de consentimiento ni identidad directa junto con imágenes. El registro local conserva únicamente el UUID de autorización, código pseudónimo, versión del formulario, confirmación del operador y fecha; no es una firma digital. Restringir el acceso al equipo local y definir una política manual de retención/borrado, porque el dataset aún no tiene endpoint de eliminación.
- Cada solicitud de captura crea un nuevo intento con `capture_id`; repetir una solicitud crea un intento distinto. Un journal atómico conserva la fila planificada, el SHA esperado y dimensiones. En el siguiente inicio, el servicio promueve un JPEG temporal únicamente si sus bytes, hash y dimensiones coinciden; si el archivo final ya existe, verifica los artefactos, recupera un JSON válido o repite el procesamiento y reconstruye el manifest. Si no puede recuperar la imagen, registra el intento como `write_failed`. Los archivos temporales y JPEG/JSON sin referencia se reportan en los logs y no se borran automáticamente.
- La actualización del manifest y los JSON usa temporal más rename. La persistencia se conserva en disco entre reinicios normales del proceso. Esto no equivale a una garantía transaccional ante pérdida de energía, fallo físico del disco ni ejecución concurrente de varias instancias.
- Al cerrar sesión, verificar unicidad de `attempt`, una selección final por vista, coincidencia de hashes y estados. Una vista ausente queda explícitamente `missing`.
- En el manifest, `selected_for_view=true` identifica la única toma elegida por vista; capturas repetidas quedan con `false`. Las filas `failed` conservan `attempt >= 1`; una fila `missing` de cierre usa `attempt=0` porque no hubo intento.
- Cualquier política de eliminación debe poder ubicar imágenes y derivados asociados a un participante sin exponer su identidad en el manifest.
- El bloqueo de escrituras es por instancia de servicio/proceso. Ejecutar varias instancias de backend sobre el mismo directorio de dataset no está soportado; para ese despliegue se requiere un escritor coordinado o almacenamiento transaccional.
- La API no tiene autenticación ni autorización. Mantenerla en una red local confiable; no exponerla directamente a Internet.

## Validaciones y límites pendientes

Las pruebas del exportador cubren JPEG sin modificar, hashes de bytes almacenados, errores de escritura de imagen/landmarks/manifest, recuperación de journal tras reinicio del servicio, promoción de un temporal completo, persistencia al recrear el servicio, sesiones repetidas y actualización del resumen ante alteración de imagen. También prueban que el consentimiento no puede ser una cadena arbitraria y que los metadatos ausentes no se inventan. Una verificación manual adicional inició Uvicorn, confirmó que solo escucha en `127.0.0.1`, reinició el proceso y volvió a consultar una sesión cerrada íntegra desde disco.

Antes de una recolección real quedan pendientes: probar con la ESP32-S3 y OV5640 físicas, confirmar espacio/retención y flujo de borrado manual del dataset, revisar la autorización y protocolo con la institución, validar orientación y condiciones de captura en el sitio, y probar explícitamente fallos del equipo/disco durante reinicios abruptos. La recuperación de un temporal incompleto conserva y reporta el archivo; no puede reconstruir bytes que no llegaron a escribirse completamente. El diseño no propone cambiar la configuración de cámara actual.
