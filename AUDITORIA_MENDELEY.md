# Auditoría de Mendeley Data, versión 2

**Recurso:** [Posture data from people aged 10 to 69 years](https://data.mendeley.com/datasets/5tv354mhs3/2)  
**DOI:** [10.17632/5tv354mhs3.2](https://doi.org/10.17632/5tv354mhs3.2)  
**Fecha de auditoría:** 18 de noviembre de 2026

## Alcance y archivo verificado

Se consultó la ficha de la versión 2, el registro DataCite y se descargó el archivo real. La versión contiene un único archivo, `posture_data.csv` (89.579 bytes, SHA-256 `8982a93a44f6d99e3341df65a33c885fb3510ea218c6b771867197add04a0d7c`). El delimitador es punto y coma (`;`), no coma. Se analizaron las 1.149 filas.

DataCite declara acceso abierto y **CC BY 4.0**. Conservar atribución a Carlo Dindorf y colaboradores, el DOI y cualquier indicación de cambios.

## Esquema observado en v2

La tabla no contiene identificador de participante ni diccionario de datos. Los tipos siguientes se infieren de los valores del CSV; las unidades que no están codificadas en el archivo quedan pendientes de confirmar. La descripción de DataCite explica que FC, FL y KI son mediciones sagitales y que sus columnas con `%` están normalizadas respecto de la altura del tronco, pero no documenta en el archivo las unidades ni la fórmula exacta.

| Columnas | Tipo observado | Unidad o interpretación que puede sostenerse |
|---|---|---|
| `sex` | Entero categórico (`0`, `1`) | El CSV no define la correspondencia de los códigos. No convertirlos a categorías sin verificar con los autores. |
| `age` | Entero | La ficha lo expresa en años, pero el rango real del CSV no coincide con el rango declarado. |
| `height`, `weight` | Entero | Antropometría; la unidad no aparece en el CSV v2. |
| `BMI` | Decimal | Índice de masa corporal; no se declara unidad en el CSV. |
| `distC7S1` | Entero | Medida de distancia asociada a C7–S1; unidad no documentada en el archivo. |
| `cerv`, `thorac`, `lumb` | Decimal, con valores negativos y positivos | Parámetros sagitales; el CSV no especifica unidad, convención de signo ni definición operacional. |
| `KI`, `FC`, `FL` | Decimal | Índice de cifosis y flechas cervical/lumbar descritos por la ficha; unidad no especificada en el CSV. |
| `KI%`, `FC%`, `FL%` | Decimal | Valores normalizados con `%` en el nombre; la ficha indica normalización respecto de la altura del tronco. |
| `hyperkyphosis`, `hyperlordosis` | Entero binario (`0`, `1`) | Etiquetas originales de presencia/ausencia según el nombre de la variable; el CSV no incluye la rúbrica ni el significado formal de cada código. |
| `re_hyperkyphosis`, `re_hyperlordosis` | Entero binario (`0`, `1`) | Etiquetas revisadas/corregidas según la ficha. La regla de decisión detallada no está incluida en el archivo. |

El artículo asociado describe la versión 1 y usa `gender`; v2 usa `sex`. Por ello no se transfieren automáticamente al archivo v2 las unidades, la definición de columnas ni el significado de códigos descritos para v1.

## Calidad y distribuciones

- **Filas y columnas:** 1.149 × 19.
- **Valores faltantes:** ninguno en las 19 columnas.
- **Filas exactamente duplicadas:** 0.
- **`sex`:** código `0`: 458; código `1`: 691. La correspondencia no está documentada en el CSV.
- **Edad:** mínimo 8, mediana 33 y máximo 89 años; 241 registros son menores de 18.
- **Rango fuera de lo declarado por la ficha y el título:** 7 edades menores de 10 y 3 mayores de 69; 1.139 están entre 10 y 69 inclusive. Esta discrepancia debe notificarse/consultarse con los autores antes de fijar criterios de inclusión o publicar resultados.

Rangos numéricos observados (no son límites clínicos ni validaciones de plausibilidad):

| Variable | Mínimo | Mediana | Máximo |
|---|---:|---:|---:|
| `height` | 134 | 174 | 199 |
| `weight` | 11 | 73 | 140 |
| `BMI` | 4,30 | 23,86 | 48,44 |
| `distC7S1` | 165 | 510 | 692 |
| `cerv` | -42,7 | 49,5 | 149,9 |
| `thorac` | -77,7 | -14,6 | 55,5 |
| `lumb` | -26,1 | 23,7 | 85,5 |
| `KI` | 14,2 | 51,2 | 113,5 |
| `FC` | 2,1 | 63,9 | 183,6 |
| `FL` | 0,3 | 39,2 | 100,5 |
| `KI%` | 2,68 | 10,24 | 22,86 |
| `FC%` | 0,43 | 12,74 | 32,21 |
| `FL%` | 0,06 | 7,73 | 19,61 |

Los valores extremos de edad, peso y BMI son señales para revisión de procedencia/calidad, no evidencia suficiente para corregir o excluir filas. No se identificó un ID que permita rastrear esos registros a participantes.

## Etiquetas originales frente a revisadas

| Par de columnas | Original `0` | Original `1` | Sin cambio `0→0` | Sin cambio `1→1` | Cambios `0→1` | Cambios `1→0` | Total cambiado |
|---|---:|---:|---:|---:|---:|---:|---:|
| `hyperkyphosis` → `re_hyperkyphosis` | 729 | 420 | 671 | 366 | 58 | 54 | 112 (9,75 %) |
| `hyperlordosis` → `re_hyperlordosis` | 738 | 411 | 683 | 368 | 55 | 43 | 98 (8,53 %) |

La presencia de dos versiones de etiquetas y un número apreciable de cambios hace necesario conservar ambas columnas y registrar cuál se usa en cada análisis. No son equivalentes ni deben fusionarse silenciosamente. La ficha atribuye las etiquetas a evaluación experta, comprobaciones algorítmicas y reevaluación experta de casos críticos; el CSV no identifica evaluadores ni documenta la rúbrica por fila.

## Utilidad y límites para Posture AI

- **Aprovechable:** referencia metodológica para estudiar mediciones y etiquetas sagitales, especialmente junto con el artículo y una revisión calificada de la definición de cada variable.
- **No es un dataset de imágenes:** no contiene RGB, las cuatro vistas del proyecto ni landmarks de MediaPipe. No permite entrenar directamente el pipeline de cámara.
- **No permite división por participante:** no tiene ID de sujeto; no se puede hacer una separación de entrenamiento/prueba agrupada ni afirmar generalización individual.
- **No es un estándar clínico:** el artículo indica que se trata de datos de referencia de voluntarios sin síntomas y no de una muestra representativa. No convertir estos valores o etiquetas en diagnóstico o umbrales de Posture AI.
- **Menores:** el rango declarado incluye menores y el CSV real contiene 241 menores de 18. Cualquier análisis debe respetar el alcance de la licencia, la privacidad y las consideraciones éticas aplicables.
- **Próxima comprobación:** solicitar/aclarar con autores las unidades, los códigos `sex`, las diferencias de edad y la documentación de v2 antes de tratar las columnas como variables de entrenamiento.

## Referencias

- Dindorf, C., Ludwig, O. y Fröhlich, M. *Three-dimensional, clinically rated posture data from people aged 10 to 69 years*. Data in Brief, 55 (2024), 110718. [Artículo](https://doi.org/10.1016/j.dib.2024.110718).
- Dindorf, C. et al. *Posture data from people aged 10 to 69 years*, versión 2. Mendeley Data. [DOI 10.17632/5tv354mhs3.2](https://doi.org/10.17632/5tv354mhs3.2). Licencia CC BY 4.0.
- Registro de licencia: [DataCite](https://api.datacite.org/dois/10.17632/5tv354mhs3.2).
