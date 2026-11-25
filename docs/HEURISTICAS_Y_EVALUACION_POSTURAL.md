# Heurísticas y evaluación postural

Este documento describe los cálculos que implementa actualmente
[`GeometricPostureEvaluationService`](../backend/app/services/geometric_posture_evaluation_service.py),
versión `geometric_heuristic_v3`. Las mediciones son geométricas y orientativas;
los umbrales son valores heurísticos iniciales, no valores clínicos validados.

## Convenciones y configuración

`PoseService` entrega para cada landmark un identificador `id`, coordenadas
normalizadas `x`, `y`, una estimación relativa de profundidad `z` y una
puntuación `visibility`. La evaluación geométrica utiliza `x`, `y` y
`visibility`; no utiliza `z` ni landmarks mundiales.

En las coordenadas de imagen, `x` aumenta hacia la derecha y `y` hacia abajo.
Las coordenadas se normalizan respecto al ancho y alto de la imagen, por lo que
la escala horizontal y la vertical no son iguales si la imagen no es cuadrada.
El servicio aplica el factor fijo
`A = image_aspect_ratio = 4/3` a los desplazamientos horizontales o verticales
según la fórmula. No realiza una calibración física de cámara ni mide
distancias anatómicas en unidades reales.

| Configuración | Valor predeterminado | Uso |
|---|---:|---|
| `image_aspect_ratio` | `4/3` | Corrección geométrica para coordenadas de imagen |
| `minimum_visibility` | `0.6` | Visibilidad mínima aceptada por landmark |
| `maximum_tilt_degrees` | `5°` | Umbral absoluto de inclinación frontal/posterior |
| `maximum_back_asymmetry_ratio` | `0.1` | Umbral de diferencia posterior normalizada |
| `maximum_profile_alignment_ratio` | `0.12` | Umbral de alineación en perfil |
| `maximum_profile_segment_deviation_degrees` | `15°` | Umbral de cambio entre segmentos consecutivos |

Estos valores son los defaults de `GeometricEvaluationThresholds`. En la
instancia de la aplicación se usan esos defaults; no se leen de variables de
entorno ni se justifican en el código mediante una validación clínica o un
estudio poblacional. La comparación con un umbral es estricta: un valor
exactamente igual al umbral permanece `within_threshold`; solo lo supera si la
condición con `>` es verdadera.

Una métrica se serializa con `name`, `label`, `value`, `unit`, `threshold`,
`status`, `landmark_ids` y `observation`. Los valores angulares se redondean a
dos decimales y los valores cuya unidad contiene `ratio` a cuatro decimales.
Los cálculos y comparaciones se realizan antes de ese redondeo.

## Inclinación de hombros y pelvis

Se calculan en las vistas `front` y `back`:

| Nombre técnico | Nombre comprensible | Landmarks MediaPipe |
|---|---|---|
| `shoulder_tilt` | Inclinación de hombros | 11 y 12 |
| `pelvis_tilt` | Inclinación de pelvis | 23 y 24 |

Para hombros, el punto izquierdo del par es el landmark 11 y el derecho el 12.
Para pelvis, se emplean 23 y 24 respectivamente. Para cada par, sean
`(x_L, y_L)` y `(x_R, y_R)` sus coordenadas:

$$
\Delta x = x_R - x_L,\qquad
\Delta y = y_R - y_L
$$

El ángulo sin normalizar y el valor finalmente evaluado son:

$$
\theta_{\mathrm{raw}} =
\operatorname{deg}\left(
\operatorname{atan2}\left(\frac{\Delta y}{A},\Delta x\right)
\right),
\qquad
\theta = (\theta_{\mathrm{raw}} + 90)\bmod 180 - 90
$$

`atan2` conserva el cuadrante de la línea. La segunda operación lleva la
orientación de la línea al intervalo `[-90°, 90°)`: una línea horizontal
representa `0°` aunque el ángulo sin normalizar esté próximo a `0°` o a
`180°`. El factor `A` corrige la relación entre las coordenadas normalizadas
horizontal y vertical.

El estado es `exceeds_threshold` si `abs(θ) > 5°`; en caso contrario es
`within_threshold`. Si alguno de los dos landmarks no existe, tiene
`visibility < 0.6`, o sus coordenadas no son números finitos, el valor es
`null` y el estado `not_assessable`. También es no evaluable si los dos puntos
coinciden (longitud del vector `<= 1e-9`).

### Signo y ejemplos

El servicio interpreta el signo en el **sistema de la imagen**: para el
resultado angular que calcula, un valor positivo describe que el lado derecho
de la imagen queda más bajo; un valor negativo, que queda más bajo el lado
izquierdo de la imagen. No es una afirmación de dirección anatómica. La cámara
puede reflejar o invertir la representación, y los landmarks son estimaciones
del modelo.

| Resultado | Lectura del servicio | Estado |
|---:|---|---|
| `+7°` | El lado derecho de la imagen queda más bajo | `exceeds_threshold` |
| `-7°` | El lado izquierdo de la imagen queda más bajo | `exceeds_threshold` |
| `+2°` | El lado derecho de la imagen queda más bajo | `within_threshold` |
| `-2°` | El lado izquierdo de la imagen queda más bajo | `within_threshold` |

Un signo negativo, por sí solo, no significa que la inclinación anatómica sea
hacia la izquierda. La interpretación segura que ofrece el código es la
dirección en la imagen. Estas mediciones no determinan la causa ni un problema
clínico.

## Alineaciones en perfiles

Se calculan en `left` y `right` para oreja, hombro, cadera y rodilla respecto al
tobillo:

| Nombre técnico | Landmark del punto | Landmark del tobillo |
|---|---:|---:|
| `profile_ear_alignment` | 7 (lado izquierdo) o 8 (lado derecho) | 27 o 28 |
| `profile_shoulder_alignment` | 11 o 12 | 27 o 28 |
| `profile_hip_alignment` | 23 o 24 | 27 o 28 |
| `profile_knee_alignment` | 25 o 26 | 27 o 28 |

El servicio selecciona una cadena lateral completa con cinco puntos:
oreja, hombro, cadera, rodilla y tobillo. Sea `a` el índice del punto que se
compara, `t` el índice del tobillo y `e` la oreja seleccionada. La altura
visible usada para normalizar es:

$$
H_{\mathrm{visible}} = |y_t-y_e|
$$

Para cada punto comparado se calcula:

$$
r_a = \frac{(x_a-x_t)A}{H_{\mathrm{visible}}}
$$

La unidad informada es `body_height_ratio`; no es una longitud física. Se
considera `exceeds_threshold` si `abs(r_a) > 0.12`, y `within_threshold` en
caso contrario. Un `r_a` positivo indica que el punto está desplazado hacia la
derecha de la imagen respecto al tobillo; uno negativo, hacia la izquierda.
Esta dirección es la de la imagen, no la dirección anatómica.

La métrica no determina que una parte del cuerpo esté “adelantada” o
“retrasada”: la proyección 2D y la orientación de la cámara no bastan para esa
conclusión. No se calcula si la cadena no es válida, el intervalo vertical
oreja-tobillo es `<= 1e-9`, falta un punto o no cumple la visibilidad mínima.

### Selección de la cadena lateral

| Cadena | Índices en orden oreja, hombro, cadera, rodilla, tobillo |
|---|---|
| `left` | `(7, 11, 23, 25, 27)` |
| `right` | `(8, 12, 24, 26, 28)` |

Una cadena solo es válida si los cinco landmarks existen, sus coordenadas `x`
y `y` son finitas y cada visibilidad es al menos `0.6`. Si solo una cadena es
válida se usa esa; si ambas lo son se usa la que tenga la suma de visibilidades
más alta. En empate se conserva `left`, que aparece primero en el orden de
evaluación. Si ninguna es válida, las cuatro alineaciones son
`not_assessable` y el perfil no calcula ángulos de segmentos. El lado usado se
devuelve como `selected_body_side`.

La selección anterior es la de **evaluación geométrica**. La comprobación de
encuadre de `PoseService.evaluate_readiness` tiene una validación separada para
perfiles y selecciona su lado de captura usando cuatro landmarks (hombro,
cadera, rodilla y tobillo); no debe confundirse con la cadena de cinco puntos
usada en estas métricas.

## Ángulos individuales de segmentos en perfil

Los cuatro segmentos se forman consecutivamente en la cadena seleccionada:

| Nombre técnico | Etiqueta emitida | Extremos |
|---|---|---|
| `profile_ear_to_shoulder_angle` | Inclinación oreja a hombro | Oreja → hombro |
| `profile_shoulder_to_hip_angle` | Inclinación hombro a cadera | Hombro → cadera |
| `profile_hip_to_knee_angle` | Inclinación cadera a rodilla | Cadera → rodilla |
| `profile_knee_to_ankle_angle` | Inclinación rodilla a tobillo | Rodilla → tobillo |

Para cada par consecutivo, `u` es el punto superior y `l` el inferior en ese
orden. El ángulo respecto a la vertical de la imagen se calcula así:

$$
\alpha = \operatorname{deg}\left(
\operatorname{atan2}\left(A(x_l-x_u), y_l-y_u\right)
\right)
$$

Su unidad es `degrees_from_vertical`. El signo conserva la orientación
horizontal del vector en la imagen (componente hacia la derecha o izquierda
respecto al sentido vertical definido por los puntos). El resultado tiene
estado `measured`: **no se compara con un umbral** y no significa que la
medición esté “dentro” o “fuera” de uno. Se usa como dato informativo y como
entrada para las comparaciones de segmentos siguientes.

Si la cadena seleccionada es válida pero los dos puntos de un segmento
coinciden (distancia `<= 1e-9`), ese ángulo individual es `not_assessable` y
las comparaciones que dependan de él tampoco se calculan.

## Cambios angulares entre segmentos consecutivos

| Nombre técnico | Comparación |
|---|---|
| `profile_segment_deviation_1` | Oreja-hombro / hombro-cadera |
| `profile_segment_deviation_2` | Hombro-cadera / cadera-rodilla |
| `profile_segment_deviation_3` | Cadera-rodilla / rodilla-tobillo |

Si `α` y `β` son los ángulos individuales de los dos segmentos, se calcula la
diferencia circular mínima:

$$
\delta = \left|(\alpha-\beta+180)\bmod 360 - 180\right|
$$

Así se comparan orientaciones angulares teniendo en cuenta el ciclo de `360°`;
la diferencia final es una magnitud no negativa. `δ` es una **diferencia entre
dos ángulos**, no el ángulo de un segmento. Se expresa en grados y supera el
umbral solo si `δ > 15°`.

Ejemplos: si los segmentos miden `10°` y `22°`, `δ = 12°` y queda dentro del
umbral. Si miden `10°` y `28°`, `δ = 18°` y lo supera. Los casos que atraviesan
el límite angular también usan la diferencia circular mínima; por ejemplo,
`179°` y `-179°` difieren `2°`, no `358°`. Como se usa valor absoluto, la
diferencia no indica cuál segmento está orientado a la derecha o a la
izquierda.

## Diferencias bilaterales en vista posterior

Se calculan en `back` para tres pares de longitudes 2D:

| Nombre técnico | Lado izquierdo | Lado derecho |
|---|---|---|
| `shoulder_to_hip_asymmetry` | 11 → 23 | 12 → 24 |
| `hip_to_knee_asymmetry` | 23 → 25 | 24 → 26 |
| `knee_to_ankle_asymmetry` | 25 → 27 | 26 → 28 |

Para dos landmarks `p` y `q`, el código mide:

$$
L(p,q)=\sqrt{(A(x_q-x_p))^2+(y_q-y_p)^2}
$$

La escala es la separación vertical entre el punto medio de hombros y el punto
medio de caderas:

$$
S=\left|\frac{y_{23}+y_{24}}{2}
-\frac{y_{11}+y_{12}}{2}\right|
$$

Para cada pareja izquierda/derecha:

$$
D=\frac{|L_{\mathrm{izq}}-L_{\mathrm{der}}|}{S}
$$

La unidad es `torso_height_ratio`; el límite es `0.1`, y se supera si
`D > 0.1`. El valor es siempre no negativo porque la diferencia se toma en
valor absoluto. Por tanto, no hay una dirección positiva/negativa que indique
qué lado tiene la longitud mayor. La medición solo expresa una diferencia
geométrica relativa según la proyección 2D; no demuestra una asimetría
anatómica real ni una causa.

Para cada métrica deben estar visibles con visibilidad `>= 0.6` los cuatro
landmarks de sus dos segmentos y también los cuatro landmarks de hombros y
caderas que definen `S`. `S <= 1e-9` hace las diferencias no evaluables. Si
falta esa información, la métrica tiene `value: null`, estado
`not_assessable` y una explicación; no se reemplaza por cero.

## Estados de métricas, perspectivas y evaluación

| Estado | Significado |
|---|---|
| `within_threshold` | Existe un valor numérico y no satisface la condición estricta `>` del umbral |
| `exceeds_threshold` | Existe un valor numérico que sí satisface la condición estricta `>` |
| `measured` | Se calculó un ángulo de segmento informativo sin umbral |
| `not_assessable` | No hay puntos, visibilidad, coordenadas o geometría suficientes; el valor es `null` |

En una vista frontal o posterior, la falta de una inclinación requerida vuelve
la vista `not_assessable`. En perfiles, no poder formar una cadena completa,
tener altura visible cero o no poder completar las comparaciones de segmentos
requeridas también puede hacer la vista `not_assessable`. En posterior, si las
inclinaciones están disponibles pero una diferencia bilateral no lo está, la
vista puede quedar `needs_review`: el código marca las asimetrías no
calculables como métricas `not_assessable`, pero esa función no marca por sí
sola la vista como faltante requerida.

La regla global de `evaluate` es:

1. `not_assessable` si la sesión de captura no está completa o al menos una
   vista tiene ese estado.
2. Si ninguna vista es no evaluable, `needs_review` si al menos una vista lo
   requiere (por métricas fuera de umbral o comprobaciones no evaluables).
3. En otro caso, `ready`.

| Estado de vista/evaluación | Interpretación |
|---|---|
| `ready` | Las comprobaciones que se pudieron evaluar no superaron sus umbrales heurísticos. No certifica una postura correcta |
| `needs_review` | Hay una métrica que supera el umbral o una comprobación que requiere revisión |
| `not_assessable` | La captura está incompleta o falta geometría requerida para evaluar una vista o la evaluación global |

La completitud de fotos, la disponibilidad del informe y el estado postural son
campos distintos. En el flujo de evaluaciones, cuatro fotografías guardadas
pueden completar la sesión (`capture_session_complete: true`) aunque MediaPipe
no detecte una pose suficiente o el informe geométrico termine como
`not_assessable`. `readiness.ready` en la previsualización solo significa que
el encuadre y los landmarks satisfacen las comprobaciones de captura descritas
en [`PoseService`](../backend/app/services/pose_service.py); no prueba una
postura correcta ni que las fotos ya se hayan guardado.

## Alcance y limitaciones

- Los resultados dependen de puntos estimados por un modelo y de una única
  vista 2D; no son mediciones clínicas ni distancias anatómicas reales.
- El factor `4/3`, los umbrales y las reglas de visibilidad son configuración
  geométrica del proyecto, no una calibración de cada cámara o usuario.
- Las diferencias posteriores usan valor absoluto y no identifican un lado
  “mayor” en su valor final.
- La dirección es la de la imagen, no una declaración de lateralidad anatómica.
- Los umbrales no se deben presentar como estándares clínicos, y `ready` no es
  un diagnóstico ni evidencia de que no exista una condición.
- El servicio no calcula causas, no determina hombros adelantados/retrasados,
  no recomienda tratamiento y no emite diagnósticos.
