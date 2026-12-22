/** 850 ms, 4.2 s, 2 min 13 s. Its spaces do not break. */
export function time(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)}\u00a0ms`
  if (ms < 10_000) return `${(ms / 1000).toFixed(1)}\u00a0s`
  const s = Math.round(ms / 1000)
  if (s < 60) return `${s}\u00a0s`
  return `${Math.floor(s / 60)}\u00a0min${s % 60 ? `\u00a0${s % 60}\u00a0s` : ''}`
}

/** For an axis: 0, 30 s, 1 min, 1:30. */
export function tick(ms: number): string {
  const s = ms / 1000
  if (s === 0) return '0'
  if (s < 60) return `${s} s`
  return s % 60 ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}` : `${s / 60} min`
}

/** Round times from 0 to `total`, at most `most` steps apart. */
export function ticks(total: number, most: number): number[] {
  const step = [10, 15, 30, 60, 120, 300].map((s) => s * 1000).find((s) => total / s <= most) ?? 600_000
  return Array.from({ length: Math.floor(total / step) + 1 }, (_, i) => i * step)
}

export const count = (n: number, one: string) => `${n.toLocaleString('en')} ${one}${n === 1 ? '' : 's'}`
