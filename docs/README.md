# Documentación técnica y académica

Esta documentación describe el código actual del repositorio. Los umbrales y
resultados posturales se presentan como heurísticos experimentales, no como
criterios clínicos.

## Documentos

1. [Arquitectura del sistema](./ARQUITECTURA_DEL_SISTEMA.md) — capas IoT,
   procesamiento, análisis, almacenamiento y diagramas Mermaid de arquitectura
   y secuencia.
2. [Heurísticas y evaluación postural](./HEURISTICAS_Y_EVALUACION_POSTURAL.md)
   — métricas, landmarks, fórmulas, umbrales, signos y estados.
3. [Interpretación de resultados](./INTERPRETACION_DE_RESULTADOS.md) — reglas
   de `PostureObservationService`, severidades, resumen y ejemplos ilustrativos.
4. [Componentes y responsabilidades](./COMPONENTES_Y_RESPONSABILIDADES.md) —
   archivos principales, configuración, endpoints del firmware y de FastAPI.
5. [Guía para sustentación](./GUIA_PARA_SUSTENTACION.md) — explicación
   académica, limitaciones, posibles mejoras futuras y preguntas frecuentes.
6. [Diseño de persistencia e IA local](./DISEÑO_PERSISTENCIA_E_IA.md) —
   auditoría del almacenamiento actual y propuesta de PostgreSQL, historial,
   pgvector, búsqueda semántica y asistente RAG local.

## Fuente de verdad

Las fórmulas se documentan a partir de
[`GeometricPostureEvaluationService`](../backend/app/services/geometric_posture_evaluation_service.py);
las observaciones, a partir de
[`PostureObservationService`](../backend/app/services/posture_observation_service.py).
La interfaz de evaluación y las rutas están en
[`backend/app/main.py`](../backend/app/main.py). Las descripciones del
firmware se basan en `src/`, `include/` y `platformio.ini`.
