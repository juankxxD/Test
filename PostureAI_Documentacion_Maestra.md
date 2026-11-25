# Posture AI

## Documento maestro del proyecto

**Versión:** 1.0\
**Fecha de actualización:** 11 de noviembre de 2026\
**Estado:** Prototipo de captura y streaming funcional; análisis
postural con IA pendiente.

Para consultar un resumen del estado implementado, las validaciones pendientes
y los siguientes pasos, véase [Estado actual y pendientes](./ESTADO_ACTUAL_Y_PENDIENTES.md).

------------------------------------------------------------------------

## 1. Resumen del proyecto

**Posture AI** es un sistema de evaluación postural asistido por visión
artificial. Utiliza una cámara OV5640 integrada en una placa ESP32-S3
para capturar imágenes de una persona desde cuatro vistas ---frontal,
lateral izquierda, posterior y lateral derecha--- y analizarlas mediante
un backend en Python.

El objetivo principal es evaluar la postura corporal de una persona **de
pie**. La arquitectura también debe permitir incorporar evaluaciones
**sentado** en una etapa posterior.

El sistema debe guiar al usuario durante la captura, comprobar que el
cuerpo esté correctamente encuadrado, procesar las imágenes, extraer
puntos corporales y características geométricas, y generar un informe
con observaciones posturales y recomendaciones.

> Posture AI es un prototipo académico de apoyo y orientación. No es un
> dispositivo médico, no diagnostica enfermedades y no debe presentar
> sus resultados como diagnósticos clínicos.

------------------------------------------------------------------------

## 2. Objetivos

### 2.1 Objetivo general

Desarrollar un sistema IoT con visión artificial capaz de capturar y
analizar la alineación corporal desde diferentes perspectivas para
ofrecer una evaluación postural orientativa.

### 2.2 Objetivos específicos

1.  Capturar imágenes mediante una ESP32-S3 con cámara OV5640.
2.  Transmitir video en directo a través de Wi-Fi.
3.  Guiar al usuario para obtener cuatro vistas corporales consistentes.
4.  Detectar puntos anatómicos visibles mediante un modelo de estimación
    de pose preentrenado.
5.  Calcular características como ángulos, distancias relativas y
    simetrías visibles.
6.  Construir un dataset propio de características posturales
    etiquetadas.
7.  Entrenar y comparar clasificadores tradicionales, por ejemplo Random
    Forest y XGBoost.
8.  Mostrar resultados y recomendaciones en una interfaz.
9.  Comunicar el estado de la evaluación al ESP32 para controlar el LED
    RGB.

------------------------------------------------------------------------

## 3. Alcance funcional

### 3.1 Modalidad principal: evaluación de pie

La evaluación principal será de una persona de pie, procurando una
postura natural, relajada y reproducible.

Se capturarán cuatro vistas:

  -----------------------------------------------------------------------
  Orden                   Vista                   Aspectos visibles que
                                                  pueden estudiarse
  ----------------------- ----------------------- -----------------------
  1                       Frente                  Simetría aparente de
                                                  hombros y pelvis,
                                                  inclinación lateral
                                                  visible y alineación de
                                                  extremidades

  2                       Lateral izquierda       Posición relativa de
                                                  cabeza, hombros,
                                                  cadera, rodilla y
                                                  tobillo

  3                       Atrás                   Simetría aparente de
                                                  hombros y pelvis y
                                                  alineación posterior
                                                  visible

  4                       Lateral derecha         Comparación con la
                                                  vista lateral izquierda
  -----------------------------------------------------------------------

Las cuatro vistas son complementarias. Una única fotografía no permite
observar adecuadamente todas las características.

### 3.2 Modalidad secundaria: evaluación sentado

La arquitectura debe quedar preparada para incorporar una modalidad
sentado. Esta requerirá criterios y datos específicos: no se deben
aplicar automáticamente los mismos umbrales ni el mismo clasificador de
la evaluación de pie.

### 3.3 Flujo de una evaluación

1.  El usuario inicia una evaluación.
2.  Selecciona modalidad: de pie o sentado.
3.  El sistema verifica que haya una persona visible.
4.  La interfaz indica cómo ubicarse y ajusta la guía de encuadre.
5.  El usuario adopta la orientación solicitada.
6.  El sistema verifica calidad y encuadre.
7.  Se captura la imagen de esa vista.
8.  Se repite el proceso para las cuatro vistas.
9.  El backend analiza las imágenes.
10. Se genera un resultado por vista y un resumen general.
11. La interfaz presenta observaciones y recomendaciones orientativas.

La evaluación no debe continuar si falta una vista obligatoria o si la
imagen no permite detectar suficientemente el cuerpo.

------------------------------------------------------------------------

## 4. Arquitectura propuesta

``` text
┌──────────────────────────────────────┐
│        ESP32-S3 + OV5640              │
│  Captura de imágenes y video MJPEG    │
│  Wi-Fi + LED RGB integrado            │
└──────────────────┬───────────────────┘
                   │ Wi-Fi / HTTP
                   ▼
┌──────────────────────────────────────┐
│         Backend Python                │
│         FastAPI + OpenCV               │
│  Recepción de imágenes y sesiones      │
│  Validación de captura                 │
└──────────────────┬───────────────────┘
                   ▼
┌──────────────────────────────────────┐
│        MediaPipe Pose                  │
│  Detección de landmarks corporales     │
│  Coordenadas y visibilidad             │
└──────────────────┬───────────────────┘
                   ▼
┌──────────────────────────────────────┐
│      Extracción de características     │
│  Ángulos, distancias, simetría          │
│  Características por cada vista         │
└──────────────────┬───────────────────┘
                   ▼
┌──────────────────────────────────────┐
│       Evaluación postural              │
│  Reglas geométricas + clasificador     │
│  Random Forest / XGBoost                │
└──────────────────┬───────────────────┘
                   ▼
┌──────────────────────────────────────┐
│       Resultados e interfaz            │
│  Informe por vista y resumen           │
│  Mensajes y estado del LED             │
└──────────────────────────────────────┘
```

### Responsabilidad de cada componente

  Componente           Responsabilidad
  -------------------- -------------------------------------------------
  ESP32-S3             Control de cámara, Wi-Fi, streaming y LED
  OV5640               Captura de imágenes
  FastAPI              API y gestión de sesiones de evaluación
  OpenCV               Lectura, validación y procesamiento de imágenes
  MediaPipe Pose       Estimación de puntos corporales
  NumPy                Operaciones geométricas y cálculos
  scikit-learn         Entrenamiento y evaluación de clasificadores
  XGBoost (opcional)   Clasificador alternativo para comparación
  CSV / SQLite         Almacenamiento inicial de datos y evaluaciones

------------------------------------------------------------------------

## 5. Hardware

### 5.1 Placa y cámara

-   Placa: ESP32-S3-WROOM.
-   Cámara: OV5640 integrada en la placa.
-   Resolución de captura comprobada: 640 × 480.
-   PSRAM detectada: 8 MB.
-   Frecuencia de CPU indicada por PlatformIO: 240 MHz.
-   LED RGB integrado: GPIO 48, tipo NeoPixel.

La cámara está integrada en la placa; no es un módulo independiente que
deba presupuestarse por separado.

### 5.2 Pines de cámara

  Señal     GPIO
  ------- ------
  PWDN        -1
  RESET       -1
  XCLK        15
  SIOD         4
  SIOC         5
  Y2          11
  Y3           9
  Y4           8
  Y5          10
  Y6          12
  Y7          18
  Y8          17
  Y9          16
  VSYNC        6
  HREF         7
  PCLK        13

Estos pines corresponden al mapeo proporcionado y probado para la placa
utilizada. No deben cambiarse sin verificar el hardware.

### 5.3 LED RGB

El LED integrado funciona mediante:

``` cpp
neopixelWrite(48, red, green, blue);
```

La API fue probada directamente en la placa.

Estados de color previstos:

  -----------------------------------------------------------------------
  Estado                              Uso
  ----------------------------------- -----------------------------------
  Inicializando / esperando           Indica que el sistema está listo o
                                      esperando evaluación

  Correcto                            Evaluación dentro de los criterios
                                      definidos

  Advertencia                         Se detecta una desviación leve o se
                                      requiere ajuste

  Incorrecto                          Se detecta una desviación que
                                      requiere atención

  Demasiado cerca                     El usuario está fuera de la
                                      distancia de captura prevista

  Demasiado lejos                     El usuario está fuera del encuadre
                                      o distancia prevista

  Sin persona                         No se detecta una persona
  -----------------------------------------------------------------------

Los colores exactos deben mantenerse consistentes entre firmware e
interfaz. El color por sí solo no sustituye el mensaje textual.

------------------------------------------------------------------------

## 6. Firmware actual del ESP32

### 6.1 Entorno de desarrollo

-   PlatformIO.
-   Framework Arduino.
-   Plataforma Espressif32: 7.1.3.
-   Entorno de placa: `esp32-s3-devkitm-1`.
-   Monitor serial: 115200 baudios.
-   Proyecto trabajado desde PlatformIO en Windows.

### 6.2 Estado del firmware

El firmware está separado en módulos para cámara, Wi-Fi, LED, estado e
HTTP. La compilación de PlatformIO debe verificarse después de cada
cambio; el funcionamiento físico de cámara, Wi-Fi, mDNS y LED requiere
validación en la placa.

Rutas disponibles:

| Método | Ruta | Propósito |
|---|---|---|
| `GET` | `/` | Interfaz web y video en vivo |
| `GET` | `/posture` | Consultar estado operativo y resultado |
| `GET` | `/status` | Consultar dispositivo y estado de cámara |
| `GET` | `/capture` | Capturar una imagen JPEG |
| `GET` | `:81/stream` | Stream de video MJPEG |
| `POST` | `/posture` | Simular estado; solo en el entorno de compilación de simulación |

La simulación está desactivada en el entorno normal. Para activarla se
debe compilar explícitamente el entorno `esp32-s3-devkitm-1-simulation`.
El endpoint `GET /posture` no modifica el estado.
En el perfil de simulación, `POST /posture` acepta exactamente uno de
estos campos: `{"state":"too_far"}` para un estado operativo o
`{"result":"acceptable"}` para un resultado.

### 6.3 Conexión de red

El firmware anuncia `posture-ai.local` mediante mDNS cuando la conexión
está disponible. Si el cliente no resuelve mDNS, consulta la IP actual
en el monitor serial; no uses una dirección DHCP fija en documentación o
código.

Las credenciales se configuran localmente en `include/secrets.h`, que no
debe versionarse. Copia `include/secrets.example.h` como `secrets.h` y
configura allí los valores locales. La plantilla no contiene credenciales
reales.

El servidor HTTP aún no tiene autenticación. No lo expongas a Internet ni
a redes no confiables; el perfil de simulación está destinado únicamente
a pruebas en una red de confianza.

### 6.4 Estados de firmware

Los estados operativos y los resultados posturales se representan por
separado. Los estados operativos incluyen `initializing`, `waiting`,
`no_person`, `too_close`, `too_far`, `wrong_orientation`,
`poor_quality`, `capturing`, `processing`, `completed` y `error`. Los
resultados son `acceptable`, `mild_deviation`, `marked_deviation` y
`uncertain`.

El firmware todavía no detecta posturas ni se comunica con un modelo de
IA. Los resultados son estados de interfaz y no una evaluación
automática.

### 6.5 Validación pendiente en hardware

La compilación por sí sola no comprueba el sensor conectado, el
comportamiento del LED, la reconexión Wi-Fi, la resolución mDNS ni la
calidad del stream. Ejecuta las pruebas de hardware antes de considerar
verificado el prototipo.

------------------------------------------------------------------------

## 7. Captura de las cuatro vistas

### 7.1 Protocolo de captura

La persona debe girar frente a la cámara para producir las siguientes
imágenes:

1.  Frontal.
2.  Lateral izquierda.
3.  Posterior.
4.  Lateral derecha.

Se recomienda utilizar una marca en el suelo para mantener la posición
de los pies y una distancia de cámara constante.

### 7.2 Condiciones de calidad

Antes de guardar cada imagen, el sistema debería comprobar:

-   Cuerpo completo dentro del encuadre.
-   Cabeza y pies visibles.
-   Persona suficientemente centrada.
-   Orientación compatible con la vista solicitada.
-   Iluminación adecuada.
-   Nitidez suficiente.
-   Landmarks principales detectados con visibilidad suficiente.
-   Ausencia de obstáculos que oculten partes importantes del cuerpo.

Si una condición falla, la interfaz debe pedir al usuario corregirla y
repetir la captura.

### 7.3 Una cámara, cuatro orientaciones

Se utilizará una sola cámara OV5640. La persona cambia de orientación
entre capturas. No se requieren cuatro cámaras.

La cámara debe permanecer fija durante toda la evaluación. Si se mueve o
cambia su altura, las comparaciones entre vistas pueden perder
consistencia.

### 7.4 Limitaciones de la captura 2D

MediaPipe Pose estima landmarks a partir de imágenes. La información
obtenida depende de la perspectiva, la oclusión, la ropa, la iluminación
y la calidad de la imagen.

Las cuatro vistas mejoran la observación, pero no convierten el sistema
en un análisis tridimensional clínico. No permiten observar directamente
vértebras, discos, estructuras internas ni diagnosticar patologías.

------------------------------------------------------------------------

## 8. Visión artificial y extracción de características

### 8.1 MediaPipe Pose

Se propone comenzar con MediaPipe Pose Landmarker, que estima puntos
corporales a partir de imágenes o video.

El primer objetivo será visualizar los landmarks sobre el video y
comprobar su estabilidad en las cuatro orientaciones.

No es necesario entrenar desde cero un detector de articulaciones. Se
aprovechará el modelo preentrenado y se desarrollará un clasificador
propio para la evaluación orientativa.

### 8.2 Características posibles

Las características dependerán de la vista y de la calidad de los
landmarks.

**Vista frontal y posterior:**

-   Diferencia de altura entre hombros.
-   Diferencia de altura entre puntos de cadera.
-   Inclinación de la línea de hombros.
-   Inclinación de la línea de pelvis.
-   Alineación aparente de rodillas y tobillos.
-   Distancias relativas entre puntos corporales.

**Vistas laterales:**

-   Posición relativa de oreja, hombro, cadera, rodilla y tobillo.
-   Inclinación aparente del tronco.
-   Posición adelantada o retrasada de la cabeza respecto al torso.
-   Ángulos relativos entre segmentos corporales.

Las coordenadas deben normalizarse respecto a dimensiones corporales o
referencias de la propia imagen cuando corresponda. No conviene usar
píxeles absolutos como característica general, porque dependen de la
distancia a la cámara y del tamaño de la persona en el encuadre.

### 8.3 Reglas geométricas y modelo aprendido

La primera versión puede combinar:

1.  Validaciones geométricas transparentes.
2.  Clasificación supervisada con un modelo tradicional.
3.  Reglas de calidad que impidan emitir una evaluación cuando los datos
    no sean confiables.

Los umbrales no deben inventarse ni presentarse como estándares
clínicos. Deben definirse a partir de bibliografía técnica pertinente,
asesoría académica y validación con datos.

------------------------------------------------------------------------

## 9. Dataset propio

### 9.1 Estrategia

Se propone construir un dataset propio de **características extraídas de
los landmarks**, en lugar de depender exclusivamente de fotografías
descargadas de internet.

Cada registro corresponderá a una captura, una vista y una persona. Se
deberán conservar las etiquetas y los metadatos necesarios para
interpretar el registro.

### 9.2 Campos sugeridos

  Campo                 Descripción
  --------------------- ------------------------------------------
  `session_id`          Identificador de la evaluación
  `participant_id`      Identificador seudónimo del participante
  `posture_mode`        `standing` o `sitting`
  `view`                `front`, `left`, `back` o `right`
  `landmarks`           Coordenadas y visibilidad de los puntos
  `features`            Ángulos, distancias y medidas derivadas
  `label`               Etiqueta supervisada
  `capture_quality`     Resultado de validación de calidad
  `annotation_source`   Método o persona que asignó la etiqueta
  `created_at`          Fecha de captura

Para una implementación inicial, los landmarks y las características
pueden guardarse como columnas individuales en CSV o como JSON asociado
a cada registro.

### 9.3 Etiquetado

Las etiquetas iniciales podrían ser:

-   `acceptable`: dentro de los criterios definidos para la evaluación.
-   `mild_deviation`: desviación leve según los criterios adoptados.
-   `marked_deviation`: desviación más marcada según los criterios
    adoptados.
-   `uncertain`: no hay evidencia suficiente para clasificar.

Estas etiquetas deben definirse mediante un protocolo documentado. No
deben asignarse automáticamente solo porque una persona parezca tener
una postura incorrecta.

### 9.4 Diversidad y calidad del dataset

El conjunto de datos debería incluir:

-   Participantes diferentes.
-   Variaciones razonables de estatura y proporciones corporales.
-   Diferentes prendas y condiciones de iluminación.
-   Capturas repetidas para comprobar estabilidad.
-   Ejemplos de cada vista.
-   Ejemplos con calidad insuficiente para entrenar el rechazo de
    capturas no válidas.

Las fotografías de participantes requieren consentimiento informado y
medidas de protección de datos. Se debe evitar guardar imágenes
identificables cuando no sean necesarias. Los identificadores del
dataset deben ser seudónimos.

### 9.5 División de datos

La separación de entrenamiento, validación y prueba debe hacerse por
participante, no solamente por fotografía. Así se evita que imágenes de
la misma persona aparezcan en entrenamiento y prueba, inflando
artificialmente los resultados.

------------------------------------------------------------------------

## 10. Entrenamiento y evaluación del clasificador

### 10.1 Modelos candidatos

-   Random Forest: primera opción por simplicidad, interpretabilidad
    relativa y buen desempeño en datos tabulares.
-   XGBoost: alternativa para comparar rendimiento.
-   Reglas geométricas: línea base para comparar contra el aprendizaje
    supervisado.

No se debe asumir de antemano que un modelo será mejor. La selección
debe basarse en resultados medidos.

### 10.2 Métricas

Se recomienda reportar:

-   Accuracy.
-   Precision.
-   Recall.
-   F1-score.
-   Matriz de confusión.
-   Métricas por clase.
-   Resultados separados por vista y modalidad.

Si el dataset está desbalanceado, no se debe usar accuracy como única
medida.

### 10.3 Salida del modelo

El modelo debe devolver, como mínimo:

-   Clase estimada.
-   Confianza o puntuación, si el modelo permite interpretarla.
-   Vista evaluada.
-   Características relevantes.
-   Indicador de datos insuficientes o resultado incierto.

Una confianza alta del clasificador no equivale a certeza clínica.

------------------------------------------------------------------------

## 11. API del backend

El backend inicial está en `backend/`. Sus rutas actuales son:

| Método | Ruta | Propósito |
|---|---|---|
| `GET` | `/` | Vista web del video y estado de cámara |
| `GET` | `/api/health` | Disponibilidad del backend |
| `GET` | `/api/camera/status` | Consultar el estado de la ESP32 |
| `POST` | `/api/camera/state` | Actualizar el estado operativo y el LED RGB |
| `GET` | `/api/camera/capture` | Obtener un snapshot JPEG |
| `GET` | `/api/camera/pose` | Detectar landmarks corporales en un snapshot |
| `GET` | `/api/camera/stream` | Transmitir fotogramas MJPEG |
| `POST` | `/api/evaluations` | Crear una evaluación de pie |
| `GET` | `/api/evaluations` | Listar evaluaciones guardadas |
| `GET` | `/api/evaluations/{id}` | Consultar el progreso de una evaluación |
| `POST` | `/api/evaluations/{id}/captures/{view}` | Capturar la siguiente vista |
| `GET` | `/api/evaluations/{id}/captures/{view}` | Consultar una captura guardada |
| `DELETE` | `/api/evaluations/{id}` | Eliminar una evaluación y sus capturas |

El backend lee el stream de la ESP32 con OpenCV. Si el puerto de video
está ocupado o no disponible, utiliza snapshots JPEG periódicos. Las
imágenes del video y de la detección en vivo se procesan en memoria.
MediaPipe devuelve landmarks para la vista previa, sin clasificar la
postura ni dar consejos.
El protocolo de pie guía las vistas `front`, `left`, `back` y `right` en
orden y guarda los JPEG localmente en `backend/data/evaluations/`. Se pueden
reanudar o eliminar desde la interfaz. El backend verifica que se vea el cuerpo y que permanezca estable para
capturar automáticamente, pero no valida la orientación solicitada ni evalúa
la postura. Los umbrales provisionales requieren pruebas de campo.
Sentado continúa siendo una modalidad futura.

### 11.1 Comunicación con el ESP32

El ESP32 expone un stream MJPEG en el puerto 81 y una interfaz en el
puerto 80. Para obtener una imagen aislada, el backend solicita
`GET /capture`, que responde con `image/jpeg`.

Para la captura de evaluación, el backend asocia cada imagen con una sesión
y una vista concreta, valida el orden y guarda el JPEG localmente.

No se debe enviar todo el video al clasificador si el flujo de trabajo
requiere únicamente cuatro fotografías por evaluación. El video en
directo puede servir para guiar y validar el posicionamiento.

------------------------------------------------------------------------

## 12. Interfaz de usuario

Actualmente hay una interfaz del dispositivo y una interfaz del backend.
La página de la ESP32 muestra el video y el estado del firmware; sus
controles de simulación aparecen únicamente con
`esp32-s3-devkitm-1-simulation`. La página del backend muestra el video,
el estado del LED y los landmarks, y permite iniciar, reanudar y eliminar
evaluaciones de pie, además de capturar automáticamente o de forma manual.

La interfaz todavía no muestra análisis postural, informes ni
recomendaciones. Tampoco ofrece selección de modalidad sentado.

------------------------------------------------------------------------

## 13. Estados del sistema

Conviene separar los estados de captura de los resultados de evaluación.

### 13.1 Estados operativos

-   `initializing`: inicializando hardware y servicios.
-   `waiting`: esperando que comience una evaluación.
-   `no_person`: no se detecta una persona.
-   `too_close`: la persona está demasiado cerca.
-   `too_far`: la persona está demasiado lejos.
-   `wrong_orientation`: la orientación no corresponde a la vista
    solicitada.
-   `poor_quality`: la captura no cumple las condiciones mínimas.
-   `capturing`: guardando una vista.
-   `processing`: analizando las imágenes.
-   `completed`: evaluación finalizada.
-   `error`: ocurrió un error.

### 13.2 Resultados posturales

-   `acceptable`
-   `mild_deviation`
-   `marked_deviation`
-   `uncertain`

Los estados operativos no deben confundirse con las clases posturales.
Por ejemplo, `no_person` no es una postura incorrecta: significa que no
hay datos suficientes para evaluar.

------------------------------------------------------------------------

## 14. Seguridad, privacidad y limitaciones

-   No incluir contraseñas Wi-Fi ni secretos en el repositorio.
-   Guardar credenciales en archivos locales excluidos de Git, por
    ejemplo `secrets.h` y `.env`.
-   Cambiar cualquier contraseña que se haya expuesto previamente en
    código o conversaciones.
-   No publicar imágenes de participantes sin autorización.
-   Usar identificadores seudónimos.
-   Definir cuánto tiempo se conservan las imágenes y quién puede
    acceder a ellas.
-   Proteger los endpoints antes de permitir que otros dispositivos
    cambien estados o envíen capturas.
-   No presentar las evaluaciones como diagnósticos médicos.
-   Informar al usuario cuando la calidad de una imagen sea
    insuficiente.
-   Registrar versiones del dataset, del modelo y de los criterios
    utilizados.

------------------------------------------------------------------------

## 15. Estado actual del desarrollo

  -----------------------------------------------------------------------
  Área                    Estado                  Observaciones
  ----------------------- ----------------------- -----------------------
  Hardware ESP32-S3       Completado para         Placa detectada y
                          prototipo               firmware cargado

  Cámara OV5640           Completado para         PID `0x5640`, captura
                          prototipo               funcional

  Wi-Fi                   Completado para         Conexión confirmada
                          prototipo               

  Servidor web            Completado para         Puerto 80
                          prototipo               

  Streaming MJPEG         Completado para         Puerto 81
                          prototipo               

  Interfaz web básica     Completado para         Video y botones de
                          prototipo               estados

  LED RGB                 Completado para         Responde a estados
                          prototipo               simulados

  Captura guiada de       Implementación          Flujo de cuatro vistas;
  cuatro vistas           inicial disponible      falta prueba de campo

  Backend FastAPI         Implementación          API de cámara y pose
                          inicial disponible      conectada a la ESP32

  Integración OpenCV      Implementación          Stream y snapshots
                          inicial disponible      probados desde backend

  MediaPipe Pose          Implementación          Landmarks dibujados;
                          inicial disponible      validar encuadre y vistas

  Extracción de           Pendiente               Definir fórmulas y
  características                                 criterios

  Dataset propio          Pendiente               Recolectar y etiquetar
                                                  datos

  Entrenamiento del       Pendiente               Comparar modelos
  clasificador                                    

  Informe postural        Pendiente               Definir formato y
                                                  contenido

  Integración de estados Implementación          El backend actualiza los
  ESP32-backend           inicial disponible      estados; requiere perfil
                                                  de simulación y prueba
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## 16. Plan de trabajo recomendado

### Fase 1 --- Hardware y streaming

**Estado: completada para el prototipo.**

-   [x] Inicializar cámara OV5640.
-   [x] Conectar ESP32 a Wi-Fi.
-   [x] Servir página web.
-   [x] Transmitir video MJPEG.
-   [x] Controlar LED RGB.
-   [x] Simular estados desde la interfaz.

### Fase 2 --- Backend y recepción de video

**Estado: implementación inicial disponible; requiere validación durante su ejecución.**

-   [x] Crear API FastAPI con comprobación de disponibilidad.
-   [x] Configurar dependencias y variables de entorno.
-   [x] Consultar el estado y obtener snapshots JPEG desde la ESP32.
-   [x] Leer el stream MJPEG con OpenCV y mostrarlo en una página web del backend.
-   [x] Añadir pruebas de rutas, errores y liberación del stream.
-   [x] Conectar el backend a la placa y verificar estado, snapshot y recepción de fotogramas.
-   [ ] Verificar la estabilidad del video durante una sesión prolongada.

### Fase 3 --- Detección corporal

**Estado: implementación inicial disponible; requiere validación con las cuatro vistas.**

-   [x] Integrar MediaPipe Pose Landmarker.
-   [x] Dibujar landmarks sobre la vista previa.
-   [x] Añadir comprobación técnica provisional de cuerpo completo y estabilidad.
-   [ ] Verificar detección de cuerpo completo en un entorno adecuado.
-   [ ] Evaluar las cuatro orientaciones.
-   [ ] Definir umbrales de visibilidad y calidad.

### Fase 4 --- Protocolo de captura

**Estado: flujo inicial y captura automática implementados; faltan pruebas de campo.**

-   [x] Crear y reanudar sesiones de evaluación.
-   [x] Guiar las vistas frontal, lateral izquierda, posterior y lateral derecha.
-   [x] Capturar automáticamente al detectar encuadre completo y estabilidad.
-   [x] Pedir confirmación al usuario al cambiar a la siguiente vista.
-   [x] Conservar alternativa de captura manual.
-   [x] Verificar formato JPEG y guardar cada captura en orden.
-   [x] Completar el flujo de evaluación de pie.
-   [x] Listar y eliminar sesiones con sus imágenes.
-   [ ] Validar encuadre, orientación y calidad en condiciones adecuadas.

### Fase 5 --- Dataset y criterios

**Estado: pendiente.**

-   [ ] Investigar bibliografía y criterios de evaluación postural.
-   [ ] Definir características por vista.
-   [ ] Definir etiquetas y protocolo de anotación.
-   [ ] Obtener consentimiento de participantes.
-   [ ] Recolectar ejemplos diversos.
-   [ ] Guardar características y metadatos.
-   [ ] Separar datos por participante.

### Fase 6 --- Modelo de clasificación

**Estado: pendiente.**

-   [ ] Crear línea base con reglas geométricas.
-   [ ] Entrenar Random Forest.
-   [ ] Comparar con XGBoost.
-   [ ] Medir métricas por clase y vista.
-   [ ] Analizar falsos positivos y falsos negativos.
-   [ ] Guardar versión del modelo y sus parámetros.

### Fase 7 --- Integración y reporte

**Estado: pendiente.**

-   [ ] Enviar resultados del backend a la interfaz.
-   [x] Actualizar estados operativos de captura automáticamente.
-   [x] Controlar el LED según detección, captura y estado de sesión.
-   [ ] Crear informe por vista.
-   [ ] Crear resumen general.
-   [ ] Probar el flujo completo con diferentes participantes.

### Fase 8 --- Modalidad sentado y mejoras

**Estado: futura ampliación.**

-   [ ] Definir criterios específicos para postura sentado.
-   [ ] Diseñar protocolo de captura sentado.
-   [ ] Recolectar dataset específico.
-   [ ] Entrenar y validar modelo para esa modalidad.
-   [ ] Integrar ambas modalidades sin mezclar criterios incompatibles.

------------------------------------------------------------------------

## 17. Estructura de carpetas propuesta

``` text
PostureAI/
├── firmware/
│   └── esp32-camera/
│       ├── platformio.ini
│       ├── src/
│       │   └── main.cpp
│       └── include/
│           └── secrets.h
│
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── api/
│   │   ├── services/
│   │   │   ├── camera_service.py
│   │   │   ├── pose_service.py
│   │   │   ├── feature_service.py
│   │   │   └── evaluation_service.py
│   │   ├── models/
│   │   ├── schemas/
│   │   └── storage/
│   ├── tests/
│   ├── requirements.txt
│   └── .env
│
├── dataset/
│   ├── raw/
│   ├── processed/
│   ├── annotations/
│   └── README.md
│
├── training/
│   ├── notebooks/
│   ├── train.py
│   ├── evaluate.py
│   └── models/
│
├── docs/
│   ├── architecture.md
│   ├── capture-protocol.md
│   └── dataset-protocol.md
│
└── README.md
```

Esta estructura es una propuesta; puede ajustarse al repositorio real
cuando se cree el backend.

------------------------------------------------------------------------

## 18. Repositorios y documentación de referencia

Los siguientes recursos son puntos de partida para estudiar e
implementar el proyecto. Deben revisarse sus licencias, dependencias,
mantenimiento y compatibilidad antes de reutilizar código o datos.

-   **MediaPipe Pose Landmarker:** documentación oficial de Google AI
    Edge.\
    https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker

-   **OpenCV:** documentación oficial para procesamiento de imágenes y
    video.\
    https://docs.opencv.org/

-   **FastAPI:** documentación oficial para construir la API en Python.\
    https://fastapi.tiangolo.com/

-   **scikit-learn:** documentación para Random Forest, validación y
    métricas.\
    https://scikit-learn.org/stable/

-   **XGBoost:** documentación del clasificador alternativo.\
    https://xgboost.readthedocs.io/

-   **ESP32 Camera:** repositorio oficial de Espressif para referencia
    de cámara.\
    https://github.com/espressif/esp32-camera

-   **Proyecto de referencia de reconocimiento postural:**\
    https://github.com/

Los repositorios de terceros deben tratarse como referencias de
implementación, no como validación científica de sus resultados.

------------------------------------------------------------------------

## 19. Próximo paso inmediato

La Fase 4 ya permite crear/reanudar evaluaciones y guardar localmente las
cuatro vistas. La preparación automática comprueba de forma provisional la
visibilidad, el encuadre y la estabilidad, pero no valida la orientación ni
evalúa la postura. Cuando haya un lugar adecuado, probar el flujo completo,
las cuatro vistas y la estabilidad del stream. Los criterios y cualquier
análisis postural deben definirse con fuentes verificables antes de entrenar
un clasificador. Véase [Estado actual y pendientes](./ESTADO_ACTUAL_Y_PENDIENTES.md).

------------------------------------------------------------------------

## 20. Decisiones de diseño que deben mantenerse

1.  La evaluación principal será de pie.
2.  Se capturarán cuatro vistas: frente, izquierda, atrás y derecha.
3.  La cámara permanecerá fija y la persona cambiará de orientación.
4.  Se utilizará MediaPipe como detector corporal preentrenado.
5.  El modelo propio clasificará características posturales; no se
    entrenará desde cero un detector de articulaciones.
6.  La modalidad sentado se incorporará como una modalidad diferenciada.
7.  Los estados de encuadre y captura se separarán de las clases
    posturales.
8.  El sistema debe poder abstenerse de evaluar cuando la imagen no sea
    confiable.
9.  Los resultados serán orientativos y no diagnósticos.
10. El backend ya actualiza los estados operativos del firmware durante la
    captura cuando está habilitado el perfil de simulación; la evaluación
    postural automática aún no está implementada.

------------------------------------------------------------------------

**Fin del documento maestro de Posture AI.**
