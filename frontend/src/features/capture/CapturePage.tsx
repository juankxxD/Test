import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertCircle,
  Camera,
  Check,
  CircleHelp,
  Copy,
  LoaderCircle,
  RotateCcw,
  Trash2,
} from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../../lib/api'
import { VIEW_LABELS, isPseudonym } from '../../lib/utils'
import type { CameraPose, EvaluationDetail, PoseLandmark, ViewName } from '../../types/api'
import { Badge, Button, Card, ConfirmDialog, Field, SelectField } from '../../components/ui'

const viewOrder: ViewName[] = ['front', 'left', 'back', 'right']
const stabilityIds = [11, 12, 23, 24, 25, 26, 27, 28]
const requiredStableSamples = 3
const stableMovementThreshold = 0.03

function stablePose(
  landmarks: PoseLandmark[],
  previous: Map<number, PoseLandmark> | null,
) {
  const points = new Map(landmarks.map((point) => [point.id, point]))
  const current = new Map(
    stabilityIds
      .map((id) => [id, points.get(id)] as const)
      .filter((entry): entry is readonly [number, PoseLandmark] => Boolean(entry[1])),
  )
  if (current.size !== stabilityIds.length) return { stable: false, current }
  if (!previous) return { stable: true, current }
  const stable = stabilityIds.every((id) => {
    const point = current.get(id)
    const prior = previous.get(id)
    return Boolean(
      point &&
        prior &&
        Math.max(Math.abs(point.x - prior.x), Math.abs(point.y - prior.y)) <=
          stableMovementThreshold,
    )
  })
  return { stable, current }
}

function LiveOverlay({ pose }: { pose?: CameraPose }) {
  if (!pose?.pose_detected) return null
  const points = new Map(pose.landmarks.map((point) => [point.id, point]))
  return (
    <svg className="live-overlay" viewBox="0 0 1 1" preserveAspectRatio="none" aria-hidden="true">
      {pose.connections.map(([startId, endId], index) => {
        const start = points.get(startId)
        const end = points.get(endId)
        if (!start || !end) return null
        return (
          <line
            key={`line-${index}`}
            x1={start.x}
            y1={start.y}
            x2={end.x}
            y2={end.y}
            className="pose-line"
          />
        )
      })}
      {pose.landmarks.map((point) => (
        <circle key={point.id} cx={point.x} cy={point.y} r=".006" className="pose-point" />
      ))}
    </svg>
  )
}

export function CapturePage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [subjectCode, setSubjectCode] = useState('')
  const [subjectMode, setSubjectMode] = useState<'new' | 'existing'>('new')
  const [copied, setCopied] = useState(false)
  const [streamNonce, setStreamNonce] = useState(0)
  const [streamStatus, setStreamStatus] = useState<
    'connecting' | 'available' | 'reconnecting' | 'unavailable'
  >('connecting')
  const [session, setSession] = useState<EvaluationDetail | null>(null)
  const [stableSamples, setStableSamples] = useState(0)
  const [deviceWarning, setDeviceWarning] = useState('')
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [captureSoundStatus, setCaptureSoundStatus] = useState(
    'El aviso sonoro se activará al iniciar la evaluación.',
  )
  const captureAudioContext = useRef<AudioContext | null>(null)
  const previousPoints = useRef<Map<number, PoseLandmark> | null>(null)
  const stableCount = useRef(0)
  const captureTriggered = useRef(false)
  const active = Boolean(session && session.status !== 'completed' && session.next_view)

  const camera = useQuery({
    queryKey: ['camera-status'],
    queryFn: api.cameraStatus,
    refetchInterval: active ? 5000 : 15000,
    retry: false,
  })
  const pose = useQuery({
    queryKey: ['camera-pose'],
    queryFn: api.cameraPose,
    enabled: active,
    refetchInterval: active ? (camera.data?.cameraReady ? 2000 : 10000) : false,
    retry: false,
  })
  const subjects = useQuery({
    queryKey: ['subjects'],
    queryFn: () => api.subjects(500, 0),
  })

  useEffect(() => {
    if (!active) {
      setStreamStatus('connecting')
      return
    }
    if (!camera.data?.cameraReady) {
      setStreamStatus('reconnecting')
    }
  }, [active, camera.data?.cameraReady])

  useEffect(() => {
    if (!active || streamStatus === 'available') {
      return
    }
    const timer = window.setTimeout(() => {
      setStreamStatus('connecting')
      setStreamNonce((value) => value + 1)
    }, 4000)
    return () => window.clearTimeout(timer)
  }, [active, streamStatus, streamNonce])

  const notifyDeviceState = async (state: string) => {
    try {
      await api.cameraState(state)
      setDeviceWarning('')
    } catch (error) {
      const message =
        error instanceof ApiError
          ? error.message
          : 'El dispositivo no confirmó el cambio de estado/LED.'
      setDeviceWarning(message)
    }
  }

  const enableCaptureSound = async () => {
    const AudioContextConstructor =
      window.AudioContext ??
      (window as Window & { webkitAudioContext?: typeof AudioContext })
        .webkitAudioContext
    if (!AudioContextConstructor) {
      setCaptureSoundStatus(
        'El navegador no admite el aviso sonoro; las fotos seguirán capturándose.',
      )
      return false
    }
    try {
      if (!captureAudioContext.current) {
        captureAudioContext.current = new AudioContextConstructor()
      }
      if (captureAudioContext.current.state === 'suspended') {
        await captureAudioContext.current.resume()
      }
      const enabled = captureAudioContext.current.state === 'running'
      setCaptureSoundStatus(
        enabled
          ? 'Aviso sonoro activado para cada foto guardada.'
          : 'No se pudo activar el aviso sonoro; las fotos seguirán capturándose.',
      )
      return enabled
    } catch {
      setCaptureSoundStatus(
        'No se pudo activar el aviso sonoro; las fotos seguirán capturándose.',
      )
      return false
    }
  }

  const playCaptureSound = async () => {
    const context = captureAudioContext.current
    if (!context) return
    try {
      if (context.state === 'suspended') {
        await context.resume()
      }
      if (context.state !== 'running') return
      const now = context.currentTime
      const oscillator = context.createOscillator()
      const gain = context.createGain()
      oscillator.type = 'sine'
      oscillator.frequency.setValueAtTime(880, now)
      gain.gain.setValueAtTime(0.0001, now)
      gain.gain.exponentialRampToValueAtTime(0.12, now + 0.015)
      gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.18)
      oscillator.connect(gain)
      gain.connect(context.destination)
      oscillator.start(now)
      oscillator.stop(now + 0.19)
    } catch {
      setCaptureSoundStatus(
        'No se pudo reproducir el aviso sonoro; las fotos seguirán capturándose.',
      )
    }
  }

  const start = useMutation({
    onMutate: async () => {
      await enableCaptureSound()
    },
    mutationFn: () => {
      const normalized = subjectCode.trim()
      if (subjectMode === 'existing') {
        if (!isPseudonym(normalized)) {
          throw new Error('Selecciona un sujeto existente válido.')
        }
        return api.createEvaluation(normalized)
      }
      return api.createEvaluation()
    },
    onSuccess: async (created) => {
      setSession(created)
      stableCount.current = 0
      previousPoints.current = null
      setStableSamples(0)
      await notifyDeviceState('processing')
      await queryClient.invalidateQueries({ queryKey: ['evaluations'] })
    },
  })

  const capture = useMutation({
    mutationFn: ({ current, view }: { current: EvaluationDetail; view: ViewName }) =>
      api.captureView(current.id, view),
    onMutate: async () => {
      await notifyDeviceState('capturing')
    },
    onSuccess: async (result) => {
      await playCaptureSound()
      setSession(result)
      stableCount.current = 0
      previousPoints.current = null
      setStableSamples(0)
      await notifyDeviceState(result.status === 'completed' ? 'completed' : 'processing')
      if (result.capture_session_complete) {
        try {
          const detail = await api.evaluation(result.id)
          setSession(detail)
          await queryClient.invalidateQueries({ queryKey: ['evaluations'] })
          navigate(`/evaluations/${encodeURIComponent(detail.id)}`)
        } catch {
          setSession(result)
          setDeviceWarning('Las cuatro fotos se guardaron, pero no se pudo cargar el informe. Consulta el historial para reintentar.')
        }
      } else {
        await queryClient.invalidateQueries({ queryKey: ['evaluations'] })
      }
    },
    onError: async (error) => {
      await notifyDeviceState('error')
      setDeviceWarning(
        error instanceof Error ? error.message : 'No se pudo guardar la captura.',
      )
    },
    onSettled: () => {
      captureTriggered.current = false
    },
  })
  const captureIsPending = capture.isPending
  const captureView = capture.mutate

  useEffect(() => {
    const data = pose.data
    const nextView = session?.next_view
    if (!active || !data || !nextView || captureIsPending || !session) return
    if (!data.readiness?.ready || data.orientation !== nextView) {
      stableCount.current = 0
      previousPoints.current = null
      captureTriggered.current = false
      setStableSamples(0)
      return
    }

    const result = stablePose(data.landmarks, previousPoints.current)
    previousPoints.current = result.current
    stableCount.current = result.stable ? stableCount.current + 1 : 1
    setStableSamples(stableCount.current)
    if (stableCount.current >= requiredStableSamples && !captureTriggered.current) {
      captureTriggered.current = true
      captureView({ current: session, view: nextView })
    }
  }, [active, captureIsPending, captureView, pose.data, session])

  const currentView = session?.next_view
  const error = start.error ?? camera.error ?? pose.error

  const captureManually = () => {
    if (!session || !currentView || pose.data?.orientation !== currentView) return
    capture.mutate({ current: session, view: currentView })
  }

  const removeSession = async () => {
    if (!session) return
    try {
      await api.deleteEvaluation(session.id)
      setSession(null)
      stableCount.current = 0
      previousPoints.current = null
      await notifyDeviceState('waiting')
      await queryClient.invalidateQueries({ queryKey: ['evaluations'] })
    } catch (deleteError) {
      setDeviceWarning(deleteError instanceof Error ? deleteError.message : 'No se pudo eliminar la sesión.')
    }
  }

  return (
    <div className="page-stack">
      <div className="page-heading">
        <div>
          <div className="eyebrow">CAPTURA GUIADA <span>·</span> 4 PERSPECTIVAS</div>
          <h1>Nueva evaluación</h1>
          <p>Captura en secuencia; la preparación del encuadre no implica una postura correcta.</p>
        </div>
        {session ? (
          <Button variant="outline" onClick={() => setDeleteOpen(true)} disabled={capture.isPending}>
            <Trash2 size={16} /> Cancelar sesión
          </Button>
        ) : null}
      </div>

      {error ? (
        <div className="inline-alert alert-error" role="alert">
          <AlertCircle size={17} />
          <span>{error instanceof Error ? error.message : 'No se pudo consultar el servicio.'}</span>
          {camera.isError ? <Button size="sm" variant="outline" onClick={() => void camera.refetch()}>Reintentar</Button> : null}
        </div>
      ) : null}

      <div className="capture-layout">
        <div className="capture-main">
          {!session ? (
            <Card className="capture-start-card">
              <span className="capture-start-icon"><Camera size={24} /></span>
              <div>
                <h2>Preparar una sesión</h2>
                <p>Por defecto se crea un sujeto nuevo y se genera su código automáticamente. No uses nombres ni datos personales.</p>
              </div>
              <div className="subject-mode-switch" role="radiogroup" aria-label="Modo de sujeto">
                <button
                  type="button"
                  role="radio"
                  aria-checked={subjectMode === 'new'}
                  className={subjectMode === 'new' ? 'active' : ''}
                  onClick={() => {
                    setSubjectMode('new')
                    setSubjectCode('')
                  }}
                >
                  Crear nuevo sujeto automáticamente
                </button>
                <button
                  type="button"
                  role="radio"
                  aria-checked={subjectMode === 'existing'}
                  className={subjectMode === 'existing' ? 'active' : ''}
                  onClick={() => setSubjectMode('existing')}
                >
                  Usar sujeto existente
                </button>
              </div>
              {subjectMode === 'existing' ? (
                <Field
                  label="Sujeto existente"
                  htmlFor="existing-subject"
                  hint="Solo se reutilizan códigos pseudónimos registrados explícitamente."
                  error={
                    subjects.isError
                      ? 'No se pudo cargar la lista de sujetos existentes.'
                      : subjects.data?.items.length === 0
                        ? 'Todavía no hay sujetos registrados.'
                        : undefined
                  }
                >
                  <SelectField
                    id="existing-subject"
                    value={subjectCode}
                    onValueChange={setSubjectCode}
                    options={(subjects.data?.items ?? []).map((subject) => ({
                      value: subject.subject_code,
                      label: subject.subject_code,
                    }))}
                    placeholder={subjects.isPending ? 'Cargando sujetos…' : 'Selecciona un pseudónimo'}
                    disabled={subjects.isPending || Boolean(subjects.error)}
                  />
                </Field>
              ) : (
                <div className="generated-subject-note">
                  El código se generará en el servidor con formato <strong>P-</strong> seguido de 16 caracteres hexadecimales.
                </div>
              )}
              <div className="capture-sound-status" aria-live="polite">
                {captureSoundStatus}
              </div>
              <Button
                onClick={() => start.mutate()}
                disabled={
                  start.isPending ||
                  (subjectMode === 'existing' && !isPseudonym(subjectCode.trim()))
                }
              >
                {start.isPending ? <LoaderCircle className="spin" size={17} /> : <Camera size={17} />}
                Crear sesión y comenzar
              </Button>
            </Card>
          ) : (
            <Card className="camera-card">
              <div className="camera-card-header">
                <div>
                  <div className="camera-live-label"><i /> {camera.data?.cameraReady ? 'CÁMARA CONECTADA' : 'CÁMARA NO CONFIRMADA'}</div>
                  <h2>{currentView ? `Captura ${VIEW_LABELS[currentView]}` : 'Sesión completada'}</h2>
                  <p>{session.guidance ?? 'Se han recibido las cuatro perspectivas.'}</p>
                </div>
                <Badge tone={camera.data?.cameraReady ? 'success' : 'warning'}>
                  {camera.data?.cameraReady ? 'ESP32 conectada' : 'Esperando ESP32'}
                </Badge>
              </div>
              <div className="camera-stage">
                {active ? (
                  <>
                    {streamStatus === 'available' || streamStatus === 'connecting' ? (
                      <img
                        key={streamNonce}
                        className="camera-feed"
                        src={`${api.cameraStreamUrl()}${streamNonce ? `?retry=${streamNonce}` : ''}`}
                        alt="Vista en directo de la cámara ESP32"
                        onLoad={() => setStreamStatus('available')}
                        onError={() => setStreamStatus('unavailable')}
                      />
                    ) : (
                      <div className="camera-stream-state" role="status">
                        <LoaderCircle className="spin" size={22} />
                        <strong>
                          {streamStatus === 'unavailable'
                            ? 'Cámara temporalmente no disponible'
                            : streamStatus === 'reconnecting'
                              ? 'Reconectando con la cámara'
                              : 'Conectando con la cámara'}
                        </strong>
                        <p>El vídeo anterior no se mostrará como una transmisión en directo.</p>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => {
                            setStreamStatus('connecting')
                            setStreamNonce((value) => value + 1)
                          }}
                        >
                          Reintentar ahora
                        </Button>
                      </div>
                    )}
                    {streamStatus === 'available' ? <LiveOverlay pose={pose.data} /> : null}
                    {streamStatus === 'available' && !pose.data?.pose_detected ? (
                      <div className="camera-overlay-message">
                        {pose.isError ? 'No se pudo obtener la detección de pose.' : 'Esperando imagen y detección de landmarks…'}
                      </div>
                    ) : null}
                    <div className="camera-overlay-corner"><span /><span /><span /><span /></div>
                  </>
                ) : (
                  <div className="camera-complete">
                    <span><Check size={26} /></span>
                    <strong>Captura completada</strong>
                    <p>La sesión está lista para consultarse en el historial.</p>
                  </div>
                )}
              </div>
              <div className="camera-controls">
                <div className="capture-guidance">
                  {capture.isPending ? (
                    <><LoaderCircle className="spin" size={16} /> Guardando fotografía…</>
                  ) : currentView && pose.data?.readiness?.ready && pose.data.orientation === currentView ? (
                    <><span className="ready-indicator" /> Encuadre listo · mantente quieto ({stableSamples}/{requiredStableSamples})</>
                  ) : currentView ? (
                    <><CircleHelp size={16} /> {pose.data?.readiness?.message ?? 'Colócate frente a la cámara y sigue la orientación solicitada.'}</>
                  ) : (
                    <><Check size={16} /> Cuatro vistas recibidas.</>
                  )}
                </div>
                {active ? (
                  <Button
                    variant="outline"
                    onClick={captureManually}
                    disabled={
                      capture.isPending ||
                      !currentView ||
                      pose.data?.orientation !== currentView
                    }
                  >
                    {capture.isPending ? <LoaderCircle className="spin" size={16} /> : <Camera size={16} />}
                    Capturar ahora
                  </Button>
                ) : null}
              </div>
              <div className="capture-sound-status" aria-live="polite">
                {captureSoundStatus}
              </div>
              {deviceWarning ? <div className="inline-alert alert-warning"><AlertCircle size={16} />{deviceWarning}</div> : null}
            </Card>
          )}

          <Card className="orientation-card">
            <div className="section-heading">
              <div><span className="eyebrow">SECUENCIA DE CAPTURA</span><h2>Cuatro perspectivas</h2></div>
              <span className="sequence-count">{session ? Object.keys(session.captures ?? {}).length : 0} / 4</span>
            </div>
            <div className="orientation-steps">
              {viewOrder.map((view, index) => {
                const done = Boolean(session?.captures?.[view])
                const current = currentView === view
                return (
                  <div className={`orientation-step${done ? ' done' : ''}${current ? ' current' : ''}`} key={view}>
                    <span className="step-marker">{done ? <Check size={15} /> : String(index + 1).padStart(2, '0')}</span>
                    <span>{VIEW_LABELS[view]}</span>
                  </div>
                )
              })}
            </div>
          </Card>
        </div>

        <aside className="capture-aside">
          <Card>
            <div className="section-heading"><div><span className="eyebrow">ESTADO</span><h2>Sesión actual</h2></div><RotateCcw size={17} className="muted-icon" /></div>
            <div className="session-facts">
              <div>
                <span>Sujeto</span>
                <div className="subject-code-row">
                  <strong>{session?.subject_code ?? (session ? 'Pseudónimo en asignación' : 'Sin sesión')}</strong>
                  {session?.subject_code ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label="Copiar código pseudónimo"
                      onClick={async () => {
                        await navigator.clipboard?.writeText(session.subject_code!)
                        setCopied(true)
                        window.setTimeout(() => setCopied(false), 2000)
                      }}
                    >
                      <Copy size={14} />
                    </Button>
                  ) : null}
                </div>
                {copied ? <small>Código copiado</small> : session?.subject_code ? <small>Conserva este código para futuras evaluaciones.</small> : null}
              </div>
              <div><span>Estado</span><strong>{session?.status === 'completed' ? 'Completada' : session ? 'En captura' : 'Pendiente'}</strong></div>
              <div><span>Perspectiva activa</span><strong>{currentView ? VIEW_LABELS[currentView] : '—'}</strong></div>
            </div>
          </Card>
          <Card className="guidance-card">
            <span className="guidance-icon"><CircleHelp size={18} /></span>
            <strong>Consejos de captura</strong>
            <ul>
              <li>Coloca la cámara en un espacio estable y bien iluminado.</li>
              <li>Mantén el cuerpo completo dentro del encuadre.</li>
              <li>Gira solo cuando se solicite la siguiente perspectiva.</li>
            </ul>
            <p>“Lista para capturar” describe estabilidad y encuadre, no una valoración postural.</p>
          </Card>
        </aside>
      </div>

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title="Cancelar sesión"
        description="Se eliminarán la evaluación en curso y sus fotografías asociadas."
        confirmLabel="Eliminar sesión"
        destructive
        onConfirm={() => void removeSession()}
      />
    </div>
  )
}
