import type {
  AssistantChatResponse,
  AssistantConversation,
  AssistantConversationSummary,
  AssistantStatus,
  CameraPose,
  CameraStatus,
  ContentType,
  EvaluationComparison,
  EvaluationDetail,
  MetricEvolution,
  EvaluationPhotos,
  EvaluationSummary,
  EmbeddingStatus,
  SemanticSearchResponse,
  ViewName,
} from '../types/api'

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

export class ApiError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export function apiUrl(path: string) {
  return `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(apiUrl(path), {
    ...init,
    headers: {
      ...(init?.body && !(init.body instanceof FormData)
        ? { 'Content-Type': 'application/json' }
        : {}),
      ...init?.headers,
    },
    cache: 'no-store',
  })

  if (!response.ok) {
    let message = `La solicitud falló (HTTP ${response.status}).`
    try {
      const payload = (await response.json()) as { detail?: unknown }
      if (typeof payload.detail === 'string') message = payload.detail
    } catch {
      // Some HTTP errors, such as 204, have no JSON body.
    }
    throw new ApiError(message, response.status)
  }

  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

const query = (params: Record<string, string | number | undefined>) => {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== '') search.set(key, String(value))
  })
  return search.toString()
}

export const api = {
  health: () => request<{ status: string }>('/api/health'),
  subjects: (limit = 100, offset = 0) =>
    request<{
      items: Array<{ subject_code: string; created_at: string }>
      limit: number
      offset: number
      total: number
    }>(`/api/subjects?${query({ limit, offset })}`),
  cameraStatus: () => request<CameraStatus>('/api/camera/status'),
  cameraPose: () => request<CameraPose>('/api/camera/pose'),
  cameraState: (state: string) =>
    request<{ state?: string; led?: CameraStatus['led'] }>('/api/camera/state', {
      method: 'POST',
      body: JSON.stringify({ state }),
    }),
  cameraStreamUrl: () => apiUrl('/api/camera/stream'),
  evaluations: (limit = 20, offset = 0) =>
    request<EvaluationSummary[]>(
      `/api/evaluations?${query({ limit, offset })}`,
    ).then((items) => ({
      items,
      total: Number.NaN,
    })),
  evaluationPage: async (limit = 20, offset = 0) => {
    const response = await fetch(
      apiUrl(`/api/evaluations?${query({ limit, offset })}`),
      { cache: 'no-store' },
    )
    if (!response.ok) {
      let message = `No se pudo cargar el historial (HTTP ${response.status}).`
      try {
        const payload = (await response.json()) as { detail?: unknown }
        if (typeof payload.detail === 'string') message = payload.detail
      } catch {
        // Keep the HTTP status message when the response is not JSON.
      }
      throw new ApiError(message, response.status)
    }
    const items = (await response.json()) as EvaluationSummary[]
    const total = Number(response.headers.get('X-Total-Count') ?? items.length)
    return { items, total }
  },
  evaluation: (sessionId: string) =>
    request<EvaluationDetail>(`/api/evaluations/${encodeURIComponent(sessionId)}`),
  createEvaluation: (subjectCode?: string) =>
    request<EvaluationDetail>('/api/evaluations', {
      method: 'POST',
      ...(subjectCode
        ? { body: JSON.stringify({ subject_code: subjectCode }) }
        : {}),
    }),
  captureView: (sessionId: string, view: ViewName) =>
    request<EvaluationDetail>(
      `/api/evaluations/${encodeURIComponent(sessionId)}/captures/${view}`,
      { method: 'POST' },
    ),
  deleteEvaluation: (sessionId: string) =>
    request<void>(`/api/evaluations/${encodeURIComponent(sessionId)}`, {
      method: 'DELETE',
    }),
  photos: (evaluationId: string, subjectCode: string) =>
    request<EvaluationPhotos>(
      `/api/evaluations/${encodeURIComponent(evaluationId)}/photos?${query({
        subject_code: subjectCode,
      })}`,
    ),
  compare: (evaluationIds: [string, string]) =>
    request<EvaluationComparison>('/api/evaluations/compare', {
      method: 'POST',
      body: JSON.stringify({ evaluation_ids: evaluationIds }),
    }),
  metricEvolution: (
    subjectCode: string,
    view: ViewName,
    metricName: string,
    limit = 100,
    offset = 0,
  ) =>
    request<MetricEvolution>(
      `/api/subjects/${encodeURIComponent(subjectCode)}/metrics/${encodeURIComponent(metricName)}/evolution?${query({
        view,
        limit,
        offset,
      })}`,
    ),
  embeddings: () => request<EmbeddingStatus>('/api/embeddings/status'),
  generateEmbeddings: (batchSize = 32) =>
    request<{ job: string }>('/api/embeddings/generate', {
      method: 'POST',
      body: JSON.stringify({ batch_size: batchSize }),
    }),
  search: (payload: {
    subject_code: string
    query: string
    view?: ViewName
    content_type?: ContentType
    limit: number
  }) =>
    request<SemanticSearchResponse>('/api/observations/search', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  assistantStatus: () =>
    request<AssistantStatus>('/api/assistant/status'),
  conversations: (subjectCode: string) =>
    request<{ subject_code: string; items: AssistantConversationSummary[] }>(
      `/api/assistant/conversations?${query({ subject_code: subjectCode })}`,
    ),
  conversation: (conversationId: string, subjectCode: string) =>
    request<AssistantConversation>(
      `/api/assistant/conversations/${encodeURIComponent(conversationId)}?${query({
        subject_code: subjectCode,
      })}`,
    ),
  deleteConversation: (conversationId: string, subjectCode: string) =>
    request<void>(
      `/api/assistant/conversations/${encodeURIComponent(conversationId)}?${query({
        subject_code: subjectCode,
      })}`,
      { method: 'DELETE' },
    ),
  chat: (payload: {
    subject_code: string
    question: string
    evaluation_id?: string
    conversation_id?: string
  }) =>
    request<AssistantChatResponse>('/api/assistant/chat', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
}
