import Link from 'next/link'
import { SiteFrame } from '@/components/site-frame'
import { Benchmarks } from '@/home/benchmarks'
import { Breaks } from '@/home/breaks'
import { Race } from '@/home/race'
import { SetUp } from '@/home/setup'
import { repository } from '@/lib/shared'

export default function Home() {
  return (
    <SiteFrame>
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
        <h2>How many builds do you run?</h2>
        <p>
          Public repositories are free under fair use. For private repositories, all runners on one test
          configuration share a single build.{' '}
          <Link href="/pricing">Estimate your monthly builds and cost</Link>.
        </p>
      </section>
      <section className="block">
        <h2>Your code stays on your runners</h2>
        <p>
          The queue receives test names, how long each took and whether it passed, plus the repository,
          branch, commit and workflow they ran for. It gets no source code, no test output and no secrets. The{' '}
          <Link href="/docs/data">full list</Link> is short, and the plugin that sends it is{' '}
          <a href={repository}>open source</a>.
        </p>
      </section>
    </SiteFrame>
  )
}
