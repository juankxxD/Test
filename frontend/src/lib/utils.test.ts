import { describe, expect, it } from 'vitest'
import {
  formatMetricName,
  formatMetricStatus,
  formatMetricThreshold,
  formatMetricValue,
  STATUS_LABELS,
  EVALUATION_STATUS_EXPLANATIONS,
} from './utils'
import { getComparisonSelectionState } from './comparison'

describe('presentation helpers', () => {
  it('translates evaluation states', () => {
    expect(STATUS_LABELS.ready).toBe('Evaluación disponible')
    expect(STATUS_LABELS.needs_review).toBe('Requiere revisión')
    expect(STATUS_LABELS.not_assessable).toBe('No evaluable')
    expect(EVALUATION_STATUS_EXPLANATIONS.ready.title).toBe('Evaluación disponible')
    expect(EVALUATION_STATUS_EXPLANATIONS.needs_review.title).toBe(
      'Requiere revisión',
    )
    expect(EVALUATION_STATUS_EXPLANATIONS.not_assessable.title).toBe(
      'Evaluación no evaluable',
    )
  })

  it('translates metric names and states', () => {
    expect(formatMetricName('shoulder_tilt')).toBe('Inclinación de hombros')
    expect(formatMetricName('pelvis_tilt')).toBe('Inclinación de pelvis')
    expect(formatMetricStatus('within_threshold')).toBe('Dentro del umbral')
    expect(formatMetricStatus('exceeds_threshold')).toBe('Supera el umbral')
    expect(formatMetricStatus('measured')).toBe('Medido')
    expect(formatMetricStatus('not_assessable')).toBe('No evaluable')
  })

  it('shows truthful values for thresholds and unavailable metrics', () => {
    expect(formatMetricThreshold(null, 'degrees')).toBe('Sin umbral configurado')
    expect(formatMetricThreshold(5, 'degrees')).toBe('5°')
    expect(formatMetricValue(null, 'not_assessable', 'degrees')).toBe('No evaluable')
    expect(formatMetricValue(null, 'measured', 'degrees')).toBe('No disponible')
  })
})

describe('comparison selection', () => {
  it('requires two evaluations', () => {
    expect(getComparisonSelectionState('', '', null, null)).toEqual({
      canCompare: false,
      message: 'Selecciona las dos evaluaciones para continuar.',
    })
  })

  it('rejects duplicate evaluation selection', () => {
    expect(
      getComparisonSelectionState('evaluation-a', 'evaluation-a', 'P-1', 'P-1').canCompare,
    ).toBe(false)
  })

  it('rejects different subjects', () => {
    expect(
      getComparisonSelectionState(
        'evaluation-a',
        'evaluation-b',
        'P-aaaaaaaaaaaaaaaa',
        'P-bbbbbbbbbbbbbbbb',
      ).canCompare,
    ).toBe(false)
  })

  it('enables valid selections from the same subject', () => {
    expect(
      getComparisonSelectionState(
        'evaluation-a',
        'evaluation-b',
        'P-aaaaaaaaaaaaaaaa',
        'P-aaaaaaaaaaaaaaaa',
      ),
    ).toEqual({
      canCompare: true,
      message: 'Las evaluaciones están listas para compararse.',
    })
  })
})
