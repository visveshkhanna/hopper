// The race on the home page: one suite, run once as a fixed split and once
// through a queue. Pure functions of the setup, so the page can jump to any
// moment and a change (a runner stopped at 40 s) leaves the past as it was.

import suite from './suite.json' with { type: 'json' }

export interface SuiteFile {
  path: string
  tests: number
  /** Time its tests took on one of GitHub's runners. */
  ms: number
}

/** scikit-learn 1.10.0 in collection order, as recorded in benchmark run 51061089342. */
export const files: SuiteFile[] = (suite as [string, number, number][]).map(([path, tests, ms]) => ({
  path,
  tests,
  ms: Math.max(ms, 1),
}))

/** GitHub's machines differ by up to about this much within one benchmark run. */
export const SLOW = 2
/** How long a runner can be silent before its files go to the others. */
export const LEASE_MS = 30_000

export interface Setup {
  runners: number
  /** Whether both sides know how long each file took last time. */
  timings: boolean
  slow: ReadonlySet<number>
  /** When each stopped runner stopped. */
  stopped: ReadonlyMap<number, number>
}

export interface Piece {
  file: number
  lane: number
  start: number
  /** When it finished, or when its runner stopped. */
  end: number
  /** Its runner stopped before the end. */
  cut: boolean
  tests: number
}

export interface Outcome {
  pieces: Piece[]
  /** When the last piece ended. */
  end: number
  /** Tests nobody ran. */
  missing: number
}

const pace = (setup: Setup, lane: number) => (setup.slow.has(lane) ? SLOW : 1)

/** What a planner expects a file to cost. Without timings, every test counts the same. */
const weight = (setup: Setup, f: SuiteFile) => (setup.timings ? f.ms : f.tests)

/**
 * pytest-split's default: cut the suite, in order, into parts of equal
 * expected time. It cuts between tests, so a file can straddle two parts.
 */
export function fixedSplit(setup: Setup, suite: SuiteFile[] = files): Outcome {
  const total = suite.reduce((n, f) => n + weight(setup, f), 0)
  const share = total / setup.runners
  const clock = Array.from({ length: setup.runners }, () => 0)
  const pieces: Piece[] = []
  let missing = 0
  let before = 0
  suite.forEach((f, file) => {
    const w = weight(setup, f)
    for (let lane = Math.floor(before / share); lane < setup.runners && lane * share < before + w; lane++) {
      const part = (Math.min(before + w, (lane + 1) * share) - Math.max(before, lane * share)) / w
      if (part < 1e-9) continue
      const start = clock[lane]!
      const end = start + f.ms * part * pace(setup, lane)
      clock[lane] = end
      const stop = setup.stopped.get(lane) ?? Number.POSITIVE_INFINITY
      const tests = f.tests * part
      if (end > stop) missing += tests * (1 - Math.max(0, stop - start) / (end - start))
      if (start < stop) pieces.push({ file, lane, start, end: Math.min(end, stop), cut: end > stop, tests })
    }
    before += w
  })
  return { pieces, end: Math.max(0, ...pieces.map((p) => p.end)), missing: Math.round(missing) }
}

/** Hopper: whoever is free takes the longest file left. A stopped runner's file goes back after its lease. */
export function queue(setup: Setup, suite: SuiteFile[] = files): Outcome {
  const waiting = suite.map((_, i) => ({ file: i, from: 0 }))
  waiting.sort((a, b) => weight(setup, suite[b.file]!) - weight(setup, suite[a.file]!))
  const free = new Map(Array.from({ length: setup.runners }, (_, lane) => [lane, 0]))
  const pieces: Piece[] = []
  while (waiting.length > 0 && free.size > 0) {
    const [lane, now] = [...free].reduce((a, b) => (b[1] < a[1] ? b : a))
    const stop = setup.stopped.get(lane) ?? Number.POSITIVE_INFINITY
    if (now >= stop) {
      free.delete(lane)
      continue
    }
    const next = waiting.findIndex((w) => w.from <= now)
    if (next < 0) {
      // Everything left is held by a runner that stopped. Wait for a lease to run out.
      free.set(lane, Math.min(...waiting.map((w) => w.from)))
      continue
    }
    const { file } = waiting[next]!
    waiting.splice(next, 1)
    const f = suite[file]!
    const end = now + f.ms * pace(setup, lane)
    pieces.push({ file, lane, start: now, end: Math.min(end, stop), cut: end > stop, tests: f.tests })
    if (end > stop) {
      waiting.unshift({ file, from: stop + LEASE_MS })
      free.delete(lane)
    } else free.set(lane, end)
  }
  return {
    pieces,
    end: Math.max(0, ...pieces.map((p) => p.end)),
    missing: waiting.reduce((n, w) => n + suite[w.file]!.tests, 0),
  }
}
