'use client'

import { type PointerEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { count, tick, ticks, time } from './format'
import { files, fixedSplit, LEASE_MS, type Piece, queue, type Setup } from './sim'

const PLAY_MS = 13_000
const HEADING = 40
const PILE_ROW = 17
const AXIS = 26

const INK = '#eaf4f6'
const SOFT = '#93aeb6'
const LINE = '#18363f'
const WAITING = '#0b5267'
const DONE = '#008fb3'
const FRESH = '#5fdcff'
const LOST = '#e8663d'
const FIXED_WAITING = '#1b282d'
const FIXED_DONE = '#5f7b85'

const START: Setup = { runners: 4, timings: false, slow: new Set(), stopped: new Map() }

/** Where everything goes. Shared by the canvas and the labels laid over it. */
function plan(setup: Setup, width: number) {
  const narrow = width < 620
  const left = narrow ? 120 : 176
  const plot = Math.max(1, width - left - 1)
  const lane = setup.runners > 4 ? 32 : 46
  const slim = setup.runners > 4 ? 15 : 22
  const pile = HEADING
  const lanes = pile + PILE_ROW * 4 + 22
  const fixedHeading = lanes + lane * setup.runners + 18
  const fixed = fixedHeading + HEADING
  const axis = fixed + slim * setup.runners + 6
  return { left, plot, lane, slim, pile, lanes, fixedHeading, fixed, axis, height: axis + AXIS }
}

const mix = (a: string, b: string, k: number) => {
  const at = (hex: string, i: number) => Number.parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16)
  return `rgb(${[0, 1, 2].map((i) => Math.round(at(a, i) + (at(b, i) - at(a, i)) * k)).join()})`
}

export function Race() {
  const [setup, setSetup] = useState(START)
  const [playing, setPlaying] = useState(false)
  const shared = useMemo(() => queue(setup), [setup])
  const split = useMemo(() => fixedSplit(setup), [setup])
  // What the split assigned, whether or not its runner lived to do it.
  const assigned = useMemo(() => fixedSplit({ ...setup, stopped: new Map() }), [setup])
  const total = Math.max(shared.end, assigned.end)
  const [now, setNow] = useState(total)
  const clock = useRef(total)

  const [width, setWidth] = useState(0)
  const box = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const place = useMemo(() => plan(setup, width), [setup, width])

  const byFile = useMemo(() => {
    const runs: Piece[][] = files.map(() => [])
    for (const p of shared.pieces) runs[p.file]!.push(p)
    return runs
  }, [shared])
  /** The order files leave the queue in. */
  const order = useMemo(() => [...new Set(shared.pieces.map((p) => p.file))], [shared])

  // Each block glides from where it is to where it belongs.
  const blocks = useRef<{ x: number; y: number; w: number; h: number }[]>([])
  const zoom = useRef(0)
  const still = useRef(false)
  const [tip, setTip] = useState<{ x: number; y: number; file: number; lane?: number }>()

  const draw = useCallback(
    (passed: number): boolean => {
      const c = canvas.current
      const g = c?.getContext('2d')
      if (!c || !g || width === 0) return true
      const ratio = window.devicePixelRatio || 1
      if (c.width !== Math.round(width * ratio) || c.height !== Math.round(place.height * ratio)) {
        c.width = Math.round(width * ratio)
        c.height = Math.round(place.height * ratio)
      }
      g.setTransform(ratio, 0, 0, ratio, 0, 0)
      g.clearRect(0, 0, width, place.height)

      const t = clock.current
      const first = blocks.current.length === 0
      const glide = still.current || first ? 1 : 1 - Math.exp(-passed / 110)
      zoom.current = first || still.current ? total : zoom.current + (total - zoom.current) * glide
      let settled = Math.abs(total - zoom.current) < total / 2000
      const scale = place.plot / zoom.current
      const x = (ms: number) => place.left + ms * scale
      const thin = (w: number) => Math.max(w - (w > 4 ? 1.5 : 0), 0.7)
      const cooling = (total / PLAY_MS) * 900

      g.font = `13px ${getComputedStyle(c).fontFamily}`
      g.textAlign = 'center'
      for (const at of ticks(total, Math.max(2, Math.floor(place.plot / 75)))) {
        g.fillStyle = LINE
        // Broken around the second heading, which sits on the plot.
        g.fillRect(Math.round(x(at)), place.pile, 1, place.fixedHeading - 10 - place.pile)
        g.fillRect(Math.round(x(at)), place.fixed - 5, 1, place.axis - place.fixed + 5)
        g.fillStyle = SOFT
        g.textAlign = at === 0 ? 'left' : 'center'
        g.fillText(tick(at), x(at), place.axis + 18)
      }

      // The fixed split: all its work is handed out before it starts.
      const bar = place.slim - 5
      for (const p of assigned.pieces) {
        const y = place.fixed + p.lane * place.slim
        const stop = setup.stopped.get(p.lane) ?? Number.POSITIVE_INFINITY
        const from = x(p.start)
        const w = thin((p.end - p.start) * scale)
        g.fillStyle = t >= stop && p.end > stop ? LOST : p.end <= t ? FIXED_DONE : FIXED_WAITING
        g.fillRect(from, y, w, bar)
        if (p.start < Math.min(t, stop) && p.end > Math.min(t, stop)) {
          g.fillStyle = FIXED_DONE
          g.fillRect(from, y, Math.min(w, (Math.min(t, stop) - p.start) * scale), bar)
        }
      }

      // The queue: what is waiting, packed so the next file is at the lower left.
      const height = place.lane - 14
      let row = 0
      let along = 0
      const target = files.map(() => ({ x: 0, y: 0, w: 0, h: 0 }))
      const waits = files.map(() => false)
      const waitingAt = (file: number) => {
        const run = byFile[file]!.findLast((p) => p.start <= t)
        return !run || (run.cut && t >= run.end + LEASE_MS) ? undefined : run
      }
      for (const file of order.toSorted((a, b) => nextStart(byFile[a]!, t) - nextStart(byFile[b]!, t))) {
        const run = waitingAt(file)
        if (run) {
          const slow = setup.slow.has(run.lane) ? 2 : 1
          const y = place.lanes + run.lane * place.lane
          target[file] = { x: x(run.start), y, w: files[file]!.ms * slow * scale, h: height }
          continue
        }
        waits[file] = true
        const w = Math.max(files[file]!.ms * scale, 1.4)
        if (along + w > place.plot && along > 0) {
          row++
          along = 0
        }
        const y = place.pile + (3 - Math.min(row, 3)) * PILE_ROW
        target[file] = { x: place.left + along, y, w: Math.min(w, place.plot), h: PILE_ROW - 4 }
        along += w
      }
      // A stopped runner's part of a file, which someone else runs again.
      for (const p of shared.pieces) {
        if (!p.cut || t < p.end) continue
        g.fillStyle = LOST
        g.fillRect(x(p.start), place.lanes + p.lane * place.lane, thin((p.end - p.start) * scale), height)
      }
      if (first) blocks.current = target.map((b) => ({ ...b }))
      blocks.current.forEach((b, file) => {
        const to = target[file]!
        for (const k of ['x', 'y', 'w', 'h'] as const) {
          b[k] += (to[k] - b[k]) * glide
          if (Math.abs(to[k] - b[k]) > 0.3) settled = false
        }
        const run = waits[file] ? undefined : waitingAt(file)
        const w = thin(b.w)
        if (!run) {
          g.fillStyle = WAITING
          g.fillRect(b.x, b.y, w, b.h)
        } else if (run.cut && t >= run.end) {
          g.strokeStyle = LOST
          g.lineWidth = 1.5
          g.strokeRect(b.x + 0.75, b.y + 0.75, Math.max(w - 1.5, 0.5), b.h - 1.5)
        } else {
          const cool = Math.min(1, Math.max(0, (t - run.end) / cooling))
          g.fillStyle = run.end <= t ? mix(FRESH, DONE, cool) : WAITING
          g.fillRect(b.x, b.y, w, b.h)
          if (run.end > t) {
            g.fillStyle = FRESH
            g.fillRect(b.x, b.y, Math.min(w, Math.max(0, x(t) - b.x)), b.h)
          }
        }
      })

      const line = (at: number, from: number, to: number) => {
        g.fillStyle = INK
        g.fillRect(Math.round(x(at)) - 1, from, 2, to - from)
      }
      if (t < total) line(t, place.pile, place.axis)
      if (t >= shared.end && shared.missing === 0) line(shared.end, place.lanes - 8, place.fixedHeading - 14)
      if (t >= split.end && split.missing === 0) line(split.end, place.fixed - 5, place.axis)
      return settled
    },
    [assigned, byFile, order, place, setup, shared, split, total, width],
  )

  // One loop, started by any render and stopped when nothing is moving.
  const latest = useRef({ draw, playing, total })
  const frame = useRef(0)
  const before = useRef(0)
  const told = useRef(0)
  useEffect(() => {
    latest.current = { draw, playing, total }
    if (frame.current) return
    before.current = performance.now()
    const step = (at: number) => {
      const { draw, playing, total } = latest.current
      const passed = Math.min(Math.max(at - before.current, 0), 100)
      before.current = at
      if (playing) clock.current += (passed / PLAY_MS) * total
      clock.current = Math.min(total, clock.current)
      const done = clock.current >= total
      if (playing && (done || at - told.current > 90)) {
        told.current = at
        setNow(clock.current)
        if (done) setPlaying(false)
      }
      const settled = draw(passed)
      frame.current = playing || !settled ? requestAnimationFrame(step) : 0
    }
    frame.current = requestAnimationFrame(step)
  })
  useEffect(() => () => cancelAnimationFrame(frame.current), [])

  useEffect(() => {
    still.current = matchMedia('(prefers-reduced-motion: reduce)').matches
    const sizes = new ResizeObserver(([e]) => {
      blocks.current = []
      setWidth(Math.floor(e!.contentRect.width))
    })
    sizes.observe(box.current!)
    // It plays itself once, when first seen.
    const seen = new IntersectionObserver(
      ([e]) => {
        if (!e!.isIntersecting) return
        seen.disconnect()
        if (still.current) return
        clock.current = 0
        setNow(0)
        setPlaying(true)
      },
      { threshold: 0.25 },
    )
    seen.observe(box.current!)
    return () => {
      sizes.disconnect()
      seen.disconnect()
    }
  }, [])

  const jump = (to: number, play: boolean) => {
    clock.current = to
    setNow(to)
    setTip(undefined)
    setPlaying(play && !still.current)
    // With reduced motion, go straight to the end.
    if (play && still.current) {
      clock.current = Number.POSITIVE_INFINITY
      setNow(Number.POSITIVE_INFINITY)
    }
  }
  const change = (next: Partial<Setup>) => {
    setSetup({ ...setup, ...next })
    jump(0, true)
  }
  const toggleSlow = (lane: number) => {
    const slow = new Set(setup.slow)
    if (!slow.delete(lane)) slow.add(lane)
    change({ slow })
  }
  const toggleStopped = (lane: number) => {
    const stopped = new Map(setup.stopped)
    if (stopped.delete(lane)) return change({ stopped })
    // Now, or partway if there is nothing left to interrupt.
    const at = now > 0 && now < shared.end ? now : shared.end * 0.35
    stopped.set(lane, at)
    setSetup({ ...setup, stopped })
    jump(at, true)
  }

  const t = Math.min(now, total)
  const point = (e: PointerEvent) => {
    const r = canvas.current!.getBoundingClientRect()
    const px = e.clientX - r.left
    const py = e.clientY - r.top
    const ms = ((px - place.left) / place.plot) * total
    const lane = Math.floor((py - place.fixed) / place.slim)
    const near = (from: number, to: number) => Math.max(from - ms, ms - to, 0) * (place.plot / total)
    if (px < place.left) return setTip(undefined)
    if (py >= place.fixed && lane < setup.runners) {
      const p = assigned.pieces
        .filter((p) => p.lane === lane)
        .reduce((a, b) => (near(b.start, b.end) < near(a.start, a.end) ? b : a))
      return setTip(near(p.start, p.end) < 6 ? { x: px, y: py, file: p.file } : undefined)
    }
    let best = -1
    let distance = 6
    blocks.current.forEach((b, file) => {
      if (py < b.y - 2 || py > b.y + b.h + 2) return
      const d = Math.max(b.x - px, px - b.x - b.w, 0)
      if (d < distance) {
        best = file
        distance = d
      }
    })
    setTip(best < 0 ? undefined : { x: px, y: py, file: best })
  }

  return (
    <section className="race" aria-label="Simulation: a fixed split against Hopper">
      <div className="controls">
        <button
          type="button"
          className="button"
          onClick={() => (playing ? setPlaying(false) : jump(t >= total ? 0 : t, true))}
        >
          {playing ? 'Pause' : t >= total ? 'Replay' : 'Play'}
        </button>
        <fieldset>
          <legend>Runners</legend>
          {[2, 4, 8].map((n) => (
            <label key={n}>
              <input
                type="radio"
                name="runners"
                checked={setup.runners === n}
                onChange={() => change({ runners: n, slow: new Set(), stopped: new Map() })}
              />
              <span>{n}</span>
            </label>
          ))}
        </fieldset>
        <label className="check">
          <input
            type="checkbox"
            checked={setup.timings}
            onChange={(e) => change({ timings: e.target.checked })}
          />
          Both sides know past timings
        </label>
      </div>
      <div ref={box} className="stage" style={{ height: place.height }}>
        <canvas
          ref={canvas}
          style={{ height: place.height }}
          onPointerMove={point}
          onPointerDown={point}
          onPointerLeave={() => setTip(undefined)}
          role="img"
          aria-label={`${setup.runners} runners. Hopper: ${ending(shared)}. Fixed split: ${ending(split)}.`}
        />
        <p className="side">
          <b>Hopper</b>{' '}
          <span className={t >= shared.end ? 'final' : undefined}>
            {sharedStatus(setup, shared, byFile, t)}
          </span>
        </p>
        <span className="row" style={{ top: place.pile + PILE_ROW * 3 - 5 }}>
          Waiting
        </span>
        {Array.from({ length: setup.runners }, (_, lane) => (
          <div
            // biome-ignore lint/suspicious/noArrayIndexKey: a runner is its number
            key={lane}
            className="row runner"
            style={{ top: place.lanes + lane * place.lane, height: place.lane - 14 }}
          >
            <span>
              <span className="word">Runner </span>
              {lane + 1}
            </span>
            <button
              type="button"
              aria-pressed={setup.slow.has(lane)}
              aria-label={`Slow down runner ${lane + 1}`}
              title="Run at half speed"
              onClick={() => toggleSlow(lane)}
            >
              Slow
            </button>
            <button
              type="button"
              aria-pressed={setup.stopped.has(lane)}
              aria-label={`Stop runner ${lane + 1}`}
              title="Kill this runner"
              className="stop"
              onClick={() => toggleStopped(lane)}
            >
              Stop
            </button>
          </div>
        ))}
        <p className="side" style={{ top: place.fixedHeading }}>
          <b>Fixed split</b>{' '}
          <span className={t >= split.end ? 'final' : undefined}>
            {splitStatus(setup, split, assigned, t)}
          </span>
        </p>
        {setup.runners <= 4 &&
          Array.from({ length: setup.runners }, (_, lane) => (
            <span
              // biome-ignore lint/suspicious/noArrayIndexKey: a runner is its number
              key={lane}
              className="row small"
              style={{ top: place.fixed + lane * place.slim, height: place.slim - 5 }}
            >
              Runner {lane + 1}
            </span>
          ))}
        {tip && (
          <div
            className="tip"
            style={{ left: Math.min(Math.max(tip.x, 130), Math.max(130, width - 130)), top: tip.y + 18 }}
          >
            <b>{files[tip.file]!.path}</b>
            {count(files[tip.file]!.tests, 'test')}, {time(files[tip.file]!.ms)}
          </div>
        )}
      </div>
      <input
        className="scrub"
        type="range"
        min={0}
        max={1000}
        value={Math.round((t / total) * 1000)}
        aria-label="Time since the start"
        aria-valuetext={time(t)}
        style={{ marginLeft: place.left - 8, width: place.plot + 16 }}
        onChange={(e) => jump((Number(e.target.value) / 1000) * total, false)}
      />
      <p className="note">
        A simulation with real timings: each block is one of scikit-learn’s 261 test files, as wide as the
        time it took on a GitHub runner. The fixed split works like pytest-split’s default. Starting pytest is
        left out.
      </p>
      <output className="hidden">
        {!playing && t >= total && `Hopper: ${ending(shared)}. Fixed split: ${ending(split)}.`}
      </output>
    </section>
  )
}

const nextStart = (runs: Piece[], t: number) =>
  runs.find((p) => p.start > t)?.start ?? Number.POSITIVE_INFINITY

const ending = (o: { end: number; missing: number }) =>
  o.missing > 0 ? `${count(o.missing, 'test')} never ran` : `every test ran in ${time(o.end)}`

const upper = (s: string) => s[0]!.toUpperCase() + s.slice(1)

function sharedStatus(setup: Setup, o: ReturnType<typeof queue>, byFile: Piece[][], t: number) {
  if (t >= o.end && (o.missing === 0 || setup.stopped.size === setup.runners)) return upper(ending(o))
  const held = o.pieces.find((p) => p.cut && t >= p.end && t < p.end + LEASE_MS)
  if (held) return `Runner ${held.lane + 1} went silent. Its file goes back in 30 s`
  const waiting = byFile.filter((runs) => {
    const run = runs.findLast((p) => p.start <= t)
    return !run || (run.cut && t >= run.end + LEASE_MS)
  }).length
  return waiting > 0 ? `${count(waiting, 'file')} waiting` : 'Nothing waiting'
}

function splitStatus(
  setup: Setup,
  o: ReturnType<typeof queue>,
  assigned: ReturnType<typeof queue>,
  t: number,
) {
  if (t >= o.end) return upper(ending(o))
  const stopped = (lane: number) => t >= (setup.stopped.get(lane) ?? Number.POSITIVE_INFINITY)
  const left = Array.from({ length: setup.runners }, () => 0)
  for (const p of assigned.pieces) if (p.end > t && !stopped(p.lane)) left[p.lane]! += p.tests
  const busy = left.filter((n) => n > 0).length
  const lost = [...setup.stopped.keys()].some(stopped) ? 'Tests lost. ' : ''
  return `${lost}${count(busy, 'runner')} still working`
}
