'use client'

import { useState } from 'react'
import { estimate } from './plans'

const money = (n: number) => n.toLocaleString('en-US', { minimumFractionDigits: Number.isInteger(n) ? 0 : 2 })

export function Calculator() {
  const [runs, setRuns] = useState('2')
  const [configs, setConfigs] = useState('5')
  const [isPublic, setPublic] = useState(false)
  const result = estimate(runs === '' ? NaN : Number(runs), Number(configs), isPublic)
  return (
    <section className="estimate">
      <h2>Estimate your month</h2>
      <p>Count new workflow runs over a 30-day month. Leave out re-runs.</p>
      <div className="controls">
        <fieldset>
          <legend>Repository</legend>
          {['Private', 'Public'].map((label) => (
            <label key={label}>
              <input
                type="radio"
                name="visibility"
                checked={isPublic === (label === 'Public')}
                onChange={() => setPublic(label === 'Public')}
              />
              <span>{label}</span>
            </label>
          ))}
        </fieldset>
      </div>
      <label>
        Workflow runs per day
        <input
          type="number"
          min="0"
          inputMode="numeric"
          value={runs}
          onChange={(e) => setRuns(e.target.value)}
        />
      </label>
      <label>
        Test configurations per run
        <input
          type="number"
          min="1"
          inputMode="numeric"
          value={configs}
          onChange={(e) => setConfigs(e.target.value)}
        />
      </label>
      <output aria-live="polite">
        {result ? (
          <>
            <strong>{result.builds.toLocaleString('en-US')}</strong> builds per month
            <span>
              {result.plan}, ${money(result.cost)} a month
              {isPublic ? ' under fair use' : ' to queue every build'}
            </span>
          </>
        ) : (
          'Enter whole numbers, with at least one configuration and zero or more runs.'
        )}
      </output>
    </section>
  )
}
