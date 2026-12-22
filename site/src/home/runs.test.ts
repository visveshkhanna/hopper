import { expect, test } from 'vitest'
import { groups, overall } from './runs'

test('the page’s claims match its data', () => {
  expect(groups.map(overall)).toEqual([-17, -21, -42])
  const runs = groups.flatMap((g) => g.runs)
  expect(runs).toHaveLength(12)
  expect(runs.filter((r) => r.queue > r.split)).toHaveLength(2)
})
