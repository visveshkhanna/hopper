// Every benchmark run made with one version of the plugin, none left out.
// Seconds from the first pytest start to the last pytest end, 4 runners a side.

export interface Run {
  id: number
  split: number
  queue: number
}
export interface Group {
  name: string
  note: string
  runs: Run[]
}

const run = (id: number, split: number, queue: number): Run => ({ id, split, queue })

export const groups: Group[] = [
  {
    name: 'sympy',
    note: '13,657 tests, past timings known',
    runs: [
      run(50894352032, 539, 366),
      run(50894372878, 385, 416),
      run(50896603024, 526, 442),
      run(50896635959, 433, 369),
      run(50896669603, 551, 417),
      run(50896701257, 533, 456),
    ],
  },
  {
    name: 'scikit-learn',
    note: '54,364 tests, past timings known',
    runs: [
      run(50896620022, 291, 200),
      run(50896652974, 155, 192),
      run(50896684678, 205, 154),
      run(50896719232, 263, 176),
    ],
  },
  {
    name: 'scikit-learn, first run',
    note: 'the same tests, no past timings',
    runs: [run(50894313520, 377, 171), run(50894329666, 256, 195)],
  },
]

export const change = (split: number, queue: number) => Math.round((queue / split - 1) * 100)

/** The change in total time over a group's runs. */
export const overall = (g: Group) =>
  change(
    g.runs.reduce((n, r) => n + r.split, 0),
    g.runs.reduce((n, r) => n + r.queue, 0),
  )
