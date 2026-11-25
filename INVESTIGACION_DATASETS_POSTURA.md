# Investigación preliminar de datasets para Posture AI

**Fecha:** 11 de noviembre de 2026  
**Objetivo:** encontrar datos reutilizables para un prototipo que toma cuatro vistas estáticas de una persona de pie con una cámara RGB y usa MediaPipe Pose. Esta revisión también incluye los tres enlaces sugeridos por el usuario.

## Conclusión

No se encontró un dataset que combine imágenes RGB de las cuatro vistas estandarizadas de Posture AI (frente, perfil izquierdo, espalda y perfil derecho) con etiquetas de calidad postural. El dataset de Mendeley **Posture data from people aged 10 to 69 years** es el más prometedor para estudiar mediciones y etiquetas posturales: la ficha describe 1.149 participantes y evaluaciones de especialistas, pero los datos se obtuvieron mediante estereofotogrametría y no se describen como imágenes RGB. La licencia y los archivos descargables deben confirmarse antes de reutilizarlo. El dataset de Hugging Face sigue siendo interesante para poses generales y transiciones, pero solo incluye un participante.

La recomendación es **híbrida, pero con prioridad en datos propios para evaluar postura**:

- Los datasets públicos de pose pueden servir para estudiar landmarks, oclusiones y variación de cámaras, sujeto a sus licencias.
- No se deben tratar sus etiquetas de actividad o coordenadas articulares como etiquetas de postura correcta/incorrecta.
- Para evaluar el flujo real y cualquier criterio de postura, se necesitarán datos capturados con el protocolo y la cámara del proyecto, con consentimiento y una rúbrica definida antes de grabar.
- Como el sistema ya usa MediaPipe, descargar un dataset grande de pose no es requisito para continuar con la validación del flujo actual.

## Comparación de candidatos

| Dataset | Qué aporta | Qué no resuelve para Posture AI | Acceso y restricciones verificadas |
|---|---|---|---|
| [Human3.6M](https://vision.imar.ro/human3.6m/description.php) | 3.6 millones de poses; 11 actores; 17 escenarios; video sincronizado de cuatro cámaras calibradas y anotaciones 3D de articulaciones y ángulos. Puede ser útil como referencia multivista para investigar procesamiento de pose. | Las cuatro cámaras no están documentadas como las cuatro orientaciones del protocolo del proyecto. Las anotaciones descritas son de pose 3D, no una valoración validada de postura estática. | La [licencia oficial](https://vision.imar.ro/human3.6m/eula.php) limita el uso gratuito a fines académicos y requiere solicitarlo desde una dirección académica. No asumir que permite otros usos. |
| [MPI-INF-3DHP](https://vcai.mpi-inf.mpg.de/3dhp-dataset/) | Dataset de estimación de pose 3D monocular; el artículo describe variedad de poses, apariencia, oclusiones y puntos de vista, con anotaciones de pose obtenidas mediante captura multicámara. | Está orientado a estimación de pose, no a medir calidad postural estática ni a capturar cuatro vistas ortogonales estandarizadas. | La página consultada no dejó claras las condiciones actuales de descarga y licencia. Confirmarlas con los autores antes de descargar o usar. |
| [3DPW](https://virtualhumans.mpi-inf.mpg.de/3DPW/) | 60 secuencias de video en condiciones reales con anotaciones de pose 2D/3D y parámetros de cámara. Puede aportar ejemplos de variación visual en una sola cámara. | Es video tomado con cámara de teléfono en movimiento; no es un protocolo de cuatro vistas estáticas ni proporciona etiquetas de calidad postural. | Su [licencia oficial](https://virtualhumans.mpi-inf.mpg.de/3DPW/license.html) permite únicamente investigación científica no comercial; prohíbe uso comercial y compartir el dataset con terceros sin permiso escrito. |
| [SitPose](https://arxiv.org/abs/2412.12216v1) | El artículo describe 33,409 observaciones de 36 participantes, con seis clases sentadas y una clase de pie, usando coordenadas articulares de un sensor Kinect de profundidad. Es una referencia de cómo se estructuró un estudio de clasificación postural. | Se centra principalmente en postura sentada y usa un sensor de profundidad, no imágenes RGB con las cuatro vistas del proyecto. Una clase “de pie” no equivale a las cuatro posturas de pie del protocolo. | En el artículo consultado no se verificó un enlace público de descarga ni una licencia para el dataset. Tratarlo como referencia bibliográfica, no como datos disponibles, hasta confirmarlo con los autores. |
| [Silhouettes for Human Posture Recognition (Kaggle)](https://www.kaggle.com/datasets/mexwell/silhouettes-for-human-posture-recognition) | La ficha declara 4,800 imágenes de 512 × 512: 1,200 por clase (`Sitting`, `Standing`, `Bending`, `Lying`). Kaggle declara [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Es el candidato revisado más cercano para ensayar clasificación de imágenes por categoría general. | Solo hay una clase `Standing`; no etiqueta alineación postural ni las cuatro vistas. Son siluetas, no imágenes con landmarks; no es un reemplazo directo para el flujo MediaPipe ni valida criterios posturales. La ficha menciona una atribución a una foto de Unsplash, pero no documenta de forma suficiente la procedencia de cada imagen. | La licencia CC BY 4.0 indicada por Kaggle permite compartir/adaptar con atribución y cumplimiento de sus condiciones; conserva la atribución solicitada por la ficha y verifica derechos/procedencia antes de publicar derivados. La página indica archivo ZIP de ~30.7 MB, versión 1. |
| [Posture data from people aged 10 to 69 years (Mendeley Data)](https://data.mendeley.com/datasets/5tv354mhs3/2) | La ficha de versión 2 declara **1.149 sujetos de 10 a 69 años**, datos de estereofotogrametría, parámetros posturales sagitales y medidas FC, FL y KI (también normalizadas por altura del tronco). Incluye clasificaciones de hipercifosis torácica e hiperlordosis lumbar hechas por expertos biomédicos, con correcciones y reevaluación de casos críticos. Es relevante como referencia de criterios/etiquetas y diversidad de edades. | No se describe como colección de imágenes RGB ni como capturas en las cuatro vistas de Posture AI. Parece más apropiado para estudiar medidas y categorías sagitales que para entrenar directamente el detector visual o un clasificador de nuestras imágenes. Incluye menores, por lo que cualquier uso debe respetar estrictamente permisos y restricciones de datos sensibles. | DataCite registra versión 2 como abierta bajo [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). El artículo descriptivo enlaza la versión 1 del dataset; por tanto, el esquema y filas de la versión 2 deben contrastarse antes del análisis. La ficha web no expuso el listado de archivos en esta revisión. Dataset DOI: [10.17632/5tv354mhs3.2](https://doi.org/10.17632/5tv354mhs3.2). |
| [Fall Detection and Posture Classification (Hugging Face)](https://huggingface.co/datasets/pat2echo/fall-detection-posture-classification) | El README declara 113 imágenes estáticas de poses, videos RGB en 3 ambientes y CSV con segmentos temporales etiquetados (`Stand`, `Sit`, `Lie` y transiciones; bandera de caída). También incluye features derivados de MediaPipe. El dataset declara [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), autoría y consentimiento del participante. | El propio README declara un solo participante (el investigador). No hay conjunto de prueba independiente (`test` está reservado, sin archivos); entrenamiento/validación no prueban generalización entre personas. Es detección de actividad/caídas y categorías amplias, no alineación postural detallada. No se especifican las cuatro vistas controladas del proyecto. | La ficha pública declara CC BY 4.0. Dar atribución y citar el dataset/DOI antes de reutilizarlo; no presentarlo como validación clínica. El README recomienda verificar la cobertura al citar el número de videos de validación porque señala una discrepancia entre la tesis y la publicación. |

## Enlaces sugeridos por el usuario

### Smart AIoT Posture Assistant

[Repositorio](https://github.com/vuhamthieu/smart-posture-assistant) · [CSV de landmarks](https://github.com/vuhamthieu/smart-posture-assistant/blob/main/src/posture_dataset_v2.csv) · [herramienta de recolección](https://github.com/vuhamthieu/smart-posture-assistant/blob/main/src/collect_data.py)

- Es un sistema de clasificación de postura **sentada**, orientado a Raspberry Pi.
- El README describe cuatro etiquetas: `Good`, `Hunch`, `Lean` y `Head Tilt`; extrae características geométricas de landmarks y recomienda validación agrupada por persona (`person_id`).
- El repositorio incluye `src/posture_dataset_v2.csv` (aprox. 4.25 MB). Verifiqué el encabezado: contiene `label`, `person_id` y coordenadas/confianza de 17 puntos clave compatibles con el esquema MoveNet descrito en su README. Esto es un dataset de landmarks etiquetados, no un conjunto de imágenes con cuatro vistas.
- El código de recolección documenta que las muestras se etiquetan mientras se capturan; el README indica que no se guardan las imágenes/videos en ese proceso. Es un buen ejemplo de flujo de anotación y separación por participante, pero no verifica por sí solo la calidad científica de las etiquetas.
- No aparece un archivo `LICENSE` en la raíz del repositorio; la URL de licencia devuelve 404. No asumir permiso para redistribuir, copiar el CSV, entrenar con él o incorporar el código. Pedir autorización/licencia clara al autor antes de usar sus datos o código.
- **Utilidad para Posture AI:** referencia para diseñar esquema de landmarks, recolección y evaluación por persona; potencialmente relevante para modalidad sentada solo si se resuelven licencia, etiquetas y diferencias de modelo. No sirve como dataset directo de las cuatro vistas de pie.

### Sitting-Posture-Recognition

[Repositorio](https://github.com/nvinayvarma189/Sitting-Posture-Recognition)

- Demo de clasificación de **postura sentada desde el perfil lateral**, con clases como posición recta, encorvada, reclinada y posiciones de manos/piernas.
- El README indica que usa OpenPose y un modelo Keras descargado desde Dropbox. El repositorio incluye ejemplos de imágenes/resultados, pero no presenta un dataset de entrenamiento estructurado comparable al CSV anterior.
- El código del repositorio tiene licencia [MIT](https://github.com/nvinayvarma189/Sitting-Posture-Recognition/blob/master/LICENSE). Esa licencia no demuestra los derechos sobre imágenes de terceros ni sobre el modelo descargado por separado; revisar esos recursos individualmente antes de reutilizarlos.
- **Utilidad para Posture AI:** referencia educativa de reglas geométricas y del enfoque de vista lateral; no es un dataset ni aborda las cuatro vistas de pie. Usa OpenPose, no el detector MediaPipe ya integrado en este proyecto.

### Documentación de MediaPipe Pose Landmarker

[Documentación oficial de Google](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker?hl=en)

- Es documentación de una herramienta de estimación de pose, no un dataset ni un protocolo validado de evaluación postural.
- Describe landmarks en coordenadas de imagen y coordenadas 3D del mundo, y modos para procesar imágenes o video.
- Posture AI ya usa MediaPipe Pose Landmarker y dibuja los landmarks. La documentación puede orientar el uso de sus salidas, pero no define qué debe considerarse postura correcta ni valida los umbrales de captura de este proyecto.

### Silhouettes for Human Posture Recognition (Kaggle)

[Dataset en Kaggle](https://www.kaggle.com/datasets/mexwell/silhouettes-for-human-posture-recognition)

- La metadata pública de Kaggle declara **4,800 imágenes** de **512 × 512**, con 1,200 imágenes en cada carpeta: `Sitting`, `Standing`, `Bending` y `Lying`. El archivo publicado es un ZIP de aproximadamente 30.7 MB.
- La ficha indica la licencia **Attribution 4.0 International (CC BY 4.0)**. Para reutilizar o adaptar los datos, se debe dar atribución adecuada, enlazar la licencia e indicar cambios; la ficha también reconoce una foto de Amir Hosseini en Unsplash. La procedencia exacta de todas las imágenes no queda descrita con claridad.
- **Utilidad:** puede servir para probar un pipeline básico de clasificación de siluetas o como material educativo de clasificación gruesa.
- **No es adecuado como dataset de evaluación postural de pie:** `Standing` solo dice que la figura está de pie. No etiqueta desviaciones/alineación, no identifica frente/perfiles/espalda y no ofrece landmarks o metadatos de participante. Al ser siluetas, además, su apariencia difiere de las imágenes RGB que recibe actualmente MediaPipe.
- **Recomendación:** no mezclarlo con datos propios ni usarlo para afirmar que Posture AI reconoce postura correcta/incorrecta. Si se quiere experimentar con un clasificador separado de siluetas, primero inspeccionar manualmente una muestra y registrar la atribución y la licencia en ese experimento. No se descargó ni añadió al proyecto.

### Fall Detection and Posture Classification (Hugging Face)

[Dataset en Hugging Face](https://huggingface.co/datasets/pat2echo/fall-detection-posture-classification) · [README y metodología](https://huggingface.co/datasets/pat2echo/fall-detection-posture-classification/blob/main/README.md) · [Licencia](https://huggingface.co/datasets/pat2echo/fall-detection-posture-classification/blob/main/LICENSE.txt) · [DOI de Zenodo](https://doi.org/10.5281/zenodo.21359208)

- El README describe **113 imágenes estáticas** de poses y **10 videos RGB** (3 para entrenamiento, 7 para validación) con anotaciones temporales de actividad y caída. Las clases/segmentos incluyen `Stand`, `Sit`, `Lie` y transiciones como `Stand-Lie`; las imágenes estáticas incluyen poses como estar de pie, sentarse, acostarse, doblarse, ponerse en cuclillas y variantes/oclusiones.
- También contiene características derivadas de MediaPipe y resultados de un clasificador basado en reglas, lo que podría servir para inspeccionar un ejemplo de pipeline de pose. La ficha identifica investigación de maestría y atribuye los datos a un participante adulto que dio consentimiento.
- El repositorio declara **CC BY 4.0**: reutilizar exige atribución adecuada, enlace a la licencia e indicar cambios. También se recomienda citar el registro DOI de Zenodo indicado por el autor.
- **Limitación crítica:** todas las imágenes y videos muestran a un único participante. Aunque se grabaron en distintos momentos y lugares, el split train/valid no evalúa generalización a personas distintas. El README reserva un `test/` pero no presenta archivos de prueba.
- **Para nuestro caso:** es el candidato más cercano para estudiar landmarks MediaPipe y estados generales de pie/sentado/acostado, y para probar la integración de video/etiquetas temporales. No etiqueta desviaciones sutiles ni las cuatro vistas front/lateral/espalda/lateral; sus datos de caída tampoco son necesarios para la meta actual.
- **Recomendación:** sí puede considerarse para una prueba exploratoria de parsing de features o de actividad amplia, respetando la atribución. No usarlo para evaluar postura de pie, afirmar precisión con nuevas personas, ni sustituir el piloto propio. No se descargó ni se añadió al proyecto.

### Posture data from people aged 10 to 69 years (Mendeley Data)

[Dataset versión 2](https://data.mendeley.com/datasets/5tv354mhs3/2) · [DOI del dataset](https://doi.org/10.17632/5tv354mhs3.2) · [Artículo descriptivo](https://doi.org/10.1016/j.dib.2024.110718)

- La ficha indica que se publicó el **11 de julio de 2024**, versión 2, y contiene datos de **1.149 sujetos de 10 a 69 años**, obtenidos por estereofotogrametría.
- Describe antropometría, parámetros posturales sagitales y métricas fleche cervicale (FC), fleche lombaire (FL) e índice de cifosis (KI), tanto en valores absolutos como normalizados respecto a la altura del tronco.
- La presencia de hipercifosis torácica e hiperlordosis lumbar fue categorizada por especialistas biomédicos usando medidas e inspección visual; la ficha dice que hubo verificaciones algorítmicas y reevaluación experta de casos críticos, y que se ofrecen etiquetas originales y corregidas.
- El artículo descriptivo detalla un CSV con variables `age`, `gender`, `height`, `weight`, `BMI`, `distC7S1`, `cerv`, `thorac`, `lumb`, `KI`, `FC`, `FL`, `KI%`, `FC%`, `FL%`, y etiquetas originales/revisadas de hipercifosis e hiperlordosis. **El artículo apunta a la versión 1 del dataset (10.17632/5tv354mhs3.1), no a la versión 2 enlazada aquí.** No asumir que v2 tiene el mismo archivo o esquema sin inspeccionarla.
- **Utilidad:** de lo revisado, es el recurso más relevante para investigar cómo operacionalizar medidas/etiquetas posturales sagitales y comprobar si hay una base experta para una rúbrica. No sustituye una revisión de criterios con un profesional ni convierte el modelo en diagnóstico.
- **Límite técnico:** la descripción no presenta imágenes RGB ni etiquetas para nuestras cuatro orientaciones; los datos son de estereofotogrametría. No parece poder entrenar directamente el pipeline de cámara/MediaPipe actual. Sería necesario revisar los archivos y esquemas descargables para saber si se pueden comparar medidas.
- **Licencia:** el registro oficial [DataCite del DOI versión 2](https://api.datacite.org/dois/10.17632/5tv354mhs3.2) declara acceso abierto y CC BY 4.0. Al reutilizarlo, dar atribución, enlazar la licencia e indicar cambios. La versión 2 está disponible públicamente en Mendeley; aún falta inspeccionar qué archivos contiene exactamente.
- **Caveat metodológico:** el artículo indica que se debe hablar de datos de referencia, no normativos: la muestra no es representativa y las personas participantes estaban libres de síntomas. No trasladar conclusiones a pacientes ni presentar las etiquetas como diagnóstico. La metodología es escaneo 3D del contorno dorsal con marcadores anatómicos; no son mediciones radiográficas.
- **Privacidad:** el rango incluye menores de edad. Aunque el artículo describe consentimiento y aprobación ética para el estudio original, eso no sustituye las obligaciones éticas o de privacidad de un nuevo análisis. Para el piloto propio de Posture AI, empezar solo con adultos voluntarios y consentimiento explícito.
- **Recomendación:** priorizarlo como referencia metodológica/científica para el perfil sagital. Antes de usar datos, comparar el inventario/esquema de v2 con el artículo y registrar el archivo, versión, atribución y alcance del análisis. No entrenarlo como modelo de imágenes RGB ni como sistema clínico.

## Camino de trabajo acordado: perfil sagital

Se eligió explorar primero el **perfil sagital** (vista lateral) en lugar de definir desde ahora una clasificación general de las cuatro vistas. El alcance se limita a investigación y prototipo; no constituye diagnóstico ni recomendación clínica.

1. **Auditar la versión 2 de Mendeley:** confirmar archivos, columnas, valores faltantes, identificadores disponibles, documentación de los labels y licencia/atribución en el paquete real. Mantener el DOI de versión 2; no asumir que es igual a la versión 1 descrita en el artículo.
2. **Hacer análisis exploratorio tabular, no clínico:** revisar distribuciones y relaciones entre métricas FC/FL/KI normalizadas y las etiquetas expertas revisadas. Registrar el sesgo de selección, la muestra de voluntarios sin síntomas y la inclusión de menores; considerar análisis inicial de adultos solamente.
3. **Traducir el objetivo a variables observables por cámara:** con revisión calificada, decidir qué relaciones anatómicas del perfil podrían observarse con landmarks 2D de MediaPipe. No asumir que pueden reproducir FC/FL/KI, que se derivan de una reconstrucción de superficie 3D.
4. **Probar el flujo técnico de perfil:** en una siguiente iteración se podría agregar un modo/piloto de una sola vista lateral, sin eliminar el flujo actual de cuatro vistas, y medir encuadre, repetibilidad y estabilidad.
5. **Recolectar datos propios solo después de definir el protocolo:** participantes adultos voluntarios, consentimiento, colocación fija de cámara, ropa/iluminación/posición documentadas y separación de datos por participante. No asignar etiquetas de alteración postural sin una rúbrica y supervisión apropiadas.
6. **Evaluar antes de clasificar:** primero medir la repetibilidad y el acuerdo entre la vista RGB y una referencia adecuada; solo si hay datos emparejados suficientes y supervisión pertinente considerar un modelo.

## Recomendación práctica

1. **No entrenar todavía un clasificador** ni descargar datos con licencias no confirmadas.
2. **Validar primero la captura actual** con una prueba piloto pequeña: varias personas voluntarias, las cuatro vistas y la cámara real. El objetivo inicial es comprobar repetibilidad, encuadre y detección, no etiquetar diagnósticos.
3. Antes de guardar imágenes, definir consentimiento, acceso y retención. No publicar ni redistribuir imágenes o datasets ajenos.
4. Si el proyecto necesita medir desviaciones posturales, definir previamente una rúbrica y buscar revisión de una persona calificada; separar “no se pudo medir” de cualquier resultado postural.
5. Se puede usar `smart-posture-assistant` como inspiración para el formato de landmarks y la validación por participante, pero **no copiar ni entrenar con su CSV** hasta aclarar derechos y confirmar que las clases de sentado son apropiadas para nuestro objetivo.
6. El dataset de siluetas de Kaggle puede probarse en un experimento didáctico de clasificación de categorías generales, respetando CC BY 4.0; **no usarlo como evidencia de evaluación postural ni combinarlo como si tuviera las mismas etiquetas que el protocolo propio**.
7. El dataset de Hugging Face puede apoyar experimentos exploratorios de poses generales/transiciones y revisión de features MediaPipe; **su único participante impide usarlo para demostrar generalización** y no representa el protocolo de cuatro vistas.
8. Revisar el artículo y los archivos de la versión 2 de Mendeley para fundamentar métricas sagitales; la licencia CC BY 4.0 está registrada en DataCite, pero se debe conservar la atribución y verificar el contenido real de los archivos. Tratar con cautela los datos de menores. Usarlo como referencia metodológica, no como imágenes para entrenar MediaPipe.
9. Si después se desea probar la robustez de landmarks, considerar un dataset de pose como Human3.6M o MPI-INF-3DHP solo después de verificar acceso, licencia y compatibilidad de sus esqueletos con MediaPipe.
10. Separar entrenamiento y prueba por participante cuando se construya un dataset propio, para evitar que imágenes de una misma persona aparezcan en ambos grupos.

## Límites de esta revisión

- Es una comparación inicial de siete recursos, no una revisión sistemática de literatura.
- No se incorporó ningún dataset al proyecto ni se aceptaron licencias en nombre del usuario. Se consultó el encabezado y una muestra del CSV publicado; no se evaluó la totalidad del archivo ni su procedencia más allá de lo que declara el repositorio.
- “Dataset descrito en un artículo” no significa que los datos estén públicamente disponibles.
- La compatibilidad con MediaPipe no está garantizada: habría que mapear los esqueletos y comprobar diferencias de anotación.
- Ninguna de las fuentes consultadas valida criterios clínicos para este proyecto.

## Fuentes consultadas

- [Human3.6M: descripción oficial](https://vision.imar.ro/human3.6m/description.php) y [acuerdo de licencia](https://vision.imar.ro/human3.6m/eula.php).
- [MPI-INF-3DHP: página oficial](https://vcai.mpi-inf.mpg.de/3dhp-dataset/).
- [3DPW: descripción oficial](https://virtualhumans.mpi-inf.mpg.de/3DPW/) y [licencia oficial](https://virtualhumans.mpi-inf.mpg.de/3DPW/license.html).
- [SitPose, artículo en arXiv](https://arxiv.org/abs/2412.12216v1).
- [Smart AIoT Posture Assistant](https://github.com/vuhamthieu/smart-posture-assistant), README, código de recolección y CSV de landmarks.
- [Sitting-Posture-Recognition](https://github.com/nvinayvarma189/Sitting-Posture-Recognition), [README](https://github.com/nvinayvarma189/Sitting-Posture-Recognition/blob/master/README.md) y [licencia MIT del código](https://github.com/nvinayvarma189/Sitting-Posture-Recognition/blob/master/LICENSE).
- [MediaPipe Pose Landmarker, documentación oficial](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker?hl=en).
- [Silhouettes for Human Posture Recognition, ficha y metadata de Kaggle](https://www.kaggle.com/datasets/mexwell/silhouettes-for-human-posture-recognition) y [texto de CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- [Fall Detection and Posture Classification en Hugging Face](https://huggingface.co/datasets/pat2echo/fall-detection-posture-classification), [README](https://huggingface.co/datasets/pat2echo/fall-detection-posture-classification/blob/main/README.md), [descripciones de archivos](https://huggingface.co/datasets/pat2echo/fall-detection-posture-classification/blob/main/file_descriptions.md), [licencia CC BY 4.0](https://huggingface.co/datasets/pat2echo/fall-detection-posture-classification/blob/main/LICENSE.txt) y [registro DOI](https://doi.org/10.5281/zenodo.21359208).
- [Posture data from people aged 10 to 69 years, Mendeley Data versión 2](https://data.mendeley.com/datasets/5tv354mhs3/2), [DOI del dataset](https://doi.org/10.17632/5tv354mhs3.2) y [artículo descriptivo](https://doi.org/10.1016/j.dib.2024.110718).
