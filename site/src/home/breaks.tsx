'use client'

import { type KeyboardEvent, useRef, useState } from 'react'

// Output of the real plugin on a 45-test example suite. Only cut, never reworded.
const cases = [
  {
    name: 'A runner dies',
    text: 'Its files go back in the queue after 30 seconds of silence, and another runner takes them. Here runner 2 was killed partway through a file, and runner 1 finished the suite.',
    exit: 0,
    output: `collected 45 items

tests/test_users.py .........                            [ 20%]
tests/test_search.py ......                              [ 33%]
tests/test_emails.py .....                               [ 44%]
tests/test_stock.py .....                                [ 55%]
tests/test_checkout.py ............                      [ 82%]
tests/test_cart.py ........                              [100%]
---------------------------- hopper ----------------------------
hopper: build a@py3.12-darwin attempt 1 complete: 45 tests
accounted for across 2 worker(s)
hopper: this worker ran 45 tests in 6 file(s)
===================== 45 passed in 10.22s ======================`,
  },
  {
    name: 'The queue is unreachable',
    text: 'The runner retries for a minute, then fails. It never guesses that the other runners covered the rest.',
    exit: 3,
    output: `collected 45 items

==================== no tests ran in 1.77s =====================
hopper: cannot reach the Hopper coordinator at
http://127.0.0.1:9 (join: [Errno 61] Connection refused) after 3s.
Test coverage for this build cannot be confirmed.`,
  },
  {
    name: 'A test fails',
    text: 'Use GitHub’s “Re-run failed jobs”. Only the tests that failed or never finished run again, so here one test ran instead of 45.',
    exit: 0,
    output: `collected 45 items

tests/test_emails.py .                                   [  2%]
---------------------------- hopper ----------------------------
hopper: build c@py3.12-darwin attempt 2 complete: 45 tests
accounted for across 2 worker(s)
hopper: this worker ran 1 tests in 1 file(s)
====================== 1 passed in 0.01s =======================`,
  },
  {
    name: 'A runner has different tests',
    text: 'It is refused, with an example of what differs, before it can hide a gap. This is often a dependency or a plugin that only some runners have.',
    exit: 4,
    output: `collected 46 items

==================== no tests ran in 0.06s =====================
hopper: this worker collected a different set of tests than the
build: 1 only on this worker (such as
tests/test_users.py::test_only_on_this_runner). Every worker of a
build must run the same code with the same pytest arguments; use a
different build ID for each matrix configuration.`,
  },
]

export function Breaks() {
  const [picked, pick] = useState(0)
  const tabs = useRef<(HTMLButtonElement | null)[]>([])
  const shown = cases[picked]!
  const move = (e: KeyboardEvent) => {
    const by = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key]
    if (!by) return
    e.preventDefault()
    const to = (picked + by + cases.length) % cases.length
    pick(to)
    tabs.current[to]?.focus()
  }
  return (
    <section className="block">
      <h2>A build never passes with tests missing</h2>
      <p>If Hopper can’t confirm that every test ran, the job fails and says why. Pick a problem.</p>
      <div className="breaks">
        <div role="tablist" aria-label="Problems" onKeyDown={move}>
          {cases.map((c, i) => (
            <button
              key={c.name}
              ref={(el) => {
                tabs.current[i] = el
              }}
              type="button"
              role="tab"
              id={`problem-${i}`}
              aria-selected={i === picked}
              aria-controls="output"
              tabIndex={i === picked ? 0 : -1}
              onClick={() => pick(i)}
            >
              {c.name}
            </button>
          ))}
        </div>
        <div role="tabpanel" id="output" aria-labelledby={`problem-${picked}`}>
          <p>{shown.text}</p>
          {/* biome-ignore lint/a11y/noNoninteractiveTabindex: it scrolls sideways on a phone */}
          <pre tabIndex={0}>{shown.output}</pre>
          <p className={shown.exit ? 'exit bad' : 'exit'}>
            Exit code {shown.exit}: {shown.exit ? 'the job fails' : 'the job passes'}
          </p>
        </div>
      </div>
    </section>
  )
}
