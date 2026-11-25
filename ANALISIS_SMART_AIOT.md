# Análisis de Smart AIoT Posture Assistant

**Repositorio:** [vuhamthieu/smart-posture-assistant](https://github.com/vuhamthieu/smart-posture-assistant)  
**Fecha de revisión:** 18 de noviembre de 2026

## Alcance y permisos

Se revisaron remotamente el README, `src/collect_data.py`, `src/utils.py`, `src/ml_inference.py`, el esquema de columnas descrito y el listado de archivos de la raíz del repositorio. **No se descargó el CSV ni se incorporó código o datos a Posture AI.**

El listado consultado no incluye un archivo `LICENSE` en la raíz y la ruta `LICENSE` responde 404. La ausencia de una licencia explícita significa que no se debe asumir permiso para copiar o redistribuir el código o CSV, entrenar con esos datos ni incorporarlos a este proyecto. Solicitar autorización y términos escritos al autor antes de cualquier reutilización.

## CSV y recolección

El README describe `posture_dataset_v2.csv` con **53 columnas**:

- `label`
- `person_id`
- 17 landmarks MoveNet, cada uno con `y`, `x` y `conf` (confianza), para 51 columnas adicionales.

Los 17 puntos son nariz, ojos, orejas, hombros, codos, muñecas, caderas, rodillas y tobillos. El orden de cada tripleta es `y, x, confianza`; las coordenadas del código se producen en el marco normalizado del modelo. El CSV almacena puntos y confianza, no fotos ni video.

El recolector presenta botones para `good`, `lean`, `hunch` y `tilt`, más un `person_id` numérico que el usuario puede cambiar (valor inicial `1`). Mantener presionado un botón guarda muestras repetidas aproximadamente cada 150 ms. El código solo agrega una fila si la confianza de nariz y ambos hombros supera `0,3`. La implementación es un ejemplo de captura etiquetada en vivo, pero las etiquetas son las asignadas durante la captura, no una revisión experta independiente.

La referencia a `person_id` permite agrupar una evaluación por sujeto; el repositorio recomienda Leave-One-Group-Out. Sin embargo, un número en el CSV no prueba por sí mismo anonimización, unicidad persistente o separación correcta de sesiones. El README reporta métricas de su sistema; no se revalidaron esas cifras ni los datos/modelos que las originaron.

## Extracción de las 31 características

`src/utils.py` implementa un vector de 31 valores a partir de siete puntos de la parte superior del cuerpo:

1. **21 valores de entrada geométrica:** para nariz, ojos, orejas y hombros, agrega `x` y `y` relativos a la nariz, en píxeles calculados con el ancho/alto del frame, junto con la confianza de cada punto.
2. **10 características derivadas:** ángulo cuello/hombros; desplazamiento horizontal del centro de hombros respecto al centro de imagen; longitud cuello/nariz respecto a distancia entre ojos; ancho de cara relativo al frame; ángulo de cuello repetido en valor absoluto; diferencia vertical entre hombros; diferencia nariz/orejas normalizada por ancho de cara; confianza media; producto del ángulo y ancho relativo de cara; inclinación de la línea de ojos.

La función estima una posición de boca a partir de la distancia entre ojos o, si no hay confianza suficiente, de la anchura de hombros. Si las orejas no son confiables, sustituye el ancho de cara por el 15 % del ancho del frame. Estas decisiones, la mezcla de magnitudes en píxeles y proporciones, y la repetición del ángulo deben analizarse antes de tratar las 31 variables como una representación biomecánica. No se adoptan ni copian en Posture AI.

El código revisa siete puntos principales con umbral de confianza `0,25` y exige al menos cinco. El recolector usa otra condición para guardar (nariz y hombros con confianza superior a `0,3`); ambas reglas y los botones son características de esa implementación, no criterios validados para nuestro sistema.

## Relevancia para Posture AI

**Aporta como referencia conceptual:** esquema de keypoints con participante; idea de guardar landmarks y grupos de sujetos; captura etiquetada; transformación de coordenadas a geometría y evaluación sin mezclar a la misma persona entre entrenamiento y prueba.

**No es directamente compatible:** está orientado a postura sentada y clases `good/lean/hunch/tilt`; usa MoveNet de 17 puntos, no los 33 landmarks del MediaPipe Pose Landmarker actual; el recolector no conserva imágenes y no representa cuatro vistas de pie. Sus etiquetas no se pueden fusionar con las de Mendeley, Hugging Face o nuestro futuro dataset.

## Conclusión

Usar únicamente como referencia metodológica pública mientras no haya licencia/acuerdo que cubra el uso previsto. No bajar, copiar, adaptar ni redistribuir `posture_dataset_v2.csv`, `utils.py` ni otros archivos del proyecto para Posture AI. Diseñar nuestro esquema de forma independiente, citar la inspiración y obtener autorización antes de cualquier comparación o reutilización.

## Fuentes consultadas

- [Repositorio y README](https://github.com/vuhamthieu/smart-posture-assistant).
- [`src/collect_data.py`](https://github.com/vuhamthieu/smart-posture-assistant/blob/main/src/collect_data.py).
- [`src/utils.py`](https://github.com/vuhamthieu/smart-posture-assistant/blob/main/src/utils.py).
- [`src/ml_inference.py`](https://github.com/vuhamthieu/smart-posture-assistant/blob/main/src/ml_inference.py).
- [Ruta de licencia consultada](https://github.com/vuhamthieu/smart-posture-assistant/blob/main/LICENSE), no encontrada en la revisión.
