# Auditoría de Hugging Face: Fall Detection and Posture Classification

**Dataset:** [pat2echo/fall-detection-posture-classification](https://huggingface.co/datasets/pat2echo/fall-detection-posture-classification)  
**DOI citado por el dataset:** [10.5281/zenodo.21359208](https://doi.org/10.5281/zenodo.21359208)  
**Fecha de auditoría:** 18 de noviembre de 2026

## Alcance, acceso y licencia

Se revisaron la ficha, README, descripciones de columnas, manifiesto del repositorio y archivos locales descargados. El dataset declara **CC BY 4.0** y atribución a Patrick O. Ogbuitepu; citar el DOI y señalar cambios si se derivan materiales.

El manifiesto reporta 271 archivos y aproximadamente 2,785,428,978 bytes en total. Se descargaron los 26 CSV, 226 JPG, documentación y dos videos de muestra (uno de entrenamiento y uno de validación) a una carpeta temporal fuera del proyecto. No se incorporaron datos al workspace. No se descargaron los otros ocho videos por su tamaño agregado.

El README declara un único participante adulto, el autor, y ningún archivo de prueba. `train/` y `valid/` separan sesiones/escenarios, no personas.

## Inventario real

| Grupo | Archivos | Contenido |
|---|---:|---|
| Anotaciones temporales | 10 CSV | 3 de entrenamiento y 7 de validación; intervalos `start_time`, `end_time`, `action`, `is_fall`. |
| Resultados por frame | 3 CSV | Resultados del clasificador estático para frames seleccionados de cada video de entrenamiento. |
| Salidas de poses estáticas | 13 CSV | Features derivados, predicciones, datos de bounding box y resúmenes para las dos iteraciones y variantes del pipeline. |
| Imágenes | 226 JPG en dos carpetas | 113 imágenes en `train/pose/` y las mismas 113 en `train/pose-1st-iteration/`. |
| Videos | 10 MP4 según manifiesto | 3 de entrenamiento y 7 de validación; dos fueron descargados y decodificados para esta auditoría. |

### Imágenes y archivos de features

Los 113 archivos de cada carpeta tienen coincidencia exacta de contenido mediante SHA-256; no son 226 poses independientes. Las dimensiones de las imágenes (idénticas en ambas carpetas) son:

- 84 imágenes de 1151 × 1531 píxeles.
- 20 imágenes de 1221 × 1624 píxeles.
- 9 imágenes de 1046 × 1392 píxeles.
- No hubo JPG que OpenCV no pudiera decodificar.

`features_output.csv` contiene `image_name`, `is_upright`, porcentajes de soporte, clasificaciones izquierda/derecha para `stand`, `sit` y `lie`, y no coordenadas crudas de los 33 landmarks. En 13 de 113 filas, los campos de features están vacíos. Los CSV con sufijo `predicted` añaden `label` y `predicted_label`; la descripción indica que `label` se deriva del nombre de archivo, no de una evaluación postural experta e independiente. En la salida principal hay 112 etiquetas de archivo (`stand`: 65, `sit`: 32, `lie`: 15) y una etiqueta vacía; hay 12 filas etiquetadas sin predicción y una fila sin etiqueta. Las variantes `model1` y `model2` también son salidas publicadas, no evidencia de validación independiente.

Los CSV `static_pose_boundingbox_data*.csv` describen dimensiones de imagen, razón de aspecto y tamaño relativo de un bounding box. Los archivos `grouped_*` son resúmenes; la documentación advierte que algunos contienen una fila adicional con subencabezados. Estos recursos permiten explorar el formato y el comportamiento del pipeline publicado, pero no sustituyen landmarks crudos.

### Videos y anotaciones

La etiqueta `action` representa actividad/postura general —`Stand`, `Sit`, `Lie`— o transiciones —por ejemplo, `Stand-Sit`—; `is_fall` es un indicador booleano de caída. No son etiquetas de alineación postural fina ni corresponden a las futuras etiquetas de Posture AI.

| Split | Videos anotados | Segmentos | `is_fall=true` | `action` literal `None` | Duración cero (`start_time=end_time`) |
|---|---:|---:|---:|---:|---:|
| Entrenamiento | 3 | 105 | 13 | 14 | 43 |
| Validación | 7 | 488 | 50 | 56 | 233 |
| **Total** | **10** | **593** | **63** | **70** | **276** |

Los CSV no tienen campos vacíos en esas cuatro columnas; `None` es un valor literal que la documentación asocia a ausencia de actividad asignada. Se encontraron 4 segmentos exactamente duplicados en validación. Los 276 intervalos de duración cero y los duplicados requieren revisión antes de tratarlos como intervalos temporales válidos. En total, `is_fall` contiene 63 `true` y 530 `false`.

Los tres CSV de resultados por frame contienen 15.291 filas en total (807, 5.741 y 8.743). Registran frames seleccionados por el proceso de localización de movimiento, sus etiquetas/predicciones y salidas del clasificador; no son anotaciones de landmark crudo por frame. Aparecen valores `None` y `nan` en campos de etiqueta. No se calculan aquí métricas de precisión: los archivos no constituyen una prueba independiente y el participante es único.

### Videos descargados de muestra

| Archivo | Decodificación | Resolución | FPS | Frames | Duración calculada |
|---|---|---:|---:|---:|---:|
| `train/hr_fall_detection_1.mp4` | Correcta | 720 × 1280 | 30,008 | 1.511 | 50,35 s |
| `valid/fall_detection_9.mp4` | Correcta | 1280 × 720 | 30 | 3.821 | 127,37 s |

Los otros ocho MP4 no se descargaron; por tanto, no se verificaron sus frames ni sus metadatos de decodificación.

## Representación de MediaPipe

El README describe extracción de pose con MediaPipe y reglas geométricas para clasificar categorías estáticas. Los archivos revisados publican predicados como orientación `is_upright`, estimaciones `stand_left/right`, `sit_left/right`, `lie_left/right`, porcentajes asociados y algunas medidas del bounding box. **No contienen la serie cruda de coordenadas `x,y,z,visibility` de 33 landmarks** en los CSV auditados.

El pipeline del autor incluye detección/localización de movimiento, estimación de pose, reglas de postura estática y anotación temporal manual de actividad/caídas. El repositorio resulta útil para estudiar la estructura de datos y el flujo de imágenes/video; para probar MediaPipe con sus datos habría que volver a procesar las imágenes bajo la versión y configuración propias, sin asumir equivalencia de resultados.

## Qué puede aportar y qué no

- **Puede apoyar:** un ensayo exploratorio de lectura de etiquetas temporales; validación del manejo de imágenes y videos; inspección cualitativa de landmarks MediaPipe si se ejecuta el modelo sobre las imágenes; prueba de estados amplios de pie/sentado/acostado.
- **No permite:** demostrar generalización a nuevas personas, validar postura fina de pie, evaluar las cuatro orientaciones del protocolo ni entrenar y medir un clasificador de Posture AI sin cambiar la definición de etiquetas.
- **Riesgos de calidad:** un solo sujeto, test vacío, duplicación exacta de las dos carpetas de imágenes, 276 segmentos de duración cero, 4 segmentos duplicados en validación, filas sin detección de pose y valores `None`/`nan`.
- **No mezclar etiquetas:** `fall`, transiciones de actividad y `stand/sit/lie` no equivalen a etiquetas de alineación postural. Mantener el recurso separado y etiquetar claramente cualquier experimento.

## Referencias

- Ogbuitepu, P. O. (2026). *AI-Driven Posture Analysis Fall Detection System for the Elderly: Dataset*. [DOI 10.5281/zenodo.21359208](https://doi.org/10.5281/zenodo.21359208).
- [Ficha y README del dataset](https://huggingface.co/datasets/pat2echo/fall-detection-posture-classification).
- [Descripciones de columnas](https://huggingface.co/datasets/pat2echo/fall-detection-posture-classification/blob/main/column_descriptions.md) y [licencia CC BY 4.0](https://huggingface.co/datasets/pat2echo/fall-detection-posture-classification/blob/main/LICENSE.txt).
- [MediaPipe Pose Landmarker: documentación oficial](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker?hl=en).
