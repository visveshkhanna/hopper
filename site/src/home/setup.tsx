'use client'

import { useState } from 'react'
import { workflow } from './workflow'

export function SetUp() {
  const [command, setCommand] = useState('pytest')
  const [runners, setRunners] = useState(4)
  const [copied, setCopied] = useState(false)
  const yaml = workflow(command, runners)
  return (
    <section className="block">
      <h2>Add it to a GitHub workflow</h2>
      <p>
        No account, and nothing to add to your dependencies. GitHub vouches for the job, so there is no token
        to store either.
      </p>
      <div className="setup">
        <form onSubmit={(e) => e.preventDefault()}>
          <label>
            How you run pytest
            <input value={command} onChange={(e) => setCommand(e.target.value)} spellCheck={false} />
          </label>
          <label>
            Runners: {runners}
            <input
              type="range"
              min={2}
              max={16}
              value={runners}
              onChange={(e) => setRunners(Number(e.target.value))}
            />
          </label>
          <button
            type="button"
            className="button"
            onClick={async () => {
              await navigator.clipboard.writeText(yaml)
              setCopied(true)
              setTimeout(() => setCopied(false), 2000)
            }}
          >
            {copied ? 'Copied' : 'Copy workflow'}
          </button>
          <p className="note">
            The hosted queue isn’t open yet, so for now you need the address of a queue you have access to.
            Splitting without a queue works today: see <a href="/docs/static">static splitting</a>.
          </p>
        </form>
        {/* biome-ignore lint/a11y/noNoninteractiveTabindex: it scrolls sideways on a phone */}
        <pre tabIndex={0}>{yaml}</pre>
      </div>
    </section>
  )
}
