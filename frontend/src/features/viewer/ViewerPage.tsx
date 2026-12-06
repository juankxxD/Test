import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowLeft,
  Minus,
  Plus,
  ScanLine,
  ShieldCheck,
  ZoomIn,
} from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { Badge, Button, Card } from '../../components/ui'
import { api, apiUrl } from '../../lib/api'
import { formatDate, VIEW_LABELS } from '../../lib/utils'
import type { EvaluationPhoto, ViewName } from '../../types/api'

const viewOrder: ViewName[] = ['front', 'left', 'back', 'right']

export function ViewerPage() {
  const { evaluationId = '' } = useParams()
  const [searchParams] = useSearchParams()
  const subjectCode = searchParams.get('subject_code') ?? ''
  const [selectedView, setSelectedView] = useState<ViewName>('front')
  const [overlayEnabled, setOverlayEnabled] = useState(true)
  const [zoom, setZoom] = useState(1)
  const [imageError, setImageError] = useState(false)
  const photos = useQuery({
    queryKey: ['evaluation-photos', evaluationId, subjectCode],
    queryFn: () => api.photos(evaluationId, subjectCode),
    enabled: Boolean(evaluationId && subjectCode),
  })
  const photo = photos.data?.photos.find((item) => item.view === selectedView)
  const verified = Boolean(photo?.image_available && photo.photo_hash_verified)
  const showOverlay = Boolean(
    verified &&
      overlayEnabled &&
      photo?.landmarks_available &&
      photo.landmarks?.length,
  )

  const setView = (view: ViewName) => {
    setSelectedView(view)
    setImageError(false)
  }

  return (
    <div className="page-stack">
      <div className="detail-back">
        <Link to={`/evaluations/${encodeURIComponent(evaluationId)}`}><ArrowLeft size={15} /> Detalle histórico</Link>
        <span>/</span><span>Visor de fotografías</span>
      </div>
      <div className="page-heading">
        <div>
          <div className="eyebrow">FOTOGRAFÍA HISTÓRICA <span>·</span> HASH VERIFICADO</div>
          <h1>Visor de landmarks</h1>
          <p>Los landmarks se muestran solo si el snapshot coincide con el hash de la fotografía.</p>
        </div>
        <Badge tone={photos.isError ? 'warning' : 'neutral'}>{subjectCode || 'Sujeto no indicado'}</Badge>
      </div>
      {!subjectCode ? <div className="inline-alert alert-warning">Falta el código del sujeto para consultar fotografías con aislamiento.</div> : null}
      {photos.error ? <div className="inline-alert alert-error">{photos.error.message}</div> : null}

      <div className="viewer-layout">
        <Card className="viewer-main-card">
          <div className="viewer-toolbar">
            <div className="view-tabs" role="tablist" aria-label="Perspectiva">
              {viewOrder.map((view) => {
                const item = photos.data?.photos.find((candidate) => candidate.view === view)
                return (
                  <button
                    className={`view-tab${selectedView === view ? ' active' : ''}`}
                    key={view}
                    type="button"
                    role="tab"
                    aria-selected={selectedView === view}
                    onClick={() => setView(view)}
                  >
                    {VIEW_LABELS[view]}
                    {item?.image_available ? <i className="view-tab-dot" /> : null}
                  </button>
                )
              })}
            </div>
            <div className="viewer-controls">
              <Button variant="outline" size="icon" aria-label="Reducir zoom" onClick={() => setZoom((value) => Math.max(1, value - 0.25))}><Minus size={16} /></Button>
              <span>{Math.round(zoom * 100)}%</span>
              <Button variant="outline" size="icon" aria-label="Aumentar zoom" onClick={() => setZoom((value) => Math.min(3, value + 0.25))}><Plus size={16} /></Button>
              <Button
                variant={overlayEnabled ? 'primary' : 'outline'}
                size="sm"
                onClick={() => setOverlayEnabled((value) => !value)}
                disabled={!photo?.landmarks_available}
              >
                <ScanLine size={15} /> Landmarks
              </Button>
            </div>
          </div>

          <div className="historical-photo-stage">
            {photos.isPending ? (
              <div className="photo-placeholder">Consultando metadatos de fotografía…</div>
            ) : !photo ? (
              <div className="photo-placeholder">No hay una fotografía registrada para esta perspectiva.</div>
            ) : !photo.image_available || imageError ? (
              <div className="photo-placeholder photo-error">
                <span><ShieldCheck size={24} /></span>
                <strong>Fotografía no disponible o no verificable</strong>
                <p>{imageError ? 'El archivo no pudo cargarse desde el endpoint protegido.' : 'La fotografía no está disponible en el almacenamiento registrado.'}</p>
              </div>
            ) : (
              <div className="historical-photo-zoom" style={{ transform: `scale(${zoom})` }}>
                <img
                  src={apiUrl(photo.photo_url)}
                  alt={`Fotografía histórica ${VIEW_LABELS[photo.view]}`}
                  onError={() => setImageError(true)}
                />
                {showOverlay ? <PhotoOverlay photo={photo} /> : null}
              </div>
            )}
          </div>
          <div className="viewer-caption">
            <div><strong>{photo ? VIEW_LABELS[photo.view] : 'Perspectiva'}</strong><span>{formatDate(photo?.captured_at)}</span></div>
            <Badge tone={verified ? 'success' : 'warning'}><ShieldCheck size={13} /> {verified ? 'Hash verificado' : 'No verificado'}</Badge>
          </div>
        </Card>

        <aside className="viewer-side">
          <Card>
            <div className="section-heading"><div><span className="eyebrow">SNAPSHOT POSE</span><h2>Landmarks guardados</h2></div><ZoomIn size={17} className="muted-icon" /></div>
            <div className="landmark-count">
              <strong>{photo?.landmarks_available ? photo.landmark_count : '—'}</strong>
              <span>{photo?.landmarks_available ? 'puntos recuperados' : 'sin snapshot disponible'}</span>
            </div>
            {photo?.landmarks_available ? (
              <div className="snapshot-facts">
                <span>Detector <b>{photo.detector_version ?? 'No registrado'}</b></span>
                <span>Hash consistente <b>{photo.pose_snapshot_available ? 'Sí' : 'No'}</b></span>
              </div>
            ) : (
              <div className="legacy-note">
                <strong>Sin landmarks históricos</strong>
                <p>{photo?.landmarks_message ?? 'Este registro no conserva un snapshot compatible.'} No se volverá a ejecutar MediaPipe sobre la fotografía.</p>
              </div>
            )}
          </Card>
          <Card>
            <div className="section-heading"><div><span className="eyebrow">LEYENDA</span><h2>Vista del overlay</h2></div></div>
            <div className="legend-row"><span className="legend-line" /><span>Conexiones guardadas</span></div>
            <div className="legend-row"><span className="legend-point" /><span>Coordenadas normalizadas</span></div>
            <p className="legend-footnote">La superposición es visualización de los datos persistidos, no un nuevo análisis de pose.</p>
          </Card>
        </aside>
      </div>
    </div>
  )
}

function PhotoOverlay({ photo }: { photo: EvaluationPhoto }) {
  const points = new Map((photo.landmarks ?? []).map((point) => [point.id, point]))
  return (
    <svg className="historical-photo-overlay" viewBox="0 0 1 1" preserveAspectRatio="none" aria-label="Landmarks guardados">
      {photo.connections.map(([startId, endId], index) => {
        const start = points.get(startId)
        const end = points.get(endId)
        if (!start || !end) return null
        return <line key={`connection-${index}`} x1={start.x} y1={start.y} x2={end.x} y2={end.y} />
      })}
      {(photo.landmarks ?? []).map((point) => (
        <circle key={point.id} cx={point.x} cy={point.y} r=".006" />
      ))}
    </svg>
  )
}
