# Interpretación de resultados

[`PostureObservationService`](../backend/app/services/posture_observation_service.py)
traduce el informe geométrico existente a textos estructurados. No recalcula
landmarks, ángulos, proporciones ni umbrales: cada explicación usa el
`name`, `label`, `value`, `unit`, `threshold`, `status` y `observation` del
resultado de `GeometricPostureEvaluationService`.

## Estructura de salida

El objeto `posture_observations`, añadido por
[`GET /api/evaluations/{evaluation_id}`](../backend/app/main.py), incluye:

| Campo | Contenido |
|---|---|
| `status` | Estado global recibido del informe geométrico, salvo captura incompleta o informe no disponible, que se reflejan como `not_assessable` |
| `capture_session_complete` | Si se guardaron las cuatro fotografías requeridas |
| `posture_evaluation_available` | Si hay un informe geométrico disponible |
| `summary` | Resumen dinámico del estado; para `needs_review` cuenta métricas que superan umbral, perspectivas evaluables y perspectivas en revisión |
| `aspects_observed` | Solo observaciones de métricas con severidad `attention`, con el nombre de la perspectiva |
| `views_requiring_review` | Etiquetas de las perspectivas cuyo estado es `needs_review` |
| `views` | Las cuatro perspectivas, cada una con etiqueta, estado y observaciones individuales |
| `disclaimer` | Aviso de que es análisis geométrico heurístico orientativo y no diagnóstico médico |

Cada observación presenta `title`, `description`, `severity`,
`related_metrics` y `view`. Los niveles usados son `info`, `attention` y
`review`.

## Reglas de interpretación implementadas

| Métrica o condición | Cuándo se genera | Explicación | Severidad |
|---|---|---|---|
| `shoulder_tilt`, `pelvis_tilt` | Valor finito con estado `within_threshold` o `exceeds_threshold` | Conserva grados y signo; comunica qué lado de la imagen queda más bajo y si la medición supera el umbral configurado | `info` / `attention` |
| `profile_*_alignment` | Valor finito con estado evaluable | Conserva la proporción con signo y explica si el punto está desplazado a derecha o izquierda de la imagen respecto al tobillo | `info` / `attention` |
| `*_asymmetry` posterior | Valor finito con estado evaluable | Explica la diferencia geométrica bilateral normalizada; la métrica es no negativa | `info` / `attention` |
| `profile_segment_deviation_*` | Valor finito con estado evaluable y etiqueta que identifica los segmentos | Nombra los dos segmentos, conserva grados y comunica el estado frente al umbral | `info` / `attention` |
| Ángulos individuales `profile_*_angle` | Estado `measured` | Explica el ángulo firmado respecto a la vertical de la imagen y aclara que no tiene umbral | `info` |
| Métrica `not_assessable` o sin valor finito | No se pudo calcular | Se conserva el motivo del cálculo geométrico; no se genera una conclusión postural para esa métrica | `info` |
| Perspectiva `needs_review` | Estado de perspectiva recibido | Añade un motivo que identifica las métricas `exceeds_threshold` o `not_assessable`; si hay umbral numérico, lo incluye | `review` |
| Captura incompleta o informe ausente | No hay evaluación geométrica utilizable | Indica la falta de información, sin listar conclusiones posturales | `info` |

Para una métrica que supera un umbral, el servicio usa el `threshold` y `unit`
existentes en el informe. Para cambios angulares de perfil, identifica los dos
segmentos a partir de la etiqueta generada por el evaluador. Si la etiqueta
no permite identificar esa comparación, la observación de métrica queda como
no disponible en vez de inventar el par.

`views_requiring_review` se obtiene de las vistas con estado
`needs_review`. `aspects_observed` se obtiene solamente de observaciones de
métrica con severidad `attention`; una nota general de revisión o una métrica
no evaluable no se convierte en una alerta de desviación. El detalle por
perspectiva conserva todas las observaciones, incluidas las informativas y las
no evaluables. Las métricas técnicas originales permanecen separadas en
`posture_evaluation.views[*].metrics`.

## Resumen general y estados

El estado y la completitud no se deducen uno del otro:

- Si `capture_session_complete` es falso, el resumen indica que la sesión no
  representa una evaluación completa.
- Si la captura está completa pero `posture_evaluation_available` es falso,
  indica que aún no hay informe geométrico.
- Con estado global `ready`, el resumen dice que las métricas evaluables están
  dentro de los umbrales heurísticos; no afirma que la persona tenga una
  postura médicamente correcta.
- Con estado `needs_review`, el resumen diferencia cuántas métricas superan
  umbral, cuántas perspectivas son evaluables y cuántas requieren revisión.
- Con estado `not_assessable`, informa cuántas perspectivas no pudieron
  evaluarse completamente y cuántas sí fueron evaluables.

Los estados de las perspectivas son los generados por el evaluador geométrico.
La regla global actual establece `not_assessable` si la captura está
incompleta o alguna vista no es evaluable; en otro caso `needs_review` si una
vista lo requiere; de lo contrario `ready`.

## Ejemplos ilustrativos

Los siguientes casos son ficticios; no provienen de fotografías ni de datos de
una persona. Se muestran extractos representativos del formato generado.

### 1. Cuatro perspectivas evaluables dentro de los umbrales

Condiciones: captura completa, informe disponible, las cuatro vistas tienen
estado `ready`; las métricas de inclinación, alineación y diferencias
bilaterales que se pudieron calcular están en `within_threshold`. Los ángulos
individuales de perfil conservan estado `measured`.

```json
{
  "status": "ready",
  "capture_session_complete": true,
  "posture_evaluation_available": true,
  "summary": "Las métricas evaluables están dentro de los umbrales heurísticos configurados. Este resultado es orientativo.",
  "aspects_observed": [],
  "views_requiring_review": []
}
```

En el detalle puede aparecer, por ejemplo: “La posición horizontal del
hombro presenta una desviación de +0.0200 respecto al tobillo, hacia la derecha
de la imagen; la medición está dentro del umbral heurístico configurado.”
Este texto informa una medida de imagen, no una conclusión anatómica.

### 2. Una comparación angular supera su umbral

Condiciones: las cuatro perspectivas son evaluables; una métrica
`profile_segment_deviation_1` tiene valor `16.4°`, estado
`exceeds_threshold` y umbral `15°`; la perspectiva `right` está en
`needs_review`, y las otras tres en `ready`.

```json
{
  "status": "needs_review",
  "capture_session_complete": true,
  "posture_evaluation_available": true,
  "summary": "Se identificó 1 medición que supera el umbral heurístico. Perspectivas evaluables: 4; perspectivas que requieren revisión: 1.",
  "views_requiring_review": ["Perfil derecho"],
  "example_observation": {
    "title": "Motivo de revisión",
    "description": "Esta perspectiva requiere revisión porque el cambio angular entre oreja-hombro y hombro-cadera supera el umbral heurístico de 15°.",
    "severity": "review",
    "related_metrics": ["profile_segment_deviation_1"],
    "view": "right"
  }
}
```

El extracto `example_observation` representa una observación dentro de
`views.right.observations`; el servicio no emite ese campo de nivel superior.
La explicación identifica los segmentos y el límite existente, sin atribuir
una causa clínica.

### 3. Sesión incompleta

Condiciones: todavía falta una o más fotografías; por ello no hay informe
geométrico disponible y el servicio no presenta conclusiones.

```json
{
  "status": "not_assessable",
  "capture_session_complete": false,
  "posture_evaluation_available": false,
  "summary": "La sesión de fotografías está incompleta; este resultado no representa una evaluación completa.",
  "aspects_observed": [],
  "views_requiring_review": []
}
```

Cada vista se representa como `not_assessable` con una observación explicando
que no hay informe geométrico para esa perspectiva. Una captura completa que
termine con landmarks faltantes es un caso diferente: las fotos pueden estar
completas y el informe disponible, mientras que el estado geométrico queda
`not_assessable`.

## Restricciones semánticas y limitaciones

- No diagnostica enfermedades, lesiones ni condiciones clínicas y no
  recomienda tratamientos o ejercicios.
- No atribuye causas a una desviación ni concluye que exista “mala postura”.
- No afirma que los hombros estén adelantados o retrasados: las métricas
  disponibles no permiten esa conclusión fiable.
- “Izquierda” y “derecha” describen la imagen, nunca lateralidad anatómica.
- Conserva los signos positivos y negativos; las diferencias posteriores son
  no negativas porque el evaluador calcula una diferencia absoluta.
- Si una métrica no es evaluable, comunica el motivo disponible o la falta de
  información. No la convierte en cero ni en una conclusión.
- Los textos son reglas deterministas basadas en resultados existentes; no se
  consulta una IA generativa, un servicio de nube ni una API externa.
