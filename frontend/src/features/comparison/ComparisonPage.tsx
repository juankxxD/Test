import { useMemo, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip as LineTooltip,
  XAxis as LineXAxis,
  YAxis as LineYAxis,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  ArrowDown,
  ArrowRightLeft,
  ArrowUp,
  Equal,
  Info,
  TrendingDown,
  TrendingUp,
} from 'lucide-react'
import { api } from '../../lib/api'
import { formatDate, formatMetric, formatMetricName, VIEW_LABELS } from '../../lib/utils'
import { getComparisonSelectionState } from '../../lib/comparison'
import type { MetricComparison, ViewName } from '../../types/api'
import { Badge, Button, Card, SelectField } from '../../components/ui'

function directionLabel(direction: string) {
  switch (direction) {
    case 'stable': return 'Sin cambio'
    case 'heuristic_improvement': return 'Cambio heurístico favorable'
    case 'heuristic_worsening': return 'Cambio heurístico a revisar'
    case 'changed_without_direction': return 'Cambio sin dirección'
    case 'new': return 'Métrica nueva'
    case 'missing': return 'Métrica no presente'
    default: return 'No comparable'
  }
}


function DirectionIcon({ direction }: { direction: string }) {
  if (direction === 'heuristic_improvement') return <TrendingDown size={16} />
  if (direction === 'heuristic_worsening') return <TrendingUp size={16} />
  if (direction === 'stable') return <Equal size={16} />
  if (direction === 'new') return <ArrowUp size={16} />
  return <ArrowDown size={16} />
}

export function ComparisonPage() {
  const evaluations = useQuery({
    queryKey: ['evaluations', 'comparison'],
    queryFn: () => api.evaluationPage(100, 0),
  })
  const [olderId, setOlderId] = useState('')
  const [newerId, setNewerId] = useState('')
  const [evolutionSubject, setEvolutionSubject] = useState('')
  const [evolutionView, setEvolutionView] = useState<ViewName>('front')
  const [evolutionMetric, setEvolutionMetric] = useState('')
  const comparison = useMutation({
    mutationFn: (ids: [string, string]) => api.compare(ids),
  })
  const evolution = useMutation({
    mutationFn: (params: { subject: string; view: ViewName; metric: string }) =>
      api.metricEvolution(params.subject, params.view, params.metric),
  })
  const items = (evaluations.data?.items ?? []).filter(
    (item) => item.posture_evaluation_available && item.evaluation_id,
  )
  const older = items.find((item) => item.evaluation_id === olderId)
  const newer = items.find((item) => item.evaluation_id === newerId)
  const subjectOptions = items.map((item) => ({
    value: item.evaluation_id!,
    label: `${item.subject_code ?? 'Sujeto'} · ${formatDate(item.evaluated_at ?? item.created_at)}`,
  }))
  const newerOptions = items
    .filter((item) => !older || item.subject_code === older.subject_code)
    .filter((item) => item.evaluation_id !== olderId)
    .map((item) => ({
      value: item.evaluation_id!,
      label: `${item.subject_code ?? 'Sujeto'} · ${formatDate(item.evaluated_at ?? item.created_at)}`,
    }))
  const evolutionSubjects = [...new Set(items.map((item) => item.subject_code).filter((value): value is string => Boolean(value)))]
  const latestSubjectSession = items.find((item) => item.subject_code === evolutionSubject)
  const evolutionDetail = useQuery({
    queryKey: ['evaluation', 'evolution-picker', latestSubjectSession?.id],
    queryFn: () => api.evaluation(latestSubjectSession!.id),
    enabled: Boolean(latestSubjectSession),
  })
  const availableMetrics =
    evolutionDetail.data?.posture_evaluation?.views?.[evolutionView]?.metrics ?? []
  const chartData = useMemo(
    () =>
      (comparison.data?.metrics ?? [])
        .filter(
          (item) =>
            item.comparison.comparable &&
            typeof item.older?.value === 'number' &&
            typeof item.newer?.value === 'number',
        )
        .map((item) => ({
          metric: `${formatMetricName(item.name)} · ${VIEW_LABELS[item.view]}`,
          anterior: item.older?.value,
          reciente: item.newer?.value,
          unit: item.older?.unit,
        })),
    [comparison.data],
  )

  const runComparison = () => {
    if (
      !olderId ||
      !newerId ||
      olderId === newerId ||
      !older ||
      !newer ||
      older.subject_code !== newer.subject_code
    ) return
    comparison.mutate([olderId, newerId])
  }
  const selectionState = getComparisonSelectionState(
    olderId,
    newerId,
    older?.subject_code,
    newer?.subject_code,
  )
  const canCompare = selectionState.canCompare && !comparison.isPending
  const evolutionChart = (evolution.data?.items ?? []).flatMap((point) =>
    point.metric && typeof point.metric.value === 'number'
      ? [{
          date: new Date(point.created_at).toLocaleDateString('es', {
            day: '2-digit',
            month: 'short',
          }),
          value: point.metric.value,
        }]
      : [],
  )

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <div className="eyebrow">SEGUIMIENTO <span>·</span> DOS SNAPSHOTS VIGENTES</div>
          <h1>Comparación histórica</h1>
          <p>Compara métricas compatibles del mismo sujeto entre evaluaciones.</p>
        </div>
      </div>

      <Card className="comparison-picker">
        <div className="section-heading">
          <div><span className="eyebrow">SELECCIONAR EVALUACIONES</span><h2>Elige dos momentos</h2></div>
          <span className="comparison-lock"><span /> Mismo sujeto</span>
        </div>
        {evaluations.isError ? <div className="inline-alert alert-error">{evaluations.error.message}</div> : null}
        <div className="comparison-select-grid">
          <div className="comparison-select">
            <span className="comparison-number">01</span>
            <div className="field">
              <label className="field-label" htmlFor="older-evaluation">Evaluación anterior</label>
              <SelectField
                id="older-evaluation"
                value={olderId}
                onValueChange={(value) => {
                  setOlderId(value)
                  comparison.reset()
                  const selected = items.find((item) => item.evaluation_id === value)
                  const existingNewer = items.find((item) => item.evaluation_id === newerId)
                  if (
                    value === newerId ||
                    (existingNewer && selected && existingNewer.subject_code !== selected.subject_code)
                  ) {
                    setNewerId('')
                  }
                }}
                options={subjectOptions}
                placeholder={evaluations.isPending ? 'Cargando evaluaciones…' : 'Selecciona un registro'}
                disabled={evaluations.isPending}
              />
            </div>
          </div>
          <div className="comparison-connector"><ArrowRightLeft size={18} /></div>
          <div className="comparison-select">
            <span className="comparison-number">02</span>
            <div className="field">
              <label className="field-label" htmlFor="newer-evaluation">Evaluación reciente</label>
              <SelectField
                id="newer-evaluation"
                value={newerId}
                onValueChange={(value) => {
                  setNewerId(value)
                  comparison.reset()
                }}
                options={newerOptions}
                placeholder={older ? 'Selecciona el segundo registro' : 'Primero elige un sujeto'}
                disabled={!older || evaluations.isPending}
              />
            </div>
          </div>
        </div>
        <div className="comparison-footer">
          <p className={canCompare ? 'comparison-ready' : ''}><Info size={15} /> {selectionState.message}</p>
          <Button onClick={runComparison} disabled={!canCompare}>
            {comparison.isPending ? 'Comparando…' : 'Iniciar comparación'} <ArrowRightLeft size={16} />
          </Button>
        </div>
        {comparison.error ? <div className="inline-alert alert-error">{comparison.error.message}</div> : null}
      </Card>

      {comparison.data ? (
        <>
          <Card>
            <div className="section-heading">
              <div><span className="eyebrow">CAMBIOS OBSERVADOS</span><h2>Resumen de métricas</h2></div>
              <Badge tone="neutral">{comparison.data.subject_code}</Badge>
            </div>
            <div className="comparison-evaluation-labels">
              <span><small>ANTERIOR</small><strong>{formatDate(comparison.data.older_evaluation.created_at)}</strong></span>
              <span className="comparison-arrow">→</span>
              <span><small>RECIENTE</small><strong>{formatDate(comparison.data.newer_evaluation.created_at)}</strong></span>
            </div>
            {chartData.length ? (
              <div className="comparison-chart" role="img" aria-label="Gráfico comparativo de métricas compatibles">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData} margin={{ top: 10, right: 20, bottom: 30, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e9edf2" />
                    <XAxis dataKey="metric" angle={-12} textAnchor="end" interval={0} height={58} tick={{ fontSize: 11, fill: '#667382' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#667382' }} />
                    <Tooltip formatter={(value, name, entry) => [formatMetric(Number(value), entry.payload.unit), name]} />
                    <Legend />
                    <Bar dataKey="anterior" name="Anterior" fill="#9eb3b1" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="reciente" name="Reciente" fill="#246b62" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="empty-inline">No hay métricas compatibles para graficar; consulta los motivos en el detalle.</div>
            )}
          </Card>
          <Card className="evolution-card">
            <div className="section-heading"><div><span className="eyebrow">SERIE HISTÓRICA</span><h2>Evolución de una métrica</h2></div><span className="small-count">por sujeto y vista</span></div>
            <div className="evolution-controls">
              <div className="field">
                <label className="field-label" htmlFor="evolution-subject">Sujeto</label>
                <SelectField
                  id="evolution-subject"
                  value={evolutionSubject}
                  onValueChange={(value) => {
                    setEvolutionSubject(value)
                    setEvolutionMetric('')
                    evolution.reset()
                  }}
                  options={evolutionSubjects.map((subject) => ({ value: subject, label: subject }))}
                  placeholder="Selecciona un sujeto"
                  disabled={evaluations.isPending}
                />
              </div>
              <div className="field">
                <label className="field-label" htmlFor="evolution-view">Perspectiva</label>
                <SelectField
                  id="evolution-view"
                  value={evolutionView}
                  onValueChange={(value) => {
                    setEvolutionView(value as ViewName)
                    setEvolutionMetric('')
                    evolution.reset()
                  }}
                  options={Object.entries(VIEW_LABELS).map(([value, label]) => ({ value, label }))}
                />
              </div>
              <div className="field">
                <label className="field-label" htmlFor="evolution-metric">Métrica disponible</label>
                <SelectField
                  id="evolution-metric"
                  value={evolutionMetric}
                  onValueChange={setEvolutionMetric}
                  options={availableMetrics.map((metric) => ({
                    value: metric.name,
                    label: formatMetricName(metric.name, metric.details),
                  }))}
                  placeholder={evolutionDetail.isPending ? 'Cargando métricas…' : 'Selecciona una métrica'}
                  disabled={!evolutionSubject || evolutionDetail.isPending}
                />
              </div>
              <Button
                variant="outline"
                onClick={() => {
                  if (evolutionSubject && evolutionMetric) {
                    evolution.mutate({
                      subject: evolutionSubject,
                      view: evolutionView,
                      metric: evolutionMetric,
                    })
                  }
                }}
                disabled={!evolutionSubject || !evolutionMetric || evolution.isPending}
              >
                {evolution.isPending ? 'Consultando…' : 'Ver evolución'}
              </Button>
            </div>
            {evolution.error ? <div className="inline-alert alert-error">{evolution.error.message}</div> : null}
            {evolution.data ? (
              evolutionChart.length ? (
                <div className="evolution-chart">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={evolutionChart} margin={{ top: 12, right: 20, bottom: 10, left: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e9edf2" />
                      <LineXAxis dataKey="date" tick={{ fontSize: 11, fill: '#667382' }} />
                      <LineYAxis tick={{ fontSize: 11, fill: '#667382' }} />
                      <LineTooltip />
                      <Line type="monotone" dataKey="value" name={evolutionMetric} stroke="#246b62" strokeWidth={2.5} dot={{ fill: '#246b62', r: 4 }} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              ) : <div className="empty-inline">No hay puntos con valores numéricos disponibles para esta métrica.</div>
            ) : (
              <p className="evolution-hint">Elige un sujeto, perspectiva y métrica para consultar su serie histórica. La selección usa el catálogo de una evaluación disponible.</p>
            )}
          </Card>
          <Card>
            <div className="section-heading"><div><span className="eyebrow">DETALLE</span><h2>Compatibilidad y diferencias</h2></div><span className="small-count">{comparison.data.metrics.length} métricas</span></div>
            <div className="comparison-list">
              {comparison.data.metrics.map((metric, index) => (
                <ComparisonRow key={`${metric.view}-${metric.name}-${index}`} metric={metric} />
              ))}
            </div>
          </Card>
          <div className="medical-disclaimer"><Info size={16} /> {comparison.data.medical_disclaimer}</div>
        </>
      ) : null}
    </div>
  )
}

function ComparisonRow({ metric }: { metric: MetricComparison }) {
  const comparable = metric.comparison.comparable
  const difference = metric.comparison.difference
  return (
    <div className={`comparison-row${comparable ? '' : ' not-comparable'}`}>
      <div className="comparison-metric-name">
        <span className="comparison-metric-icon"><DirectionIcon direction={metric.comparison.direction} /></span>
        <div><strong>{formatMetricName(metric.name)}</strong><span>{VIEW_LABELS[metric.view]}</span></div>
      </div>
      <div className="comparison-value"><span>Anterior</span><strong>{formatMetric(metric.older?.value, metric.older?.unit)}</strong></div>
      <div className="comparison-value"><span>Reciente</span><strong>{formatMetric(metric.newer?.value, metric.newer?.unit)}</strong></div>
      <div className="comparison-change">
        {comparable ? (
          <><strong>{difference !== null ? `${difference > 0 ? '+' : ''}${formatMetric(difference, metric.older?.unit)}` : '—'}</strong><span>{directionLabel(metric.comparison.direction)}</span></>
        ) : (
          <><Badge tone="neutral">No comparable</Badge><span>{metric.comparison.reason?.replaceAll('_', ' ') ?? 'Semántica incompatible'}</span></>
        )}
      </div>
    </div>
  )
}
