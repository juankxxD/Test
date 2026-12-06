import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'
import type { EvaluationStatus, ViewName } from '../types/api'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export const VIEW_LABELS: Record<ViewName, string> = {
  front: 'Frontal',
  left: 'Perfil izquierdo',
  back: 'Espalda',
  right: 'Perfil derecho',
}

export const STATUS_LABELS: Record<EvaluationStatus, string> = {
  ready: 'Evaluación disponible',
  needs_review: 'Requiere revisión',
  not_assessable: 'No evaluable',
}

export const METRIC_STATUS_LABELS: Record<string, string> = {
  within_threshold: 'Dentro del umbral',
  exceeds_threshold: 'Supera el umbral',
  measured: 'Medido',
  not_assessable: 'No evaluable',
}

export const METRIC_LABELS: Record<string, string> = {
  shoulder_tilt: 'Inclinación de hombros',
  pelvis_tilt: 'Inclinación de pelvis',
  shoulder_to_hip_asymmetry: 'Diferencia hombro-cadera',
  hip_to_knee_asymmetry: 'Diferencia cadera-rodilla',
  knee_to_ankle_asymmetry: 'Diferencia rodilla-tobillo',
  profile_ear_alignment: 'Alineación de oreja respecto al tobillo',
  profile_shoulder_alignment: 'Alineación de hombro respecto al tobillo',
  profile_hip_alignment: 'Alineación de cadera respecto al tobillo',
  profile_knee_alignment: 'Alineación de rodilla respecto al tobillo',
  profile_ear_to_shoulder_angle: 'Ángulo oreja-hombro',
  profile_shoulder_to_hip_angle: 'Ángulo hombro-cadera',
  profile_hip_to_knee_angle: 'Ángulo cadera-rodilla',
  profile_knee_to_ankle_angle: 'Ángulo rodilla-tobillo',
}

export const EVALUATION_STATUS_EXPLANATIONS: Record<
  EvaluationStatus,
  { title: string; description: string }
> = {
  needs_review: {
    title: 'Requiere revisión',
    description:
      'Una o más mediciones superaron los umbrales geométricos configurados. Conviene revisar las perspectivas y mediciones señaladas. Esto no representa un diagnóstico médico ni confirma una alteración postural.',
  },
  ready: {
    title: 'Evaluación disponible',
    description:
      'Las mediciones cuentan con información suficiente para presentar resultados geométricos. Esto no significa necesariamente que todas las mediciones estén dentro de los umbrales.',
  },
  not_assessable: {
    title: 'Evaluación no evaluable',
    description:
      'No se dispone de información suficiente para interpretar esta evaluación. Algunas perspectivas o mediciones pueden no haberse podido calcular.',
  },
}

export const METRIC_STATUS_DESCRIPTIONS: Record<string, string> = {
  within_threshold:
    'El valor calculado se encuentra dentro del límite heurístico configurado.',
  exceeds_threshold:
    'El valor calculado supera el límite heurístico establecido. Se recomienda revisar la perspectiva correspondiente.',
  measured:
    'Se obtuvo un valor geométrico, pero esta métrica no tiene un umbral configurado. Se presenta únicamente como información descriptiva.',
  not_assessable:
    'No fue posible obtener una medición suficientemente confiable.',
}

export function formatDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'Fecha no disponible'
    : new Intl.DateTimeFormat('es', {
        dateStyle: 'medium',
        timeStyle: 'short',
      }).format(date)
}

export function formatMetric(value: number | null | undefined, unit?: string) {
  if (value === null || value === undefined || !Number.isFinite(value)) return 'No disponible'
  const formatted = new Intl.NumberFormat('es', {
    maximumFractionDigits: 2,
  }).format(value)
  if (unit === 'degrees') return `${formatted}°`
  return unit ? `${formatted} ${unit}` : formatted
}

export function formatMetricName(name: string, details?: Record<string, unknown>) {
  const label =
    details && typeof details.label === 'string' && details.label.trim()
      ? details.label
      : METRIC_LABELS[name]
  return label ?? name
}

export function formatMetricStatus(status: string) {
  return METRIC_STATUS_LABELS[status] ?? 'Estado no identificado'
}

export function formatMetricThreshold(
  threshold: number | null | undefined,
  unit?: string,
) {
  if (threshold === null || threshold === undefined) {
    return 'Sin umbral configurado'
  }
  return formatMetric(threshold, unit)
}

export function formatMetricValue(
  value: number | null | undefined,
  status: string,
  unit?: string,
) {
  if (status === 'not_assessable') return 'No evaluable'
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return 'No disponible'
  }
  return formatMetric(value, unit)
}

export function statusTone(status?: string) {
  if (status === 'ready' || status === 'within_threshold') return 'success'
  if (status === 'needs_review' || status === 'exceeds_threshold') return 'warning'
  if (status === 'not_assessable') return 'neutral'
  return 'info'
}

export function isPseudonym(value: string) {
  return /^P-[0-9a-f]{16}$/.test(value)
}
