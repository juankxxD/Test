# Estado actual y pendientes de Posture AI

**Actualizado:** 11 de noviembre de 2026  
**Estado general:** prototipo funcional de cámara, detección de pose y captura guiada; evaluación postural todavía no implementada.

Este documento resume lo que ya existe, lo que falta validar con el equipo físico y las fases de desarrollo pendientes. Para instrucciones de instalación y ejecución, consulta [backend/README.md](./backend/README.md). La especificación y el contexto completos están en [PostureAI_Documentacion_Maestra.md](./PostureAI_Documentacion_Maestra.md).

La comparación preliminar de datasets públicos y sus restricciones está en [INVESTIGACION_DATASETS_POSTURA.md](./INVESTIGACION_DATASETS_POSTURA.md).

## Lo que ya se tiene

### Dispositivo y firmware

- Firmware para una ESP32-S3 con cámara OV5640.
- Conexión Wi-Fi, interfaz web del dispositivo, consulta de estado y transmisión MJPEG.
- Endpoint `/capture` para obtener una imagen JPEG.
- LED RGB integrado en el pin 48 como indicador de estado.
- Compilaciones normal y de simulación. El control de estados desde el backend requiere la compilación de simulación, que habilita `POST /posture`.

### Backend e interfaz

- Backend FastAPI local con comprobación de salud y comunicación HTTP con la cámara.
- Vista web con video, estado del dispositivo y del LED, landmarks de pose, evaluaciones guardadas y controles de captura.
- Streaming MJPEG mediante OpenCV, con alternativa de snapshots si no se puede usar el stream directamente.
- MediaPipe Pose detecta y dibuja landmarks. Esto es detección corporal visual: todavía no calcula una puntuación postural ni ofrece recomendaciones.

### Evaluación de pie y captura

- Sesiones locales para una evaluación de pie con cuatro vistas en orden: frontal, izquierda, espalda y derecha.
- Capturas JPEG guardadas en disco junto con el progreso de cada sesión; es posible reanudarla, consultar las imágenes o eliminar la sesión.
- Preparación automática provisional: busca landmarks visibles de cabeza, hombros, cadera, rodillas y tobillos, comprueba el encuadre y espera tres muestras estables antes de guardar. La interfaz consulta la pose aproximadamente cada dos segundos.
- Hay captura manual. Entre vistas se solicita confirmar que la persona cambió de posición; el sistema no comprueba que la orientación sea realmente la indicada.
- El LED puede reflejar estados del flujo —por ejemplo, preparación, encuadre insuficiente, finalización o error— cuando el firmware admite el control remoto. No es una luz para iluminar a la persona.

### Pruebas registradas

- La última validación registrada reportó **18 pruebas del backend aprobadas**.
- También se registraron comprobaciones del flujo de estados del LED y del código JavaScript.
- Esto no sustituye una prueba de campo: no se ha confirmado una evaluación automática completa con las cuatro vistas en condiciones adecuadas.

## Lo que falta validar en el equipo

1. **Captura automática real:** hacer una sesión completa con iluminación y distancia adecuadas; comprobar que no capture antes de tiempo y que guarde exactamente una foto por vista.
2. **Cuatro orientaciones:** comprobar en frente, ambos perfiles y espalda la detección de cuerpo completo y la calidad de las imágenes. La confirmación de giro es manual.
3. **Criterios de encuadre:** los valores actuales de visibilidad, margen, tamaño y estabilidad son provisionales. Ajustarlos solo después de probarlos con varias condiciones y usuarios.
4. **LED físico:** verificar los colores en cada estado durante el flujo real y confirmar el comportamiento con el firmware normal y el de simulación.
5. **Estabilidad:** probar el video, reconexión Wi-Fi, capturas y liberación del stream durante sesiones prolongadas.
6. **Imagen de cámara:** investigar la tonalidad morada visible en una esquina. Está pendiente; no se ha identificado una causa ni se debe asumir que el LED sea responsable.

## Lo que aún falta desarrollar

- Definir, con fuentes y asesoría apropiadas, qué características se medirán en cada vista y qué significan los resultados. No presentar umbrales provisionales como criterios clínicos.
- Diseñar el proceso de consentimiento, recolección y etiquetado de datos; construir un dataset diverso y separar los datos por participante.
- Implementar y validar extracción de características geométricas y, solo cuando haya datos suficientes, entrenar y evaluar un clasificador.
- Crear resultados por vista, resumen e informe. Actualmente no hay clasificación postural, puntuación, diagnóstico ni recomendaciones.
- Incorporar la modalidad sentado como un protocolo separado, con criterios y datos propios.
- Definir autenticación, permisos y política de conservación antes de exponer el backend o el firmware fuera de una red de confianza. Actualmente no hay autenticación; las evaluaciones se guardan localmente.

## Siguiente orden recomendado

1. Probar una evaluación completa en un lugar bien iluminado y conservar los mensajes de preparación y errores observados.
2. Confirmar las cuatro vistas, la captura y los LEDs; corregir fallos reproducibles y revisar la estabilidad.
3. Investigar por separado el tono morado de la cámara.
4. Acordar criterios y protocolo con fuentes verificables antes de recopilar datos o producir resultados posturales.
5. Preparar un piloto con consentimiento; revisar la investigación de datasets antes de decidir si alguno puede complementar los datos propios.
6. Construir el dataset, validar el análisis y finalmente diseñar los informes.

## Límites actuales que deben quedar claros

- El sistema detecta landmarks, pero no evalúa la postura.
- La orientación se guía mediante instrucciones y confirmación del usuario; no se reconoce automáticamente.
- Las condiciones para capturar son técnicas y experimentales, no están validadas como criterios clínicos.
- Las imágenes de las evaluaciones permanecen en el almacenamiento local hasta eliminar la evaluación. No borrar sesiones o capturas existentes sin autorización.
