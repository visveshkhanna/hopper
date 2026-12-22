import type { BaseLayoutProps } from 'fumadocs-ui/layouts/shared'
import { Mark } from '@/components/mark'
import { repository } from './shared'

export function baseOptions(): BaseLayoutProps {
  return {
    nav: {
      title: (
        <span className="docs-name">
          <Mark />
          Hopper
        </span>
      ),
    },
    githubUrl: repository,
    themeSwitch: { enabled: false },
  }
}
