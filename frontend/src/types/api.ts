export type EvaluationStatus = 'ready' | 'needs_review' | 'not_assessable'
export type ViewName = 'front' | 'left' | 'back' | 'right'
export type ViewFilter = ViewName | ''
export type ContentType = 'observation' | 'summary'

export interface EvaluationSummary {
  id: string
  modality: string
  status: string
  created_at: string
  updated_at: string
  captures: Partial<Record<ViewName, { captured_at: string; size_bytes: number }>>
  capture_session_complete: boolean
  posture_evaluation_status: EvaluationStatus
  posture_evaluation_available: boolean
  subject_id?: string
  subject_code?: string
  evaluation_id?: string | null
  evaluation_version?: number | null
  evaluation_method?: string | null
  evaluated_at?: string | null
  exceeded_metric_count?: number
}

export interface Metric {
  name: string
  value: number | null
  unit: string
  threshold: number | null
  status: string
  details: Record<string, unknown>
}

export interface Observation {
  id?: string
  title: string
  text?: string
  description?: string
  severity: string
  view?: ViewName
}

export interface PostureReport {
  posture_evaluation_status?: EvaluationStatus
  method?: string
  thresholds?: Record<string, number>
  summary?: string[] | Record<string, unknown>
  views?: Partial<
    Record<
      ViewName,
      {
        status?: EvaluationStatus
        metrics?: Metric[]
        [key: string]: unknown
      }
    >
  >
  [key: string]: unknown
}

export interface EvaluationDetail extends EvaluationSummary {
  next_view?: ViewName | null
  guidance?: string | null
  view_order?: ViewName[]
  posture_evaluation?: PostureReport
  posture_observations?: Observation[] | Record<string, unknown>
  [key: string]: unknown
}

export interface CameraStatus {
  cameraReady: boolean
  state?: string
  led?: { name?: string; color?: string } | null
  [key: string]: unknown
}

export interface PoseLandmark {
  id: number
  name?: string
  x: number
  y: number
  z?: number
  visibility?: number
  presence?: number
}

export interface CameraPose {
  pose_detected: boolean
  orientation: ViewName | 'unknown'
  landmarks: PoseLandmark[]
  connections: number[][]
  readiness?: {
    ready: boolean
    state?: string
    message?: string
  }
}

export interface EvaluationPhoto {
  view: ViewName
  captured_at: string
  size_bytes: number
  photo_sha256: string
  image_available: boolean
  photo_hash_verified: boolean
  pose_snapshot_stored: boolean
  pose_snapshot_available: boolean
  pose_detected: boolean | null
  landmarks_available: boolean
  landmarks: PoseLandmark[] | null
  landmark_count: number
  detector_version: string | null
  connections: number[][]
  landmarks_message: string | null
  photo_url: string
}

export interface EvaluationPhotos {
  evaluation_id: string
  subject_code: string
  photos: EvaluationPhoto[]
}

export interface MetricComparison {
  view: ViewName
  name: string
  label: string
  older: { value: number | null; unit: string; status: string } | null
  newer: { value: number | null; unit: string; status: string } | null
  comparison: {
    comparable: boolean
    reason: string | null
    difference: number | null
    absolute_difference: number | null
    percentage_change: number | null
    percentage_change_reason: string | null
    direction: string
  }
}

export interface EvaluationComparison {
  subject_code: string
  older_evaluation: EvaluationSummary
  newer_evaluation: EvaluationSummary
  metrics: MetricComparison[]
  medical_disclaimer: string
}

export interface MetricEvolution {
  subject_code: string
  view: ViewName
  metric_name: string
  items: Array<{
    id: string
    created_at: string
    metric: Metric | null
    comparison_to_previous: MetricComparison['comparison'] | null
  }>
  medical_disclaimer: string
  total?: number
}

export interface EmbeddingStatus {
  model_name: string
  model_revision: string
  dimension: number
  pending: number
  ready: number
  failed: number
  total: number
}

export interface SemanticResult {
  evaluation_id: string
  session_id: string
  evaluation_version?: number
  evaluated_at: string
  subject_code: string
  view: ViewName | null
  content_type: ContentType
  text: string
  similarity?: number
  [key: string]: unknown
}

export interface SemanticSearchResponse {
  subject_code: string
  query: string
  items: SemanticResult[]
  count: number
  similarity_disclaimer: string
}

export interface AssistantStatus {
  provider?: string
  model?: string
  available: boolean
  state: string
  message: string
  database_available?: boolean
  authentication_enabled: false
}

export interface AssistantReference {
  evaluation_id?: string
  evaluation_date?: string
  source_type?: string
  source_label?: string
  view?: ViewName | null
  metric?: string
  [key: string]: unknown
}

export interface AssistantMessage {
  role: 'user' | 'assistant'
  content: string
  references?: AssistantReference[]
}

export interface AssistantConversationSummary {
  conversation_id: string
  subject_code: string
  context_evaluation_id?: string | null
  preview?: string
  updated_at: string
  message_count?: number
}

export interface AssistantConversation {
  conversation_id: string
  subject_code: string
  context_evaluation_id?: string | null
  messages: AssistantMessage[]
}

export interface AssistantChatResponse {
  conversation_id: string
  subject_code: string
  answer: string
  insufficient_evidence: boolean
  sources: AssistantReference[]
  retrieval_warning?: string | null
  disclaimer: string
}
