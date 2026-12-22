import Link from 'next/link'
import { SiteFrame } from '@/components/site-frame'
import { Calculator } from './calculator'
import { extra, plans } from './plans'
import './pricing.css'

export const metadata = {
  title: 'Pricing',
  description: 'Estimate monthly queue builds and costs for your GitHub repositories.',
}
export default function Pricing() {
  return (
    <SiteFrame>
      <div className="pricing">
        <div className="intro">
          <h1>Pricing</h1>
          <p>
            One build is one test configuration in one workflow run. If each push tests five Python versions,
            that’s five builds per push, however many runners you use.
          </p>
        </div>
        <div className="price-body">
          <section>
            <h2>Queue builds</h2>
            <p>
              Public repositories are free under fair use. For private repositories, the monthly allowance is
              shared by all repositories under one GitHub owner.
            </p>
            <dl>
              {plans.map((plan) => (
                <div key={plan.name}>
                  <dt>{plan.name}</dt>
                  <dd>{plan.builds.toLocaleString('en-US')} builds</dd>
                  <dd>
                    ${plan.monthly} <small>/ month</small>
                  </dd>
                </div>
              ))}
            </dl>
            <p>Unlimited runners. No charge per person. Re-runs are free.</p>
            <p>
              Past the limit, Free and Team still run every test with a fixed split instead of the queue.
              Scale keeps the queue for ${extra.price} per extra {extra.builds.toLocaleString('en-US')}{' '}
              builds.
            </p>
            <p>
              <Link href="/docs/static">Static splitting</Link> without Hopper’s service is free and
              unlimited.
            </p>
          </section>
          <Calculator />
        </div>
        <div className="price-end">
          <p>Paid plans aren’t on sale yet. Prices may change before they are.</p>
          <Link href="/docs/plans">Plans and limits</Link>
          <Link className="button" href="/docs">
            Set up Hopper
          </Link>
        </div>
      </div>
    </SiteFrame>
  )
}
