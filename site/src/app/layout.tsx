import '@fontsource-variable/archivo/wdth.css'
import './global.css'
import type { Metadata, Viewport } from 'next'
import type { ReactNode } from 'react'
import { Provider } from '@/components/provider'

export const metadata: Metadata = {
  title: { default: 'Hopper: share a pytest suite between CI runners', template: '%s | Hopper' },
  description:
    'CI runners take pytest files from one queue until none are left, so they finish together, and no build passes with tests missing.',
  icons: '/icon.svg',
}
export const viewport: Viewport = { themeColor: '#000000', colorScheme: 'dark' }

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body>
        <Provider>{children}</Provider>
      </body>
    </html>
  )
}
