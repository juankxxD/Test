import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Bot,
  Camera,
  CheckCircle2,
  Database,
  HardDrive,
  RefreshCw,
  Sparkles,
  type LucideIcon,
} from 'lucide-react'
import { api } from '../../lib/api'
import { Badge, Button, Card } from '../../components/ui'

function ServiceRow({
  icon: Icon,
  title,
  detail,
  ready,
  loading,
}: {
  icon: LucideIcon
  title: string
  detail: string
  ready?: boolean
  loading?: boolean
}) {
  return (
    <div className="settings-service">
      <span className="settings-service-icon"><Icon size={18} /></span>
      <div className="settings-service-info"><strong>{title}</strong><span>{detail}</span></div>
      <Badge tone={loading ? 'neutral' : ready ? 'success' : 'warning'}>
        <i className={`service-state-dot${ready ? ' active' : ''}`} />
        {loading ? 'Consultando' : ready ? 'Disponible' : 'No disponible'}
      </Badge>
    </div>
  )
}

export function SettingsPage() {
  const queryClient = useQueryClient()
  const health = useQuery({ queryKey: ['health'], queryFn: api.health })
  const camera = useQuery({ queryKey: ['camera-status'], queryFn: api.cameraStatus })
  const assistant = useQuery({ queryKey: ['assistant-status'], queryFn: api.assistantStatus })
  const embeddings = useQuery({
    queryKey: ['embedding-status'],
    queryFn: api.embeddings,
    refetchInterval: (query) => query.state.data?.pending ? 2500 : false,
  })
  const generate = useMutation({
    mutationFn: () => api.generateEmbeddings(32),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['embedding-status'] })
    },
  })

  const indexed = embeddings.data?.ready ?? 0
  const total = embeddings.data?.total ?? 0
  const progress = total ? Math.round((indexed / total) * 100) : 0

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <div className="eyebrow">ENTORNO DE EJECUCIÓN <span>·</span> SERVICIOS LOCALES</div>
          <h1>Configuración y estado</h1>
          <p>Comprueba las dependencias locales antes de iniciar una sesión.</p>
        </div>
        <Button
          variant="outline"
          onClick={() => {
            void health.refetch()
            void camera.refetch()
            void assistant.refetch()
            void embeddings.refetch()
          }}
        >
          <RefreshCw size={16} /> Actualizar estado
        </Button>
      </div>

      <Card>
        <div className="section-heading"><div><span className="eyebrow">SERVICIOS</span><h2>Dependencias activas</h2></div><span className="settings-local-label"><i /> Solo localhost</span></div>
        <div className="settings-service-list">
          <ServiceRow
            icon={HardDrive}
            title="Backend FastAPI"
            detail={health.data?.status === 'ok' ? 'API local · /api/health' : health.error?.message ?? 'No se pudo consultar el servicio.'}
            ready={health.data?.status === 'ok'}
            loading={health.isPending}
          />
          <ServiceRow
            icon={Camera}
            title="ESP32-S3 y cámara"
            detail={camera.data?.cameraReady ? `Dispositivo conectado · estado ${camera.data.state ?? 'sin estado'}` : camera.error?.message ?? 'La cámara todavía no confirma disponibilidad.'}
            ready={camera.data?.cameraReady}
            loading={camera.isPending}
          />
          <ServiceRow
            icon={Database}
            title="PostgreSQL + pgvector"
            detail={assistant.data?.database_available ? 'Conexión de persistencia disponible' : assistant.data?.message ?? 'No se pudo confirmar la base de datos.'}
            ready={assistant.data?.database_available}
            loading={assistant.isPending}
          />
          <ServiceRow
            icon={Bot}
            title="Ollama local"
            detail={`${assistant.data?.model ?? 'Modelo no identificado'} · ${assistant.data?.message ?? 'Estado sin consultar'}`}
            ready={assistant.data?.available}
            loading={assistant.isPending}
          />
        </div>
      </Card>

      <div className="settings-lower-grid">
        <Card>
          <div className="section-heading"><div><span className="eyebrow">BÚSQUEDA SEMÁNTICA</span><h2>Índice de embeddings</h2></div><span className="stat-icon violet"><Sparkles size={18} /></span></div>
          {embeddings.error ? <div className="inline-alert alert-error">{embeddings.error.message}</div> : null}
          <div className="embedding-model-name">{embeddings.data?.model_name ?? 'Modelo local'}<small>revisión {embeddings.data?.model_revision ?? '—'}</small></div>
          <div className="progress-metrics">
            <div><strong>{indexed}</strong><span>listos</span></div>
            <div><strong>{embeddings.data?.pending ?? '—'}</strong><span>pendientes</span></div>
            <div><strong>{embeddings.data?.failed ?? '—'}</strong><span>fallidos</span></div>
            <div><strong>{total}</strong><span>total</span></div>
          </div>
          <div className="progress-track" aria-label={`${progress}% indexado`}><span style={{ width: `${progress}%` }} /></div>
          <div className="progress-caption"><span>{embeddings.data?.dimension ?? '—'} dimensiones · CPU local</span><span>{progress}%</span></div>
          {generate.error ? <div className="inline-alert alert-error">{generate.error.message}</div> : null}
          <Button
            className="settings-action"
            variant="outline"
            onClick={() => generate.mutate()}
            disabled={generate.isPending || embeddings.isPending || (embeddings.data?.pending ?? 0) === 0}
          >
            <RefreshCw size={15} className={generate.isPending ? 'spin' : ''} />
            {generate.isPending ? 'Iniciando indexación…' : 'Indexar pendientes'}
          </Button>
          <p className="settings-footnote">La generación es idempotente y se ejecuta por lotes moderados; no modifica reportes ni observaciones.</p>
        </Card>
        <Card className="privacy-settings-card">
          <div className="section-heading"><div><span className="eyebrow">PRIVACIDAD</span><h2>Uso local</h2></div><span className="stat-icon mint"><CheckCircle2 size={18} /></span></div>
          <div className="privacy-setting-list">
            <div><strong>Datos personales</strong><span>Evita almacenar nombres o información de contacto; utiliza pseudónimos.</span></div>
            <div><strong>Fotos y reportes</strong><span>Se conservan en almacenamiento local y se sirven mediante endpoints autorizados.</span></div>
            <div><strong>Modelos IA</strong><span>Embeddings y generación configurados para ejecución local.</span></div>
            <div><strong>Autenticación</strong><Badge tone="warning">No habilitada</Badge></div>
          </div>
          <div className="privacy-warning">Esta aplicación es un prototipo local de un solo entorno; no está preparada para exposición pública o multiusuario.</div>
        </Card>
      </div>
    </div>
  )
}
