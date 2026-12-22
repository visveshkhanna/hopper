import { change, groups, overall } from './runs'

const MOST = 600
const at = (seconds: number) => `${(seconds / MOST) * 100}%`
const signed = (n: number) => (n > 0 ? `${n}% later` : `${-n}% sooner`)

export function Benchmarks() {
  return (
    <section className="block">
      <h2>Finished sooner in 10 of 12 benchmark runs</h2>
      <p>
        Two real suites, four GitHub runners a side, pytest-split against the queue at the same time. The gain
        is mostly from uneven machines: within one run, some were twice as fast as others. The queue used
        about the same number of runner minutes.
      </p>
      <p className="keys">
        <span className="key split">pytest-split</span>
        <span className="key queue">Hopper</span>
      </p>
      <table className="runs">
        <thead className="hidden">
          <tr>
            <th>Run</th>
            <th>Seconds</th>
            <th>Difference</th>
          </tr>
        </thead>
        {groups.map((g) => (
          <tbody key={g.name}>
            <tr className="group">
              <th colSpan={2} scope="rowgroup">
                {g.name} <span>{g.note}</span>
              </th>
              <td>{signed(overall(g))}</td>
            </tr>
            {g.runs.map((r, i) => {
              const [low, high] = [Math.min(r.split, r.queue), Math.max(r.split, r.queue)]
              return (
                <tr key={r.id}>
                  <th scope="row">
                    <a href={`https://github.com/visveshkhanna/hopper/actions/runs/${r.id}`}>Run {i + 1}</a>
                  </th>
                  <td className="track">
                    <span className="hidden">
                      pytest-split {r.split} s, Hopper {r.queue} s
                    </span>
                    <i className="span" style={{ left: at(low), width: at(high - low) }} aria-hidden="true" />
                    <i className="dot split" style={{ left: at(r.split) }} aria-hidden="true">
                      <span className={r.split > r.queue ? 'after' : 'before'}>{r.split} s</span>
                    </i>
                    <i className="dot queue" style={{ left: at(r.queue) }} aria-hidden="true">
                      <span className={r.queue > r.split ? 'after' : 'before'}>{r.queue} s</span>
                    </i>
                  </td>
                  <td>{signed(change(r.split, r.queue))}</td>
                </tr>
              )
            })}
          </tbody>
        ))}
      </table>
      <p className="note">
        These are all the runs made with one version, in December 2026. A dozen runs show a direction and a
        rough size, not an exact figure. You can{' '}
        <a href="https://github.com/visveshkhanna/hopper/tree/main/bench">read how the benchmark works</a>.
      </p>
    </section>
  )
}
