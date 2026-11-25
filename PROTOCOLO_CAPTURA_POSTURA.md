# Protocolo piloto de captura de postura

**Estado:** borrador técnico para revisión; no autoriza por sí solo la recolección formal.  
**Versión:** `capture-v1-draft`  
**Uso:** fotografías técnicas para investigación orientativa, no diagnóstica.

## Alcance y compatibilidad actual

El vocabulario canónico de `view` es `front`, `left_profile`, `back` y `right_profile`. `left_profile` y `right_profile` identifican el perfil anatómico presentado a la cámara, no el lado desde la perspectiva del operador. El flujo de evaluación existente todavía usa `left` y `right`; esos valores no son alias válidos del contrato y no deben convertirse silenciosamente. La integración futura deberá emitir los identificadores canónicos explícitamente.

La arquitectura actual proporciona una base de captura, pero no es todavía un exportador de dataset:

- La ESP32-S3 + OV5640 está configurada en el firmware consultado para JPEG, VGA `640 × 480`, `jpeg_quality=12`; el endpoint de estado declara esa resolución. El backend valida JPEG y limita el snapshot a 10 MB por defecto.
- `/api/evaluations` crea una evaluación con un UUID. `POST /api/evaluations/{id}/captures/{view}` obtiene el snapshot de `/capture` y guarda los bytes recibidos en `backend/data/evaluations/<uuid>/<view>.jpg`, además de `evaluation.json`.
- El almacenamiento actual conserva hora y tamaño del archivo, pero no `participant_id`, SHA-256, metadatos de montaje ni JSON persistente de landmarks. El UUID actual puede ser base para `session_id`; **no** debe reutilizarse como ID estable de participante.
- `/api/camera/pose` detecta por separado sobre un snapshot; el `PoseService` usa `IMAGE`, una pose, y devuelve 33 landmarks con `x`, `y`, `z` y `visibility`. No guarda esos resultados ni devuelve `presence` o landmarks de mundo.
- La interfaz requiere confirmación manual tras cada giro. La señal de preparación verifica visibilidad/encuadre/estabilidad, no la orientación real ni la postura. El LED RGB es un indicador de estado, no una luz de captura.

La estructura propuesta de manifest y las rutas de imágenes/landmarks son una capa de dataset nueva; no se afirma que coincidan con el `evaluation.json` actual. No modificar firmware, backend ni UI como parte de este documento.

## Montaje inicial para el piloto

Los valores de distancia y altura siguientes son **puntos de partida para medir físicamente**, no especificaciones finales. No se verificaron en este entorno el campo de visión exacto de la lente, la distancia de la sala ni el montaje real.

| Parámetro | Punto inicial propuesto | Justificación y comprobación pendiente |
|---|---|---|
| Orientación | Cámara en paisaje, fija y centrada; sensor vertical, roll y pitch nominalmente `0°`. | El firmware actual entrega `640 × 480` (paisaje). Nivelar con nivel físico y comprobar que la imagen no tenga inclinación ni perspectiva oblicua. No girar la cámara entre vistas. |
| Distancia | Probar primero **3,0 m**, medidos desde el plano de la lente hasta la marca central de los pies. | Es solo una distancia inicial de montaje; el FOV del módulo no está verificado. Ajustarla con cinta métrica hasta mostrar cabeza y pies con margen y permitir detectar articulaciones. Anotar la distancia real de cada sesión. |
| Altura | Probar primero **1,0 m desde el suelo hasta el centro de la lente**. | Es una posición inicial próxima al centro del tronco, no un estándar biomecánico. Medir físicamente, mantenerla fija y confirmar que no corte cabeza/pies ni genere una vista demasiado picada/contrapicada. |
| Inclinación | Lente horizontal, sin inclinación deliberada; registrar pitch/roll medidos si se dispone de inclinómetro. | Evita introducir perspectiva adicional. Si el encuadre exige inclinarla, registrar el ángulo; no “corregir” el cuerpo con software durante la captura. |
| Resolución y formato | Mantener para el primer ensayo la salida actual **640 × 480 JPEG**. Guardar exactamente el JPEG recibido. | Es lo que el firmware configura hoy, sin requerir cambios. **640 × 480 debe validarse físicamente para decidir si ofrece detalle suficiente en las articulaciones relevantes**; la detección de una persona por sí sola no demuestra detalle adecuado. Verificar que cabeza, manos y pies sean visibles y que el JPEG no tenga artefactos excesivos. No cambiar firmware/resolución durante esta fase. |
| Fondo | Fondo uniforme, mate y sin personas u objetos que se confundan con el cuerpo; contraste razonable con ropa y piel. | La sala y el fondo disponibles deben probarse con las cuatro orientaciones. Registrar si hay ventanas, reflejos u oclusiones; evitar fondos que generen sombras fuertes. |
| Iluminación | Luz ambiental difusa y relativamente uniforme desde delante/laterales; evitar contraluz, sombras duras, parpadeo y reflejos directos. | No hay flash de iluminación en el sistema. El LED RGB de la placa no ilumina al participante. Verificar con imágenes reales; si hace falta una fuente externa, registrarla como parte del montaje y usarla igual en la sesión. |

El encuadre inicial debe mostrar el cuerpo completo con un margen visible sobre la cabeza y bajo los pies. Como objetivo **fotográfico de piloto**, intentar que la altura de la persona ocupe aproximadamente 70–85 % de la altura de imagen; esta banda es provisional y se deriva como margen práctico frente a los límites de encuadre actualmente codificados (55–94 %), que tampoco están validados. Si el detalle de landmarks no es suficiente a VGA, registrar el resultado y proponer un ensayo de resolución aparte para una fase futura; no modificarla aquí.

## Posición de la persona

- Usar una postura cómoda y habitual, sin pedir que “corrija” o exagere ninguna alineación. La captura no clasifica si la postura es correcta.
- Mantener los pies sobre una marca central, separados de forma cómoda y estable. Para cada vista, orientar los pies y el tronco hacia la dirección indicada sin trasladar la marca central. No imponer una separación angular exacta; documentar el criterio definitivo tras el piloto.
- Dejar los brazos relajados junto al cuerpo, con una separación natural suficiente para que no oculten completamente el contorno del tronco. Manos visibles si el encuadre lo permite; no forzar extensión ni tensión.
- Mantener cabeza y cuello en posición natural, mirada hacia un blanco visual a la altura de los ojos en la dirección hacia la que mira el cuerpo. En perfiles no girar solo la cabeza hacia la cámara.
- Mantener ropa y calzado constantes durante las cuatro fotos de una sesión y adecuados para la privacidad y seguridad. Registrar únicamente notas de oclusión relevantes; no pedir vestimenta que incomode.
- El operador puede pedir que la persona permanezca quieta durante la fotografía, pero no debe usar pose dolorosa ni sostener una posición que cause malestar. Detener la sesión si la persona lo solicita.

## Secuencia de las cuatro vistas

Cada paso se asocia a un `participant_id`, un `session_id` UUID y un `capture_id` distinto. La secuencia física es frontal, perfil izquierdo, posterior y perfil derecho; el contrato registra `front → left_profile → back → right_profile`. La interfaz actual conserva etiquetas legadas `left`/`right`, que no se convierten silenciosamente. El procedimiento de confirmación es humano, no detección automática de orientación.

1. **Front (`front`):** persona frente a la lente; cara y pecho orientados hacia la cámara. Confirmar verbalmente la orientación y capturar.
2. **Left profile (`left`):** girar sobre la marca central hasta que el lado anatómico izquierdo quede hacia la cámara. La persona mira en la dirección de su perfil, no hacia atrás a la lente.
3. **Back (`back`):** continuar el giro hasta que la espalda mire a la cámara.
4. **Right profile (`right`):** continuar el giro hasta que el lado anatómico derecho quede hacia la cámara.

Pedir un giro cómodo y continuo en una sola dirección ayuda a evitar saltos de posición, pero el operador debe identificar cada vista por el lado anatómico que efectivamente mira a la cámara. Si se duda, no inferirla por MediaPipe: confirmar con la persona, registrar `orientation_confirmed=false` si no puede verificarse y repetir o dejar la vista pendiente.

## Aceptar, repetir y cerrar una sesión

### Aceptar una foto para el piloto

Registrar como técnicamente utilizable cuando se cumplan todas estas condiciones observables:

1. El snapshot se recibió como JPEG, decodifica correctamente y sus bytes originales se pueden guardar.
2. Se ve la cabeza y el cuerpo completo hasta ambos pies; las partes relevantes no están cortadas por el borde.
3. No hay desenfoque por movimiento, exposición que oculte detalles, oclusión importante ni objetos/personas que impidan revisar el cuerpo.
4. La orientación solicitada fue confirmada por participante u operador; no basta con el nombre del archivo.
5. Se puede asociar la foto al mismo `participant_id`, `session_id`, vista y número de intento, con hora y hash calculables.

La detección de landmarks puede servir como señal técnica auxiliar. Si no detecta una pose o faltan puntos, registrar ese resultado; no inventar landmarks ni descartar silenciosamente la imagen. Las reglas actuales de visibilidad `0,6`, margen `0,03` y altura relativa `0,55–0,94` son provisionales y no constituyen una validación de calidad clínica ni sustituyen la revisión visual.

### Repetir

Solicitar una nueva toma si se corta cabeza/pies, hay movimiento, oclusión, exposición insuficiente, vista equivocada o error de cámara/archivo. Incrementar `attempt`, conservar el motivo y no sobrescribir la captura anterior. La retención del JPEG rechazado debe estar autorizada por el consentimiento y la política de datos; si se elimina, conservar solo el registro de intento permitido por esa política, sin fingir que hay un archivo.

### Verificar que las cuatro fotos pertenecen a la misma sesión

- Asignar un `participant_id` pseudónimo antes de empezar y generar un `session_id` UUID nuevo para cada sesión; no usar nombre o rasgos faciales como identificador.
- Mantener el mismo par de IDs durante toda la secuencia. Cada fotografía tiene `capture_id`, `view`, `attempt` y hora UTC propios.
- Al cierre, verificar en el manifest las cuatro vistas `front`, `left_profile`, `back`, `right_profile` para el mismo participante y sesión. Para que la captura esté completa debe haber exactamente una fila `selected_for_view=true` por vista, de calidad `usable`, almacenada e íntegra; los intentos previos permanecen identificables y no se confunden con la selección final.
- Si una vista falla o no se realiza, registrar `failed`/`missing` y la razón disponible; dejar la sesión incompleta. No duplicar una vista, reutilizar una imagen de otra sesión ni fabricar una marca de tiempo.
- `capture_session_complete` y `posture_evaluation_status` son resultados distintos. Si la captura completa cumple las condiciones anteriores pero MediaPipe devuelve `no_pose` o falla, se conserva la selección y la sesión puede estar completa; la evaluación conjunta se marca `not_assessable` en vez de reinterpretar el fallo como captura fallida.
- Para considerar la evaluación conjunta disponible, comprobar además que los cuatro resultados de landmarks corresponden a sus imágenes y que son utilizables para el análisis. Una vista duplicada, faltante o de otro participante invalida la completitud de captura.
- Comprobar que cada archivo guardado coincide con su SHA-256 recalculado y que el JSON de landmarks coincide con la fila seleccionada en `capture_id`, `participant_id`, `session_id`, vista, ruta, hash y dimensiones. El backend contiene `verify_stored_image` y `validate_capture_session` para estas comprobaciones; todavía no están conectados al flujo de captura.
- Una anotación `four_view` debe referenciar las cuatro vistas correctas, sin repetir vista ni `capture_id`, y debe enlazar a las capturas seleccionadas de la misma sesión. Las anotaciones `per_view` permanecen separadas y refieren solo a su captura seleccionada.

## Datos por definir o verificar físicamente antes de recolección formal

1. Medir FOV, distancia y altura que permiten cubrir a personas de diferentes tallas en la sala real con la resolución VGA actual.
2. Verificar orientación del sensor, distorsión, foco, exposición y estabilidad del soporte; fijar si la cámara necesita calibración geométrica.
3. Probar fondo e iluminación en el espacio definitivo, incluyendo perfiles y espalda; anotar el montaje y decidir si se requiere una fuente constante.
4. Definir qué ropa/calzado se aceptan y cuánto puede variar la posición cómoda de los pies/brazos.
5. Establecer protocolo institucional, consentimiento informado, retención, acceso restringido y proceso de retiro/borrado antes de imágenes identificables.
6. Elegir quién verifica orientación y calidad, y cómo se resuelven desacuerdos de anotación. No iniciar etiquetas posturales sin rúbrica y revisión calificada.

## Archivos de diseño relacionados

- [Diseño del exportador](./DISENO_EXPORTADOR_DATASET.md).
- [Schema del manifest](./manifest.schema.json) y [ejemplo CSV](./manifest_example.csv).
- [Schema de landmarks](./landmarks.schema.json) y [ejemplo JSON](./landmarks_example.json).
- [Schema de anotaciones](./annotations.schema.json).
- [Schema de resumen de sesión](./session.schema.json) y [ejemplo de sesión completa no evaluable](./session_example.json).
- Plan general: [PLAN_DATASET_PROPIO.md](./PLAN_DATASET_PROPIO.md).
