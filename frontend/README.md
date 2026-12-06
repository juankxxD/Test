# Frontend Posture AI

Cliente React 19 + TypeScript, construido con Vite. La API FastAPI sigue siendo
la fuente de verdad; este cliente no persiste ni calcula evaluaciones por su
cuenta.

## Desarrollo

Desde esta carpeta:

```powershell
npm ci
npm run dev
```

Vite se enlaza a `127.0.0.1:5173`. Las rutas `/api` se reenvían por defecto a
`http://127.0.0.1:8000`. Configura `VITE_API_PROXY_TARGET` si FastAPI usa otro
puerto local. Para una API con origen distinto se puede configurar
`VITE_API_BASE_URL`; déjalo vacío para usar `/api` en el mismo origen.

## Producción local

```powershell
npm run build
```

El resultado queda en `dist/`. FastAPI sirve `dist/index.html` y sus recursos
cuando el build existe. La interfaz previa sigue disponible en `/legacy`; si
no hay build, FastAPI mantiene esa interfaz en `/`.

## Funcionalidades

- Captura guiada de `front`, `left`, `back` y `right`, usando la preparación y
  detección proporcionadas por la API.
- Historial paginado, detalle de reportes originales, eliminación y fotografías
  históricas con overlays únicamente para snapshots de landmarks verificados.
- Comparación y evolución histórica respetando la compatibilidad evaluada por
  el backend.
- Búsqueda semántica y asistente RAG con el código de sujeto obligatorio.
- Estado local de PostgreSQL, embeddings, cámara y proveedor Ollama.

Los estados de preparación de cámara no significan que la postura sea correcta.
Los resultados son heurísticos y no diagnósticos. El pseudónimo no proporciona
autenticación; no publiques la aplicación ni almacenes datos personales.

## Comprobaciones

```powershell
npm run typecheck
npm test
npm run lint
npm run build
```
