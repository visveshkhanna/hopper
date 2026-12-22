import Link from 'next/link'

export default function NotFound() {
  return (
    <main style={{ padding: '20vh clamp(1rem, 6vw, 5rem)' }}>
      <h1 style={{ fontSize: '2.5rem', fontWeight: 700, fontStretch: '122%' }}>There’s no page here</h1>
      <p style={{ marginTop: '1rem' }}>
        Go to the <Link href="/">home page</Link> or the <Link href="/docs">docs</Link>.
      </p>
    </main>
  )
}
