# Plan para el dataset propio de Posture AI

## Propósito y límites

Crear un conjunto de datos propio que permita investigar una evaluación **orientativa y no diagnóstica** de postura de pie a partir de cuatro fotografías: frontal, perfil izquierdo, posterior y perfil derecho. El perfil sagital puede ser el primer piloto técnico, pero cada participante/sesión del conjunto objetivo debe conservar la intención de registrar las cuatro vistas.

No se fijan aquí umbrales clínicos ni se definen categorías posturales correctas/incorrectas. Esas etiquetas requieren criterios escritos, fuentes, revisión calificada y el proceso ético correspondiente. La preparación del dataset no incluye entrenamiento de modelos.

## Estructura del dataset piloto implementado

```text
posture_dataset_v1/
  metadata/
    manifest.csv
    sessions/<session_id>.json
    session_summaries/<session_id>.json
    consents/<consent_id>.json
    pending_captures/<capture_id>.json
  images/
    <participant_id>/<session_id>/<view>-<capture_id>.jpg
  landmarks/
    mediapipe_pose_landmarker/
      <participant_id>/<session_id>/<view>-<capture_id>.json
  # annotations, splits y licencias son fases futuras
```

Las raíces se configuran con `POSTURE_AI_DATASET_DIR` y, por defecto, apuntan a `backend/data/posture_dataset_v1`. Las autorizaciones locales se guardan por UUID y participante, con versión del formulario, confirmación del operador y fecha; no se guarda el formulario ni una tabla de identidades. Esta confirmación es trazabilidad operativa, no una firma digital ni una determinación legal de consentimiento. No almacenar nombres, correos, fecha de nacimiento ni otros identificadores directos en el dataset analítico.

## Imágenes y landmarks

- **Imagen:** conservar el JPEG original de cada vista, sin dibujar landmarks encima ni sustituirlo por una imagen recortada. Registrar dimensiones, hash SHA-256, fecha y versión de captura. Si se generan copias anonimizadas, recortadas o redimensionadas, guardarlas como derivados con vínculo a la imagen original y pasos reproducibles.
- **Landmarks:** un JSON por imagen, ligado al hash de la imagen, con versión de esquema/modelo, `width`, `height`, salida de MediaPipe y estado/error de detección. La respuesta actual de `PoseService` tiene `pose_detected`, 33 elementos `landmarks` con `id`, `x`, `y`, `z`, `visibility`, además de `connections` y `readiness`. `x/y` son coordenadas normalizadas de imagen; `z` es profundidad relativa estimada, no distancia métrica ni coordenada de mundo. El servicio actual no devuelve `presence` ni landmarks de mundo. No agregarlos al registro actual; si una futura versión del servicio los produce, versionar el schema y mantener separados los landmarks de imagen y los de mundo.
- **Atributos de ejecución:** nombre/versión del modelo, hash del artefacto cuando sea posible, versión de MediaPipe, modo (`IMAGE` para fotos), fecha de procesamiento y configuración relevante. No mezclar versiones de landmark sin conservar procedencia.
- El exportador piloto persiste los resultados. Al cerrar o consultar una sesión con resumen, vuelve a validar los JPEG, recalcula SHA-256 desde disco y contrasta los IDs, la vista, ruta, dimensiones y SHA de manifest y landmarks. La validez sintáctica de un JSON o de un hash no demuestra por sí sola la integridad de la relación.

## Identificadores y cuatro vistas

- Crear un identificador pseudónimo aleatorio, por ejemplo `P-<UUID>`; no derivarlo de nombre, iniciales, fecha de nacimiento o número de documento.
- Crear un `session_id` diferente para cada sesión. Si el estudio necesita vincular sesiones de una persona, el operador debe gestionar el código pseudónimo fuera del árbol del dataset, con controles y retención definidos; el exportador no almacena una tabla de identidades.
- Vistas canónicas del contrato del dataset: `front`, `left_profile`, `back`, `right_profile`. El flujo de evaluación existente conserva los identificadores legados `left` y `right`; no se convierten silenciosamente. La API local del exportador acepta solo los identificadores canónicos.
- Asociar las cuatro vistas al mismo participante y sesión. Registrar orden, repeticiones y capturas faltantes; no inferir que el modelo detectó la orientación solo por la pose.

## Metadatos de captura

Una fila por fotografía en `manifest.csv`, con al menos:

| Campo | Descripción |
|---|---|
| `participant_id`, `session_id`, `view` | Claves pseudónimas de participante/sesión y una de las cuatro vistas. |
| `capture_id`, `captured_at_utc` | Identificador único y fecha/hora de captura. |
| `image_path`, `sha256`, `width`, `height` | Ubicación relativa, integridad y dimensiones del original. |
| `camera_model`, `firmware_version`, `capture_software_version` | Procedencia del hardware/software, incluida ESP32-S3 + OV5640. |
| `camera_distance_m`, `camera_height_m`, `camera_pitch_deg`, `camera_roll_deg` | Geometría de instalación; los valores no medidos quedan vacíos. |
| `camera_model_source`, `firmware_version_source`, `capture_software_version_source`, `setup_metadata_source` | Procedencia del dato, por ejemplo, `device_status`, `backend_runtime`, `operator`, `unavailable` o `not_recorded`. |
| `lighting_note`, `background_note`, `clothing_or_occlusion_note` | Observaciones mínimas y no identificables sobre condiciones relevantes. |
| `attempt`, `capture_quality_status`, `selected_for_view` | Reintento, calidad técnica y única toma seleccionada por vista. La selección depende de captura, calidad, orientación, almacenamiento e integridad verificada; no de que MediaPipe detecte landmarks. |
| `capture_status`, `storage_status`, `integrity_status` | Estados independientes de adquisición, escritura del JPEG e integridad. Una escritura fallida o un SHA discrepante no deben cambiar retrospectivamente que la captura se recibió o que el archivo se escribió. |
| `landmark_status`, códigos de error por etapa | Resultado del procesamiento/detección separado del JPEG. `no_pose` conserva el resultado normal sin detección; errores de captura, almacenamiento, integridad y pose usan códigos específicos. |
| `consent_ref`, `protocol_version` | UUID de la autorización registrada y versión del protocolo; nunca incluir el formulario identificable en el repositorio del dataset. |

Recolectar solo variables necesarias para el objetivo; no añadir atributos sensibles por conveniencia. Definir consentimiento informado, acceso, retención, borrado y uso futuro antes de la primera captura.

El protocolo piloto y los schemas/ejemplos de revisión se describen en [PROTOCOLO_CAPTURA_POSTURA.md](./PROTOCOLO_CAPTURA_POSTURA.md) y [DISENO_EXPORTADOR_DATASET.md](./DISENO_EXPORTADOR_DATASET.md). Los schemas se mantienen en la raíz del proyecto y la API local valida su versión `1.0.0-draft`.

El resumen por sesión distingue `capture_session_complete` de `posture_evaluation_status` ([session.schema.json](./session.schema.json)). Cuatro JPEG seleccionados, almacenados e íntegros pueden completar la captura aunque `no_pose`, errores de procesamiento o referencias inconsistentes hagan que la evaluación conjunta sea `not_assessable`.

## Etiquetas y revisión

Mantener separados tres conceptos:

1. **Calidad técnica de captura:** por ejemplo, `usable`, `not_assessable` o `needs_review`, con motivo de encuadre/oclusión/detección. No es una etiqueta postural.
2. **Anotación por vista:** una fila por `participant_id`, `session_id`, `view`, `criterion_id` y revisión. Registrar `rubric_version`, código de etiqueta, identificador seudónimo del revisor, fecha, estado (`pending`, `independent_review`, `adjudication_required`, `adjudicated`) y motivo breve no identificable.
3. **Evaluación conjunta:** un registro separado que haga referencia a las cuatro vistas y a la versión de rúbrica. No derivarlo de una sola vista ni rellenar vistas ausentes con inferencias.

Antes de asignar categorías de postura, una persona calificada debe co-definir criterios observables, su respaldo bibliográfico, límites de aplicabilidad y tratamiento de desacuerdo. Obtener dos revisiones independientes para el piloto y adjudicar discrepancias. Incluir `not_assessable` y conservar las anotaciones originales. No inventar umbrales, no convertir `not_assessable` en una clase negativa y no etiquetar diagnósticos.

Mientras no exista una rúbrica aprobada, recolectar solo etiquetas administrativas y técnicas; dejar la valoración postural pendiente.

## Protocolo de recolección propuesto

1. Aprobar protocolo, consentimiento, privacidad, seguridad y uso previsto; iniciar con adultos voluntarios. Consultar revisión ética/institucional según corresponda.
2. Fijar y documentar cámara, distancia, altura, orientación, resolución y condiciones de iluminación. Hacer una prueba de calidad antes de recolectar; no cambiar la configuración de captura sin registrar la versión.
3. Explicar una posición cómoda y neutral, sin solicitar movimientos dolorosos ni exagerados. Guiar las cuatro orientaciones en orden documentado y confirmar verbalmente cada giro; no afirmar que el sistema las reconoce automáticamente.
4. Capturar una imagen por vista y sesión; permitir repetir si la calidad técnica no es suficiente, conservando el vínculo entre intentos y la razón de repetición.
5. Escribir imagen y manifest de forma íntegra, calcular hash y registrar cualquier fallo de cámara, detección u orientación. No generar etiquetas posturales automáticamente.
6. Ejecutar un piloto de proceso pequeño para comprobar que la cámara, la exportación, el ID y la integridad de las cuatro vistas funcionan. Este piloto valida el procedimiento, no la calidad clínica ni el modelo.
7. Solicitar revisión calificada de la rúbrica antes de etiquetar postura y documentar acuerdo y adjudicación.

## Separación de entrenamiento, validación y prueba

- La unidad de agrupación es el **participante**, no la imagen, vista, sesión ni frame. Todas las sesiones y las cuatro vistas de una persona deben permanecer en un único split.
- Crear el archivo `split_v*.csv` con `participant_id`, split, versión y semilla/procedimiento. Reservar la prueba final antes de ajustar criterios o hiperparámetros y no usarla para decisiones iterativas.
- Elegir proporciones solo después de conocer el número de participantes y la distribución de las etiquetas; verificar que cada split tenga cobertura suficiente. Una separación aleatoria por imagen es inválida para medir generalización a personas no vistas.
- Si el tamaño muestral lo permite, aplicar validación agrupada por participante dentro del conjunto de entrenamiento y mantener el test bloqueado. Reportar explícitamente el número de participantes por split, no solo el número de fotos.
- No combinar en una misma etiqueta muestras de Mendeley, Hugging Face o Smart AIoT: miden conceptos, sensores y poblaciones distintos. Cualquier experimento auxiliar debe permanecer separado y atribuido.

## Próximo paso técnico

El exportador local ya está implementado como API independiente y aún no está conectado al frontend. Antes de recolectar imágenes reales, validar con la ESP32-S3 y OV5640 físicas el flujo de cuatro vistas, la orientación, la persistencia tras reinicio, la política de retención/borrado y la recuperación ante interrupciones. Aprobar el protocolo, las autorizaciones y el uso institucional antes de invitar participantes. No incluye entrenamiento ni etiquetado clínico; los datos sintéticos de prueba no son muestras de personas.

## Referencias metodológicas

- [Investigación preliminar de datasets para Posture AI](./INVESTIGACION_DATASETS_POSTURA.md).
- Mendeley Data, versión 2, [DOI 10.17632/5tv354mhs3.2](https://doi.org/10.17632/5tv354mhs3.2): referencia de medidas y etiquetas sagitales, no de imágenes RGB.
- Ogbuitepu, P. O. (2026), [DOI 10.5281/zenodo.21359208](https://doi.org/10.5281/zenodo.21359208): referencia de estructura de anotación temporal y pipeline, con limitación de sujeto único.
- [MediaPipe Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker?hl=en): documentación de salidas de landmarks de imagen y de mundo.
- [Human3.6M](https://vision.imar.ro/human3.6m/description.php) y [MPI-INF-3DHP](https://vcai.mpi-inf.mpg.de/3dhp-dataset/): referencias complementarias de pose, sujetas a verificación de acceso/licencia y compatibilidad.
