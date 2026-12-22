import { expect, test } from 'vitest'
import { files, fixedSplit, LEASE_MS, queue, type Setup } from './sim'

const setup = (change: Partial<Setup> = {}): Setup => ({
  runners: 4,
  timings: false,
  slow: new Set(),
  stopped: new Map(),
  ...change,
})
const everyTest = files.reduce((n, f) => n + f.tests, 0)
const ran = (o: { pieces: { cut: boolean; tests: number }[] }) =>
  Math.round(o.pieces.filter((p) => !p.cut).reduce((n, p) => n + p.tests, 0))

test('both sides run the whole suite, once', () => {
  for (const runners of [2, 4, 8])
    for (const timings of [true, false])
      for (const run of [fixedSplit, queue]) {
        const result = run(setup({ runners, timings }))
        expect(ran(result)).toBe(everyTest)
        expect(result.missing).toBe(0)
      }
})

test('no runner does two things at once', () => {
  for (const run of [fixedSplit, queue]) {
    const { pieces } = run(setup({ slow: new Set([1]), stopped: new Map([[2, 40_000]]) }))
    for (let lane = 0; lane < 4; lane++) {
      const mine = pieces.filter((p) => p.lane === lane).sort((a, b) => a.start - b.start)
      for (let i = 1; i < mine.length; i++)
        expect(mine[i]!.start).toBeGreaterThanOrEqual(mine[i - 1]!.end - 1e-6)
    }
  }
})

test('the fixed split is about as uneven as the benchmark run it is based on', () => {
  // Measured, with the time to start pytest: 274, 132, 115 and 90 s.
  const { pieces } = fixedSplit(setup())
  const ends = [0, 1, 2, 3].map((lane) =>
    Math.max(...pieces.filter((p) => p.lane === lane).map((p) => p.end)),
  )
  expect(ends.map((ms) => Math.round(ms / 1000))).toEqual([248, 129, 74, 83])
})

test('with timings and equal machines a fixed split is nearly as good', () => {
  const s = setup({ timings: true })
  expect(fixedSplit(s).end / queue(s).end).toBeLessThan(1.05)
})

test('the queue gives a slow machine less work', () => {
  const s = setup({ timings: true, slow: new Set([0]) })
  expect(queue(s).end).toBeLessThan(fixedSplit(s).end * 0.75)
})

test('a stopped runner loses tests in a fixed split and none in the queue', () => {
  const s = setup({ stopped: new Map([[0, 40_000]]) })
  expect(fixedSplit(s).missing).toBeGreaterThan(1000)
  const shared = queue(s)
  expect(shared.missing).toBe(0)
  expect(ran(shared)).toBe(everyTest)
  const cut = shared.pieces.find((p) => p.cut)!
  const again = shared.pieces.find((p) => p.file === cut.file && !p.cut)!
  expect(again.start).toBeGreaterThanOrEqual(40_000 + LEASE_MS)
})

test('stopping a runner does not change what happened before', () => {
  const before = queue(setup()).pieces.filter((p) => p.end <= 50_000)
  const after = queue(setup({ stopped: new Map([[1, 50_000]]) })).pieces.filter((p) => p.end < 50_000)
  expect(after).toEqual(before.filter((p) => p.end < 50_000))
})

test('with every runner stopped, the queue reports what is missing', () => {
  const all = new Map([0, 1, 2, 3].map((lane) => [lane, 10_000]))
  const result = queue(setup({ stopped: all }))
  expect(result.missing + ran(result)).toBe(everyTest)
  expect(result.missing).toBeGreaterThan(0)
})
