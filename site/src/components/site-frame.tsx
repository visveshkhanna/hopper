import Link from 'next/link'
import type { ReactNode } from 'react'
import { Mark } from '@/components/mark'
import { repository } from '@/lib/shared'
import '@/app/home.css'

export function SiteFrame({ children }: { children: ReactNode }) {
  return (
    <div className="home">
      <header>
        <Link href="/" className="name">
          <Mark />
          Hopper
        </Link>
        <nav>
          <Link href="/pricing">Pricing</Link>
          <Link href="/docs">Docs</Link>
          <a href={repository}>GitHub</a>
        </nav>
      </header>
      <main>{children}</main>
      <footer>
        <span>Apache 2.0. © 2026 Visvesh Khanna</span>
        <Link href="/pricing">Pricing</Link>
        <Link href="/docs">Docs</Link>
        <a href={repository}>GitHub</a>
      </footer>
    </div>
  )
}
