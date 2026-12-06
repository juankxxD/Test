import { useQuery } from '@tanstack/react-query'
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Bot,
  Camera,
  Database,
  FileClock,
  Sparkles,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../../lib/api'
import { formatDate, STATUS_LABELS, statusTone } from '../../lib/utils'
import type { EvaluationStatus } from '../../types/api'
import { Badge, Button, Card } from '../../components/ui'

function StatusIndicator({
  label,
  value,
  tone,
}: {
  label: string
  value: string
  tone: 'success' | 'warning' | 'neutral' | 'info'
}) {
  return (
    <div className="status-indicator">
      <span className={`status-dot status-dot-${tone}`} />
      <div><span>{label}</span><strong>{value}</strong></div>
    </div>
  )
}

export function DashboardPage() {
  const health = useQuery({ queryKey: ['health'], queryFn: api.health })
  const evaluations = useQuery({
    queryKey: ['evaluations', 'dashboard'],
    queryFn: () => api.evaluationPage(5, 0),
  })
  const assistant = useQuery({
    queryKey: ['assistant-status'],
    queryFn: api.assistantStatus,
  })
  const embeddings = useQuery({
    queryKey: ['embedding-status'],
    queryFn: api.embeddings,
  })

  const latest = evaluations.data?.items[0]
  const error = evaluations.error ?? health.error

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <div className="eyebrow">PANEL DE CONTROL <span>·</span> ENTORNO LOCAL</div>
          <h1>Resumen general</h1>
          <p>Estado del sistema y actividad reciente de las evaluaciones.</p>
        </div>
        <Button asChild>
          <Link to="/capture"><Camera size={17} /> Iniciar evaluación</Link>
        </Button>
      </div>

      {error ? (
        <div className="inline-alert alert-error" role="alert">
          <span>{error instanceof Error ? error.message : 'No se pudieron consultar algunos datos.'}</span>
          <Button variant="outline" size="sm" onClick={() => void evaluations.refetch()}>Reintentar</Button>
        </div>
      ) : null}

      <section className="metric-grid" aria-label="Indicadores">
        <Card className="stat-card">
          <div className="stat-top"><span className="stat-icon mint"><FileClock size={19} /></span><span className="stat-caption">HISTORIAL</span></div>
          <div className="stat-value">{evaluations.isPending ? '…' : (evaluations.data?.total ?? '—')}</div>
          <div className="stat-bottom"><span>sesiones registradas</span><Link to="/history">Ver historial <ArrowRight size={13} /></Link></div>
        </Card>
        <Card className="stat-card">
          <div className="stat-top"><span className="stat-icon blue"><Camera size={19} /></span><span className="stat-caption">CÁMARA</span></div>
          <div className="stat-value">{health.data?.status === 'ok' ? 'API activa' : health.isPending ? '…' : 'Sin conexión'}</div>
          <div className="stat-bottom"><span>servicio de captura</span><span className="live-tag"><i /> Local</span></div>
        </Card>
        <Card className="stat-card">
          <div className="stat-top"><span className="stat-icon violet"><Sparkles size={19} /></span><span className="stat-caption">BÚSQUEDA IA</span></div>
          <div className="stat-value">{embeddings.data?.ready ?? '—'}</div>
          <div className="stat-bottom"><span>documentos indexados</span><Link to="/search">Explorar <ArrowRight size={13} /></Link></div>
        </Card>
        <Card className="stat-card">
          <div className="stat-top"><span className="stat-icon amber"><Bot size={19} /></span><span className="stat-caption">ASISTENTE</span></div>
          <div className="stat-value stat-value-small">{assistant.data?.available ? 'Disponible' : assistant.isPending ? '…' : 'No disponible'}</div>
          <div className="stat-bottom"><span>{assistant.data?.model ?? 'Proveedor local'}</span><Link to="/assistant">Abrir <ArrowRight size={13} /></Link></div>
        </Card>
      </section>

      <div className="dashboard-columns">
        <Card className="recent-card">
          <div className="section-heading">
            <div><span className="eyebrow">ACTIVIDAD</span><h2>Evaluaciones recientes</h2></div>
            <Button asChild variant="ghost" size="sm"><Link to="/history">Ver todo <ArrowRight size={15} /></Link></Button>
          </div>
          {evaluations.isPending ? (
            <div className="empty-state">Cargando historial…</div>
          ) : !evaluations.data?.items.length ? (
            <div className="empty-state">
              <span className="empty-icon"><FileClock size={22} /></span>
              <strong>Tu historial aparecerá aquí</strong>
              <p>Inicia una evaluación para guardar la primera sesión.</p>
              <Button asChild variant="outline" size="sm"><Link to="/capture">Nueva evaluación</Link></Button>
            </div>
          ) : (
            <div className="recent-list">
              {evaluations.data.items.map((item) => (
                <Link className="recent-row" key={item.id} to={`/evaluations/${item.id}`}>
                  <span className="recent-avatar"><Camera size={17} /></span>
                  <span className="recent-info">
                    <strong>{item.subject_code ?? 'Sujeto sin asignar'}</strong>
                    <span>{formatDate(item.evaluated_at ?? item.created_at)} <i /> {Object.keys(item.captures ?? {}).length}/4 vistas</span>
                  </span>
                  <Badge tone={statusTone(item.posture_evaluation_status) as 'success' | 'warning' | 'neutral' | 'info'}>
                    {STATUS_LABELS[item.posture_evaluation_status as EvaluationStatus] ?? 'Estado pendiente'}
                  </Badge>
                  <ArrowRight className="recent-arrow" size={16} />
                </Link>
              ))}
            </div>
          )}
        </Card>

        <Card className="system-card">
          <div className="section-heading">
            <div><span className="eyebrow">SERVICIOS LOCALES</span><h2>Estado del entorno</h2></div>
            <span className={`connection-pill ${health.data?.status === 'ok' ? 'online' : ''}`}><i /> {health.data?.status === 'ok' ? 'En línea' : 'Comprobando'}</span>
          </div>
          <div className="system-list">
            <StatusIndicator
              label="API FastAPI"
              value={health.data?.status === 'ok' ? 'Operativa' : health.isPending ? 'Comprobando' : 'No disponible'}
              tone={health.data?.status === 'ok' ? 'success' : 'warning'}
            />
            <StatusIndicator
              label="PostgreSQL + pgvector"
              value={assistant.data?.database_available ? 'Conectado' : assistant.isPending ? 'Comprobando' : 'No disponible'}
              tone={assistant.data?.database_available ? 'success' : 'warning'}
            />
            <StatusIndicator
              label={`Ollama · ${assistant.data?.model ?? 'modelo local'}`}
              value={assistant.data?.available ? 'Disponible' : assistant.isPending ? 'Comprobando' : 'No disponible'}
              tone={assistant.data?.available ? 'success' : 'neutral'}
            />
            <StatusIndicator
              label="Embeddings E5"
              value={embeddings.data ? `${embeddings.data.dimension} dimensiones` : embeddings.isPending ? 'Comprobando' : 'No disponible'}
              tone={embeddings.data ? 'success' : 'neutral'}
            />
          </div>
          {latest ? (
            <div className="last-evaluation">
              <span>Última sesión</span>
              <strong>{formatDate(latest.created_at)}</strong>
              <div>
                <Badge tone={statusTone(latest.posture_evaluation_status) as 'success' | 'warning' | 'neutral' | 'info'}>
                  {STATUS_LABELS[latest.posture_evaluation_status] ?? 'Pendiente'}
                </Badge>
                {latest.exceeded_metric_count ? (
                  <span className="small-metric"><ArrowUpRight size={14} /> {latest.exceeded_metric_count} fuera de umbral</span>
                ) : <span className="small-metric"><ArrowDownRight size={14} /> Sin alertas heurísticas registradas</span>}
              </div>
            </div>
          ) : (
            <div className="system-note"><Database size={15} /> Los servicios locales se consultan al abrir esta página.</div>
          )}
        </Card>
      </div>

      <p className="experimental-note">
        Los resultados representan observaciones geométricas experimentales. No son diagnósticos ni sustituyen una valoración profesional.
      </p>
    </div>
  )
}
