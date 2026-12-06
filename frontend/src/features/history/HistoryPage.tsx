import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  ArrowLeft,
  ArrowRight,
  CalendarDays,
  Camera,
  ChevronLeft,
  ChevronRight,
  Eye,
  FileImage,
  Trash2,
} from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
} from '../../components/ui'
import { api } from '../../lib/api'
import {
  EVALUATION_STATUS_EXPLANATIONS,
  METRIC_STATUS_DESCRIPTIONS,
  METRIC_STATUS_LABELS,
  formatDate,
  formatMetricName,
  formatMetricStatus,
  formatMetricThreshold,
  formatMetricValue,
  STATUS_LABELS,
  statusTone,
  VIEW_LABELS,
} from '../../lib/utils'
import type {
  EvaluationDetail,
  EvaluationSummary,
  Metric,
  Observation,
} from '../../types/api'

const pageSize = 20

function EvaluationStatus({ status }: { status: string }) {
  return (
    <Badge tone={statusTone(status) as 'success' | 'warning' | 'neutral' | 'info'}>
      {STATUS_LABELS[status as keyof typeof STATUS_LABELS] ?? 'Estado pendiente'}
    </Badge>
  )
}

function HistoryRow({
  item,
  onDelete,
}: {
  item: EvaluationSummary
  onDelete: (item: EvaluationSummary) => void
}) {
  const views = Object.keys(item.captures ?? {}).length
  return (
    <div className="history-row">
      <span className="history-date-icon"><CalendarDays size={18} /></span>
      <div className="history-primary">
        <Link to={`/evaluations/${encodeURIComponent(item.id)}`} className="history-title">
          {item.subject_code ?? 'Sujeto sin asignar'}
        </Link>
        <span>{formatDate(item.evaluated_at ?? item.created_at)}</span>
      </div>
      <div className="history-subject">
        <span>CÓDIGO</span><strong>{item.subject_code ?? '—'}</strong>
      </div>
      <div className="history-views">
        <span>VISTAS</span><strong><Camera size={14} /> {views} / 4</strong>
      </div>
      <div className="history-state">
        <EvaluationStatus status={item.posture_evaluation_status} />
      </div>
      <div className="history-actions">
        <Button
          asChild
          variant="ghost"
          size="icon"
          aria-label={`Ver evaluación de ${item.subject_code ?? 'sujeto'}`}
        >
          <Link to={`/evaluations/${encodeURIComponent(item.id)}`}><Eye size={17} /></Link>
        </Button>
        <Button
          variant="ghost"
          size="icon"
          aria-label={`Eliminar sesión ${item.subject_code ?? ''}`}
          onClick={() => onDelete(item)}
        >
          <Trash2 size={16} />
        </Button>
      </div>
    </div>
  )
}

export function HistoryPage() {
  const queryClient = useQueryClient()
  const [offset, setOffset] = useState(0)
  const [pendingDelete, setPendingDelete] = useState<EvaluationSummary | null>(null)
  const evaluations = useQuery({
    queryKey: ['evaluations', 'history', offset],
    queryFn: () => api.evaluationPage(pageSize, offset),
  })
  const deleteSession = useMutation({
    mutationFn: (id: string) => api.deleteEvaluation(id),
    onSuccess: async () => {
      setPendingDelete(null)
      await queryClient.invalidateQueries({ queryKey: ['evaluations'] })
    },
  })
  const items = evaluations.data?.items ?? []
  const total = evaluations.data?.total ?? 0

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <div className="eyebrow">REGISTRO LOCAL <span>·</span> SESIONES Y RESULTADOS</div>
          <h1>Historial de evaluaciones</h1>
          <p>Consulta sesiones guardadas y abre sus reportes originales.</p>
        </div>
        <Button asChild><Link to="/capture"><Camera size={17} /> Nueva evaluación</Link></Button>
      </div>

      <Card className="history-card">
        <div className="section-heading history-heading">
          <div><span className="eyebrow">TODAS LAS SESIONES</span><h2>{evaluations.isPending ? 'Cargando…' : `${total} registros`}</h2></div>
          <span className="history-scope">Ordenadas de más reciente a más antigua</span>
        </div>
        {evaluations.isError ? (
          <div className="empty-state">
            <strong>No se pudo cargar el historial</strong>
            <p>{evaluations.error.message}</p>
            <Button variant="outline" onClick={() => void evaluations.refetch()}>Reintentar</Button>
          </div>
        ) : evaluations.isPending ? (
          <div className="empty-state">Consultando sesiones…</div>
        ) : !items.length ? (
          <div className="empty-state">
            <span className="empty-icon"><FileImage size={23} /></span>
            <strong>No hay evaluaciones registradas</strong>
            <p>Las sesiones nuevas aparecerán en esta lista cuando se guarden.</p>
          </div>
        ) : (
          <>
            <div className="history-table-head">
              <span>SESIÓN</span><span>SUJETO</span><span>PERSPECTIVAS</span><span>ESTADO</span><span />
            </div>
            <div className="history-list">
              {items.map((item) => (
                <HistoryRow key={item.id} item={item} onDelete={setPendingDelete} />
              ))}
            </div>
          </>
        )}
        <div className="pagination">
          <span>{items.length ? `${offset + 1}–${offset + items.length} de ${total}` : 'Sin resultados'}</span>
          <div>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setOffset((value) => Math.max(0, value - pageSize))}
              disabled={offset === 0 || evaluations.isPending}
            >
              <ChevronLeft size={15} /> Anterior
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setOffset((value) => value + pageSize)}
              disabled={offset + items.length >= total || evaluations.isPending}
            >
              Siguiente <ChevronRight size={15} />
            </Button>
          </div>
        </div>
      </Card>
      {deleteSession.error ? <div className="inline-alert alert-error">{deleteSession.error.message}</div> : null}
      <ConfirmDialog
        open={Boolean(pendingDelete)}
        onOpenChange={(open) => {
          if (!open) setPendingDelete(null)
        }}
        title="Eliminar evaluación"
        description={`Se eliminará la sesión de ${pendingDelete?.subject_code ?? 'este sujeto'} junto con sus fotografías asociadas. Esta acción no se puede deshacer.`}
        confirmLabel={deleteSession.isPending ? 'Eliminando…' : 'Eliminar'}
        destructive
        onConfirm={() => {
          if (pendingDelete) deleteSession.mutate(pendingDelete.id)
        }}
      />
    </div>
  )
}

function reportMetrics(detail?: EvaluationDetail): Array<{ view: string; metric: Metric }> {
  const views = detail?.posture_evaluation?.views
  if (!views) return []
  return Object.entries(views).flatMap(([view, result]) =>
    (result?.metrics ?? []).map((metric) => ({ view, metric })),
  )
}

function detailObservations(detail?: EvaluationDetail): Observation[] {
  const value = detail?.posture_observations
  if (Array.isArray(value)) return value as Observation[]
  if (value && typeof value === 'object' && 'views' in value && value.views) {
    return Object.entries(value.views as Record<string, { observations?: Observation[] }>)
      .flatMap(([view, result]) =>
        (result.observations ?? []).map((observation) => ({
          ...observation,
          view: observation.view ?? (view as Observation['view']),
        })),
      )
  }
  return []
}

export function EvaluationDetailPage() {
  const { sessionId = '' } = useParams()
  const navigate = useNavigate()
  const detail = useQuery({
    queryKey: ['evaluation', sessionId],
    queryFn: () => api.evaluation(sessionId),
    enabled: Boolean(sessionId),
  })
  const data = detail.data
  const photos = useQuery({
    queryKey: ['evaluation-photos', data?.evaluation_id, data?.subject_code],
    queryFn: () => api.photos(data!.evaluation_id!, data!.subject_code!),
    enabled: Boolean(data?.evaluation_id && data.subject_code),
  })
  if (detail.isPending) {
    return <div className="page-stack"><div className="empty-state">Cargando detalle histórico…</div></div>
  }
  if (detail.isError || !data) {
    return (
      <div className="page-stack">
        <Button variant="ghost" onClick={() => navigate('/history')}><ArrowLeft size={16} /> Volver al historial</Button>
        <div className="inline-alert alert-error">{detail.error?.message ?? 'No se encontró la evaluación.'}</div>
      </div>
    )
  }

  const metrics = reportMetrics(data)
  const observations = detailObservations(data)
  const observationsByView = (['front', 'left', 'back', 'right'] as const).map((view) => ({
    view,
    items: observations.filter((observation) => observation.view === view),
  })).filter((group) => group.items.length > 0)
  const evaluationStatus = data.posture_evaluation_status
  const evaluationExplanation =
    EVALUATION_STATUS_EXPLANATIONS[evaluationStatus] ??
    EVALUATION_STATUS_EXPLANATIONS.not_assessable

  return (
    <div className="page-stack">
      <div className="detail-back"><Link to="/history"><ArrowLeft size={15} /> Historial</Link><span>/</span><span>Detalle</span></div>
      <div className="page-heading">
        <div>
          <div className="eyebrow">EVALUACIÓN HISTÓRICA <span>·</span> VERSIÓN {data.evaluation_version ?? '—'}</div>
          <h1>{data.subject_code ?? 'Sesión'} <EvaluationStatus status={data.posture_evaluation_status} /></h1>
          <p>Registrada {formatDate(data.evaluated_at ?? data.created_at)} · Método {data.evaluation_method ?? data.posture_evaluation?.method ?? 'no especificado'}</p>
        </div>
        <div className="heading-actions">
          {data.evaluation_id && data.subject_code ? (
            <Button asChild variant="outline">
              <Link to={`/viewer/${encodeURIComponent(data.evaluation_id)}?subject_code=${encodeURIComponent(data.subject_code)}`}>
                <FileImage size={16} /> Ver fotografías y landmarks
              </Link>
            </Button>
          ) : null}
          <Button asChild><Link to="/comparison">Comparar <ArrowRight size={16} /></Link></Button>
        </div>
      </div>

      <div className="detail-summary-grid">
        <Card className="summary-tile"><span>SESIÓN</span><strong>{data.status === 'completed' ? 'Completada' : 'Captura incompleta'}</strong><small>{data.status === 'completed' ? 'Completó el proceso de captura' : 'Aún no se completaron las cuatro fotos'}</small></Card>
        <Card className="summary-tile"><span>SUJETO</span><strong>{data.subject_code ?? '—'}</strong><small>Código pseudónimo</small></Card>
        <Card className="summary-tile"><span>FOTOGRAFÍAS</span><strong>{Object.keys(data.captures ?? {}).length} / 4</strong><small>{data.capture_session_complete ? 'Captura completa · fotos almacenadas' : 'Captura parcial · faltan fotos'}</small></Card>
        <Card className="summary-tile"><span>MÉTRICAS</span><strong>{metrics.length}</strong><small>Según el reporte original</small></Card>
      </div>

      <Card className="interpretation-card">
        <div className="section-heading">
          <div><span className="eyebrow">GUÍA DE LECTURA</span><h2>¿Cómo interpretar esta evaluación?</h2></div>
          <Badge tone={statusTone(evaluationStatus) as 'success' | 'warning' | 'neutral' | 'info'}>
            {STATUS_LABELS[evaluationStatus]}
          </Badge>
        </div>
        <div className="interpretation-grid">
          <div className="interpretation-main">
            <span>Estado de la evaluación</span>
            <strong>{evaluationExplanation.title}</strong>
            <p>{evaluationExplanation.description}</p>
          </div>
          <div className="metric-legend">
            {(['within_threshold', 'exceeds_threshold', 'measured', 'not_assessable'] as const).map((metricStatus) => (
              <div className="metric-legend-row" key={metricStatus}>
                <Badge tone={statusTone(metricStatus) as 'success' | 'warning' | 'neutral' | 'info'}>
                  {METRIC_STATUS_LABELS[metricStatus]}
                </Badge>
                <p>{METRIC_STATUS_DESCRIPTIONS[metricStatus]}</p>
              </div>
            ))}
          </div>
        </div>
        <div className="session-explanation">
          <div><strong>Estado de sesión: {data.status === 'completed' ? 'completed' : 'incompleta'}</strong><p>Indica el progreso de la captura de las cuatro fotografías.</p></div>
          <div><strong>{data.capture_session_complete ? 'Fotografías completas' : 'Fotografías incompletas'}</strong><p><code>capture_session_complete</code> confirma que las cuatro imágenes fueron almacenadas. Una captura completa no garantiza que todas las métricas puedan calcularse ni que estén dentro de los umbrales.</p></div>
        </div>
        <p className="interpretation-disclaimer">La información es orientativa y experimental. No constituye un diagnóstico médico ni una recomendación clínica.</p>
      </Card>

      <Card>
        <div className="section-heading"><div><span className="eyebrow">REPORTE CONSERVADO</span><h2>Métricas geométricas</h2></div><Badge tone="neutral">Sin diagnóstico clínico</Badge></div>
        {metrics.length ? (
          <div className="metric-table-wrap">
            <table className="data-table">
              <thead><tr><th>Métrica</th><th>Perspectiva</th><th>Valor</th><th>Umbral</th><th>Estado</th></tr></thead>
              <tbody>
                {metrics.map(({ view, metric }, index) => (
                  <tr key={`${view}-${metric.name}-${index}`}>
                    <td><strong>{formatMetricName(metric.name, metric.details)}</strong><small className="technical-name">{metric.name}</small></td>
                    <td>{VIEW_LABELS[view as keyof typeof VIEW_LABELS] ?? view}</td>
                    <td>{formatMetricValue(metric.value, metric.status, metric.unit)}</td>
                    <td>{formatMetricThreshold(metric.threshold, metric.unit)}</td>
                    <td><Badge tone={statusTone(metric.status) as 'success' | 'warning' | 'neutral' | 'info'}>{formatMetricStatus(metric.status)}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty-inline">El reporte no incluye métricas disponibles para esta sesión.</div>
        )}
      </Card>

      <div className="detail-columns">
        <Card>
          <div className="section-heading"><div><span className="eyebrow">OBSERVACIONES</span><h2>Notas agrupadas por perspectiva</h2></div><span className="small-count">{observations.length}</span></div>
          {observationsByView.length ? (
            <div className="observation-groups">
              {observationsByView.map(({ view, items }) => {
                const reviewItems = items.filter((observation) => observation.severity === 'review')
                const otherItems = items.filter((observation) => observation.severity !== 'review')
                return (
                  <details className="observation-group" open={reviewItems.length > 0} key={view}>
                    <summary>
                      <span><strong>{VIEW_LABELS[view]}</strong><small>{items.length} observaciones</small></span>
                      {reviewItems.length ? <Badge tone="warning">Revisión recomendada</Badge> : <Badge tone="neutral">Informativa</Badge>}
                    </summary>
                    <div className="observation-group-content">
                      {[...reviewItems, ...otherItems].map((observation, index) => (
                        <div className={`observation-item severity-${observation.severity}`} key={`${observation.title}-${index}`}>
                          <span className="observation-marker" />
                          <div><strong>{observation.title}</strong><p>{observation.description ?? observation.text}</p></div>
                          {observation.severity === 'review' ? <span className="observation-view">Motivo de revisión</span> : null}
                        </div>
                      ))}
                    </div>
                  </details>
                )
              })}
            </div>
          ) : <div className="empty-inline">No hay observaciones persistidas en este snapshot.</div>}
        </Card>
        <Card>
          <div className="section-heading"><div><span className="eyebrow">ARCHIVOS</span><h2>Fotografías por vista</h2></div><span className="small-count">{photos.data?.photos.length ?? 0}</span></div>
          {photos.isError ? (
            <div className="inline-alert alert-warning">{photos.error.message}</div>
          ) : photos.isPending && data.evaluation_id && data.subject_code ? (
            <div className="empty-inline">Verificando archivos y hashes…</div>
          ) : photos.data?.photos.length ? (
            <div className="photo-status-list">
              {photos.data.photos.map((photo) => (
                <div key={photo.view} className="photo-status-row">
                  <span className={`photo-status-icon${photo.image_available ? ' available' : ''}`}><FileImage size={16} /></span>
                  <div><strong>{VIEW_LABELS[photo.view]}</strong><span>{photo.landmarks_available ? `${photo.landmark_count} landmarks` : photo.landmarks_message ?? 'Sin snapshot de landmarks'}</span></div>
                  <Badge tone={photo.photo_hash_verified ? 'success' : 'warning'}>{photo.photo_hash_verified ? 'Hash verificado' : 'Revisar'}</Badge>
                </div>
              ))}
            </div>
          ) : (
            <div className="empty-inline">La persistencia de fotografías requiere PostgreSQL y un código de sujeto.</div>
          )}
        </Card>
      </div>

      <p className="experimental-note">
        Los reportes históricos se muestran sin recalcular la geometría. Las diferencias entre evaluaciones son descriptivas y heurísticas, no diagnósticas.
      </p>
    </div>
  )
}
