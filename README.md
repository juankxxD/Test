# Posture AI

[Documentación técnica y académica](docs/README.md)

## Aplicación web local

La interfaz React/TypeScript vive en [`frontend/`](frontend/README.md) y consume
la API existente de FastAPI. No sustituye el backend ni cambia los contratos de
captura, evaluación, historial, comparación, embeddings o asistente.

En Windows, instala las dependencias y ejecuta el frontend de desarrollo desde
la raíz del repositorio:

```powershell
Push-Location frontend
npm ci
npm run dev
Pop-Location
```

Vite queda enlazado a `127.0.0.1:5173` y reenvía `/api` al backend en
`127.0.0.1:8000`. Puedes cambiar ese destino con `VITE_API_PROXY_TARGET`.
Primero inicia el backend según [backend/README.md](backend/README.md).

Para uso local con FastAPI, genera la versión estática y después inicia el
backend:

```powershell
Push-Location frontend
npm run build
Pop-Location
```

FastAPI sirve el build en `/` y conserva la interfaz anterior en `/legacy`.
Si `frontend/dist` todavía no existe, `/` continúa mostrando la interfaz
anterior. No se incluye autenticación: mantén los servicios en loopback y usa
códigos pseudónimos, nunca datos personales.

Validaciones del cliente:

```powershell
Push-Location frontend
npm run typecheck
npm test
npm run lint
Pop-Location
```
