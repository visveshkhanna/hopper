import Link from 'next/link'
import { Mark } from '@/components/mark'
import { Benchmarks } from '@/home/benchmarks'
import { Breaks } from '@/home/breaks'
import { Race } from '@/home/race'
import { SetUp } from '@/home/setup'
import { repository } from '@/lib/shared'
import './home.css'

export default function Home() {
  return (
    <div className="home">
      <header>
        <Link href="/" className="name">
          <Mark />
          Hopper
        </Link>
        <nav>
          <Link href="/docs">Docs</Link>
          <a href={repository}>GitHub</a>
        </nav>
      </header>
      <main>
        <div className="intro">
          <h1>Test runners that finish together</h1>
          <div>
            <p>
              Hopper shares one pytest suite between your CI runners while they work. Fast machines take more
              files, and a dead machine’s files go to the others. Slow one down or stop it to see.
            </p>
            <p className="actions">
              <Link href="/docs" className="button">
                Read the docs
              </Link>
              <span>Pre-release. The code is public; the hosted queue isn’t open yet.</span>
            </p>
          </div>
        </div>
        <Race />
        <Benchmarks />
        <Breaks />
        <SetUp />
        <section className="block">
          <h2>Your code stays on your runners</h2>
          <p>
            The queue receives test names, how long each took and whether it passed, plus the repository,
            branch, commit and workflow they ran for. It gets no source code, no test output and no secrets.
            The <Link href="/docs/data">full list</Link> is short, and the plugin that sends it is{' '}
            <a href={repository}>open source</a>.
          </p>
        </section>
      </main>
      <footer>
        <span>Apache 2.0. © 2026 Visvesh Khanna</span>
        <Link href="/docs">Docs</Link>
        <a href={repository}>GitHub</a>
      </footer>
    </div>
  )
}
