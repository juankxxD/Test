# Guía para sustentación de Posture AI

Esta guía se basa en el firmware y backend del repositorio. Describe un
prototipo académico local de captura de cuatro perspectivas, detección de pose
y evaluación geométrica experimental. No es un sistema médico.

## Explicación breve del proyecto

Posture AI combina un ESP32-S3 con cámara OV5640 y un backend Python. La
persona se coloca frente a la cámara y el navegador guía una secuencia
`front`, `left`, `back`, `right`. El backend pide imágenes al ESP32 por HTTP,
usa un modelo preentrenado de MediaPipe para detectar landmarks y aplica
fórmulas geométricas propias para producir métricas y observaciones
orientativas. Las fotos y los informes de las evaluaciones se guardan en
almacenamiento local.

El problema técnico que aborda es integrar captura guiada, visión por
computador y presentación comprensible de mediciones 2D. El código no define
ni valida un problema clínico, no determina una enfermedad y no demuestra
mejoras de salud.

## Arquitectura y flujo

1. El firmware inicializa la OV5640, Wi-Fi, los servidores HTTP y el LED RGB.
2. FastAPI y el navegador consultan periódicamente snapshots de la cámara.
3. `PoseService` utiliza OpenCV para decodificar el JPEG y MediaPipe Pose
   Landmarker para producir hasta 33 puntos corporales.
4. El navegador comprueba orientación, readiness y estabilidad antes de
   solicitar una captura automática. El operador también dispone de captura
   manual, que comprueba la orientación actual.
5. Cada captura de evaluación es un nuevo snapshot que FastAPI guarda junto a
   metadata en `EvaluationService`.
6. Cuando están guardadas las cuatro fotos, `GET /api/evaluations/{id}`
   procesa las imágenes guardadas si no hay un resultado válido en caché.
7. `GeometricPostureEvaluationService` calcula métricas por perspectiva;
   `PostureObservationService` explica esos resultados sin cambiar sus
   cálculos.
8. La interfaz muestra fotos, estado de captura, estado de evaluación,
   observaciones y métricas técnicas.

Los detalles de secuencia, endpoints y persistencia están en
[`ARQUITECTURA_DEL_SISTEMA.md`](./ARQUITECTURA_DEL_SISTEMA.md) y
[`COMPONENTES_Y_RESPONSABILIDADES.md`](./COMPONENTES_Y_RESPONSABILIDADES.md).

## Hardware, captura y comunicación

La configuración PlatformIO declara una placa `esp32-s3-devkitm-1`,
framework Arduino y sensor OV5640. El firmware configura la cámara en JPEG
VGA (640×480), inicia Wi-Fi como estación y anuncia el host mDNS
`posture-ai.local`. El servidor principal usa HTTP puerto 80; el stream de
cámara usa el puerto 81.

La interfaz de evaluación está dentro del backend (`INDEX_HTML` en
`backend/app/main.py`), no en el firmware. El backend usa `/status`, `/capture`
y `/stream` del dispositivo. El navegador pide `/api/camera/pose` durante la
preparación; el backend toma un snapshot, ejecuta MediaPipe y devuelve
landmarks, orientación y readiness. El navegador requiere tres muestras
estables, con sondeo cada aproximadamente dos segundos, antes de la captura
automática. La foto que se guarda se obtiene mediante otra solicitud `/capture`.

El ESP32 es el nodo físico de adquisición y publicación de cámara/estado. No
ejecuta MediaPipe, no almacena la sesión completa del backend y no calcula las
métricas geométricas. No hay un canal HTTP autenticado ni un servicio público:
el README del backend propone ejecución local en loopback.

### Cómo se estima la orientación y se habilita la captura

`PoseService.classify_orientation` parte de los landmarks 0 (cara), 11/12
(hombros) y 23/24 (caderas). Si falta alguno o la separación vertical entre
los puntos medios de hombros y caderas es cero, devuelve `unknown`. Calcula
el ancho de hombros y de caderas, cada uno dividido por esa altura del torso.
Si ambos cocientes son menores que `0.35`, trata la vista como perfil: requiere
visibilidad de la cara de al menos `0.6` y usa el desplazamiento horizontal
normalizado de la cara respecto al centro del torso. Si el valor absoluto de
ese desplazamiento es menor que `0.08`, la orientación queda `unknown`; si no,
su signo selecciona `left` o `right`.

Si no se cumple la condición de perfil, compara la profundidad `z` de la cara
con el promedio de `z` de los hombros. Con la convención de MediaPipe usada por
el código, una cara suficientemente más cercana (`z` menor por más de `0.08`)
se clasifica como `front`; una suficientemente más alejada (`z` mayor por más
de `0.08`), como `back`; en la zona intermedia devuelve `unknown`. Son reglas
de orientación para guiar la captura, no una evaluación de postura. La
clasificación también depende de la estimación del modelo y no corrige
explícitamente reflejos de cámara.

`PoseService.evaluate_readiness` es una comprobación distinta de la evaluación
geométrica: exige visibilidad de `0.6` para los landmarks corporales elegidos
y al menos uno de cara/orejas, que los puntos queden a más del 3% de cada borde
y una altura visible normalizada entre `0.55` y `0.94`. En perfiles escoge
para esta comprobación el grupo izquierdo o derecho con mayor suma de
visibilidades entre hombro, cadera, rodilla y tobillo; después valida sus
puntos. No es la misma selección que usa la evaluación geométrica, que exige
una cadena válida de cinco puntos e incluye oreja.

La interfaz consulta pose aproximadamente cada dos segundos. Para captura
automática acumula tres muestras consecutivas con readiness y orientación
esperada; entre muestras compara `x` e `y` de los ocho landmarks 11, 12 y
23–28, y considera estable cada punto si sus cambios no superan `0.03`. La
captura manual comprueba la orientación actual, pero no espera readiness ni
la secuencia de estabilidad.

## ¿Dónde está la inteligencia artificial?

La IA está en `PoseService`: llama a MediaPipe Tasks
`PoseLandmarker` en modo `IMAGE`, con el asset local
`pose_landmarker_lite.task` y `num_poses=1`. El modelo ya está preentrenado.
El proyecto no incluye código para entrenar o ajustar ese modelo.

La salida contiene índices `0..32`, coordenadas de imagen `x`/`y`, profundidad
relativa `z` y `visibility`. La evaluación usa algunos índices concretos:
11/12 para hombros, 23/24 para caderas, 25/26 para rodillas, 27/28 para
tobillos y 7/8 para orejas en perfiles. El servicio también devuelve
conexiones para visualizar el esqueleto.

La salida del modelo no dice si una persona tiene una postura correcta:
identifica coordenadas estimadas. El código entonces aplica dos capas no
aprendidas:

- **Geometría:** fórmulas del proyecto para ángulos, diferencias
  normalizadas y estados frente a umbrales.
- **Interpretación:** reglas deterministas que convierten métricas/estados en
  observaciones de lenguaje natural.

Usar MediaPipe permite aprovechar un detector preentrenado de landmarks sin
recolectar y anotar un dataset propio para entrenar un detector. Esto no
garantiza precisión en todas las condiciones ni valida la evaluación
postural.

## Heurísticas y lectura de resultados

Las inclinaciones de hombros y pelvis usan los pares `(11,12)` y `(23,24)`,
normalizan el ángulo respecto a la horizontal y comparan su valor absoluto con
`5°`. Los perfiles seleccionan una cadena válida de oreja-hombro-cadera-
rodilla-tobillo y comparan alineaciones normalizadas con `0.12`. La vista
posterior compara longitudes 2D bilaterales normalizadas por altura del torso
con umbral `0.1`. Los cambios angulares entre segmentos consecutivos tienen
umbral `15°`; los ángulos individuales de los segmentos son informativos y no
tienen umbral. La visibilidad mínima usada por la evaluación geométrica es
`0.6`; la corrección horizontal usa `4/3`.

Los valores son defaults de código en `GeometricEvaluationThresholds`, no
resultados de un estudio de validación descrito en el repositorio. La
comparación es estricta (`>`): la igualdad con el límite no lo supera.
Consulte
[`HEURISTICAS_Y_EVALUACION_POSTURAL.md`](./HEURISTICAS_Y_EVALUACION_POSTURAL.md)
para fórmulas, índices, signos, condiciones de visibilidad y reglas de estado.

Un signo positivo/negativo expresa dirección en la imagen. Por ejemplo, para
la inclinación, `+7°` señala que el lado derecho de la imagen queda más bajo
según la convención del servicio; `-7°`, que queda más bajo el izquierdo.
Ambos superan el límite absoluto de `5°`. `+2°` y `-2°` quedan dentro. Eso no
establece izquierda o derecha anatómica.

`ready` solo indica que las métricas requeridas y calculables no superan sus
umbrales heurísticos. `needs_review` señala una métrica que supera el límite o
una comprobación incompleta. `not_assessable` indica falta de captura o datos
geométricos requeridos. Cuatro fotos completas y un informe no evaluable son
posibles: `capture_session_complete` y `posture_evaluation_status` son campos
distintos.

## Qué desarrolló el proyecto y qué no

En el repositorio están implementados el firmware de cámara/estado, los
endpoints de captura, el coordinador FastAPI, la previsualización, la
orquestación de cuatro fotos, persistencia local, validación de sesiones, las
fórmulas geométricas versionadas y las reglas de observación. También existe
un flujo de dataset separado con registro de autorización declarada,
metadatos, imágenes y JSON de landmarks.

El detector de pose es MediaPipe preentrenado. No se encontró un entrenador de
modelo propio, una API de IA externa ni validación clínica de los umbrales.
Las categorías de LED `acceptable`, `mild_deviation` y `marked_deviation`
pertenecen al estado de simulación del firmware y no son resultados
calculados por el evaluador geométrico.

## Limitaciones metodológicas y técnicas

- Los cálculos de postura usan coordenadas 2D de imagen; no son una
  reconstrucción anatómica 3D ni una medición en unidades reales.
- Los resultados dependen de visibilidad, encuadre, iluminación, oclusiones,
  cámara y perspectiva.
- Los umbrales son heurísticos configurados en código; el repositorio no
  aporta evidencia de que sean clínicos ni universalmente válidos.
- Una diferencia posterior se convierte a magnitud absoluta y no señala qué
  lado es mayor.
- El signo de inclinación/alineación describe la imagen y no determina de
  forma fiable el lado anatómico.
- `ready` no descarta condiciones médicas; `needs_review` no diagnostica una
  condición.
- La API no tiene autenticación. Fotos y metadata quedan en directorios
  locales; la sesión del dataset no tiene endpoint de borrado en la API
  actual.

## Mejoras futuras posibles (no implementadas)

1. Validar umbrales con un protocolo previamente definido, referencias
   independientes y análisis de concordancia; no ajustar límites por una sola
   fotografía.
2. Medir sensibilidad a cámara, distancia, perspectiva, iluminación y ropa,
   documentando tasas de no evaluabilidad.
3. Estudiar calibración física o estimación 3D si se requiere interpretación
   espacial más robusta.
4. Añadir controles de acceso, protección de red y política explícita de
   retención antes de cualquier despliegue más amplio.
5. Diseñar y validar una rúbrica de anotación humana; los schemas de
   anotaciones existentes no equivalen a un flujo de revisión implementado.

Estas son propuestas; no describen capacidades actuales.

## Preguntas que podrían hacer los docentes

### ¿Dónde está exactamente la inteligencia artificial?

En `PoseService.detect`, que ejecuta MediaPipe Pose Landmarker sobre una
imagen. El evaluador geométrico y el generador de observaciones son código
determinista del proyecto, no modelos de IA adicionales.

### ¿Por qué utilizar MediaPipe en lugar de entrenar un modelo propio?

El proyecto obtiene un detector preentrenado de 33 landmarks sin crear
primero un conjunto etiquetado suficiente para entrenar uno. La elección
reduce alcance de entrenamiento, pero no evita validar el modelo en las
condiciones reales del prototipo.

### ¿Qué son los 33 landmarks?

Son puntos indexados que el modelo estima en el cuerpo y cara, con
coordenadas y visibilidad. El código del proyecto utiliza, entre otros, 11/12
(hombros), 23/24 (caderas), 25/26 (rodillas), 27/28 (tobillos) y 7/8 (orejas
en perfil). No todos los puntos contribuyen a cada métrica.

### ¿Cómo se determina si una captura es válida?

`PoseService.evaluate_readiness` exige persona y landmarks requeridos con
visibilidad mínima `0.6`, cabeza visible, puntos dentro de un margen de 3% de
los bordes y altura del cuerpo en el rango normalizado `0.55`–`0.94`. También
se comprueba la orientación. En captura automática, la interfaz verifica tres
muestras estables: los ocho puntos 11, 12, 23–28 no deben moverse más de `0.03`
en `x` o `y` entre muestras consecutivas. La captura manual exige que la
orientación coincida, pero no espera los tres samples.

### ¿Qué diferencia hay entre detectar una pose y evaluar una postura?

Detectar una pose devuelve posiciones estimadas. Evaluar la postura, en este
prototipo, significa calcular relaciones geométricas entre algunos de esos
puntos y compararlas con thresholds heurísticos. La segunda operación no está
contenida en el modelo MediaPipe.

### ¿Qué son las heurísticas?

Son reglas geométricas explícitas con límites fijos: por ejemplo, comparar el
valor absoluto de la inclinación con `5°` o la diferencia de dos segmentos
con `15°`. No se aprenden de los datos durante la ejecución.

### ¿De dónde salen los umbrales?

El código declara los defaults `5°`, `0.1`, `0.12` y `15°` en
`GeometricEvaluationThresholds`; `0.6` es la visibilidad mínima y `4/3` el
aspect ratio. El repositorio no aporta validación clínica, una fuente
normativa o un estudio de cohortes que justifique esos números. Deben
presentarse como experimentales.

### ¿Por qué una inclinación negativa no significa que el cuerpo se incline hacia la izquierda anatómica?

El signo sale de coordenadas de imagen con origen arriba a la izquierda; el
servicio describe qué lado de la imagen queda más bajo. Reflejo de cámara,
orientación de la persona y la vista cambian la correspondencia con los lados
anatómicos.

### ¿Cómo se determina que una perspectiva requiere revisión?

Una vista puede quedar `needs_review` si alguna métrica calculable supera el
umbral o una comprobación métrica queda no evaluable sin volver la vista
obligatoriamente `not_assessable`. La evaluación global es `not_assessable`
si falta completar la captura o si alguna vista es `not_assessable`; si no,
es `needs_review` cuando alguna vista lo requiere; en otro caso es `ready`.

### ¿Qué sucede cuando no se pueden detectar suficientes landmarks?

La métrica guarda `value: null`, estado `not_assessable` y observación
explicativa. No se inventa un cero. El estado de la vista/global depende de
si esos puntos eran requeridos para la métrica o la cadena completa.

### ¿Por qué el sistema no emite diagnósticos médicos?

Utiliza puntos estimados en 2D y thresholds heurísticos sin validación clínica
demostrada en el repositorio. No identifica causas ni aplica un protocolo
diagnóstico. Sus textos son observaciones geométricas orientativas.

### ¿Qué aporta el ESP32 frente a una cámara conectada únicamente al computador?

Integra la cámara OV5640 y conectividad Wi-Fi en un nodo embebido que publica
snapshots y stream por HTTP. La inferencia sigue ejecutándose en el backend,
no en el ESP32.

### ¿Por qué se considera una solución IoT?

Combina un dispositivo físico con sensor, microcontrolador, firmware,
conectividad de red y un servicio que procesa y presenta sus datos. En este
proyecto la integración es local; no requiere que el procesamiento ocurra en
la nube.

### ¿Cómo se comunican el dispositivo y el backend?

Por HTTP local. `CameraService` consulta estado y JPEG; lee MJPEG del puerto
81 o crea un fallback con snapshots. El backend puede enviar un estado
operativo por `POST /posture` si el firmware se compiló con simulación.

### ¿Qué información se almacena?

Las evaluaciones ordinarias guardan cuatro JPEG y `evaluation.json` con
metadata, estado y el informe geométrico persistido cuando se calcula. El
dataset piloto mantiene un manifest CSV, consentimientos/sesiones/resúmenes
JSON, imágenes y JSON de landmarks. Los datos se guardan localmente y la API
actual no proporciona borrado de sesiones de dataset.
