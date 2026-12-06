export function getComparisonSelectionState(
  olderId: string,
  newerId: string,
  olderSubject: string | null | undefined,
  newerSubject: string | null | undefined,
) {
  if (!olderId || !newerId) {
    return {
      canCompare: false,
      message: 'Selecciona las dos evaluaciones para continuar.',
    }
  }
  if (olderId === newerId) {
    return {
      canCompare: false,
      message: 'Las dos selecciones corresponden a la misma evaluación.',
    }
  }
  if (!olderSubject || !newerSubject) {
    return {
      canCompare: false,
      message: 'Las evaluaciones seleccionadas no tienen sujeto disponible.',
    }
  }
  if (olderSubject !== newerSubject) {
    return {
      canCompare: false,
      message:
        'Estas evaluaciones pertenecen a sujetos diferentes y no se pueden comparar.',
    }
  }
  return {
    canCompare: true,
    message: 'Las evaluaciones están listas para compararse.',
  }
}
