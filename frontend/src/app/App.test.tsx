import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import App from './App'

describe('App navigation shell', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.includes('/api/health')) {
          return new Response(JSON.stringify({ status: 'ok' }), { status: 200 })
        }
        if (url.includes('/api/evaluations')) {
          return new Response(JSON.stringify([]), {
            status: 200,
            headers: { 'X-Total-Count': '0' },
          })
        }
        if (url.includes('/api/assistant/status')) {
          return new Response(
            JSON.stringify({
              available: false,
              state: 'model_not_downloaded',
              message: 'No disponible',
              authentication_enabled: false,
            }),
            { status: 200 },
          )
        }
        if (url.includes('/api/embeddings/status')) {
          return new Response(
            JSON.stringify({
              model_name: 'intfloat/multilingual-e5-small',
              model_revision: 'test',
              dimension: 384,
              ready: 0,
              pending: 0,
              failed: 0,
              total: 0,
            }),
            { status: 200 },
          )
        }
        return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404 })
      }),
    )
  })

  it('renders the dashboard, feature navigation and local privacy notice', async () => {
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(await screen.findByRole('heading', { name: 'Resumen general' })).toBeVisible()
    expect(screen.getByRole('navigation', { name: 'Navegación principal' })).toBeVisible()
    expect(screen.getByText('Búsqueda semántica')).toBeVisible()
    expect(screen.getByText(/Prototipo local sin autenticación/)).toBeVisible()
    expect(screen.getByRole('link', { name: /Iniciar evaluación/ })).toHaveAttribute(
      'href',
      '/capture',
    )
  })

  it('starts capture by creating a subject automatically and allows existing subject mode', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.includes('/api/subjects')) {
          return new Response(
            JSON.stringify({
              items: [
                {
                  subject_code: 'P-1234567890abcdef',
                  created_at: '2026-12-01T12:00:00Z',
                },
              ],
              limit: 500,
              offset: 0,
              total: 1,
            }),
            { status: 200 },
          )
        }
        if (url.includes('/api/camera/status')) {
          return new Response(
            JSON.stringify({
              device: 'ESP32-S3',
              cameraReady: false,
              state: 'waiting',
            }),
            { status: 200 },
          )
        }
        return new Response(JSON.stringify([]), {
          status: 200,
          headers: { 'X-Total-Count': '0' },
        })
      }),
    )
    const client = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/capture']}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    )

    expect(
      await screen.findByRole('heading', { name: 'Nueva evaluación' }),
    ).toBeVisible()
    expect(
      screen.getByRole('radio', {
        name: 'Crear nuevo sujeto automáticamente',
      }),
    ).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByText(/El código se generará en el servidor/)).toBeVisible()
    expect(
      screen.queryByText(/El aviso sonoro se activará al iniciar la evaluación/),
    ).not.toBeNull()

    await userEvent.click(
      screen.getByRole('radio', { name: 'Usar sujeto existente' }),
    )
    expect(await screen.findByText('Sujeto existente')).toBeVisible()
  })
})
