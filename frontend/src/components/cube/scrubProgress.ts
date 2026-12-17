export function scrubPosition(progress: number, total: number) {
  const value = Math.max(0, Math.min(total, progress))
  const base = Math.floor(value)
  return { value, base, fraction: value - base, nearest: Math.round(value) }
}