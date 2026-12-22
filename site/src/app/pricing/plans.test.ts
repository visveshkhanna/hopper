import { expect, test } from 'vitest'
import { estimate, quote } from './plans'

test.each([
  [0, 'Free', 0],
  [200, 'Free', 0],
  [201, 'Team', 29],
  [2000, 'Team', 29],
  [2001, 'Scale', 99],
  [10000, 'Scale', 99],
  [10001, 'Scale', 99.01],
  [11000, 'Scale', 107],
  [12500, 'Scale', 119],
] as const)('%i builds', (builds, plan, cost) => {
  expect(quote(builds, false)).toEqual({ plan, cost })
})

test('each configuration counts once per run over 30 days', () => {
  expect(estimate(2, 5, false)).toEqual({ builds: 300, plan: 'Team', cost: 29 })
  expect(estimate(100, 5, true)).toEqual({ builds: 15000, plan: 'Public', cost: 0 })
})
test.each([
  [-1, 1],
  [1, 0],
  [1.5, 1],
  [1, NaN],
  [Number.MAX_SAFE_INTEGER, 2],
])('invalid input %i, %i', (runs, configurations) => {
  expect(estimate(runs, configurations, false)).toBeNull()
})
