export interface VisualOptions {
  projections: boolean
  projectionDistance: number
  arrows: boolean
  outline: boolean
  arrowColor: string
}

export const VISUAL_OPTIONS_KEY = 'cube-visual-options'
export const DEFAULT_VISUAL_OPTIONS: VisualOptions = {
  projections: true,
  projectionDistance: 3.25,
  arrows: true,
  outline: true,
  arrowColor: '#ffb700',
}

export function readVisualOptions(): VisualOptions {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(VISUAL_OPTIONS_KEY) || '{}')
    if (!value || typeof value !== 'object') return { ...DEFAULT_VISUAL_OPTIONS }
    const stored = value as Record<string, unknown>
    return {
      projections: typeof stored.projections === 'boolean' ? stored.projections : DEFAULT_VISUAL_OPTIONS.projections,
      projectionDistance: typeof stored.projectionDistance === 'number' && Number.isFinite(stored.projectionDistance)
        ? Math.min(4.5, Math.max(2, stored.projectionDistance)) : DEFAULT_VISUAL_OPTIONS.projectionDistance,
      arrows: typeof stored.arrows === 'boolean' ? stored.arrows : DEFAULT_VISUAL_OPTIONS.arrows,
      outline: typeof stored.outline === 'boolean' ? stored.outline : DEFAULT_VISUAL_OPTIONS.outline,
      arrowColor: typeof stored.arrowColor === 'string' && /^#[\da-f]{6}$/i.test(stored.arrowColor) ? stored.arrowColor : DEFAULT_VISUAL_OPTIONS.arrowColor,
    }
  } catch { return { ...DEFAULT_VISUAL_OPTIONS } }
}