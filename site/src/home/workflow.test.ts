import { expect, test } from 'vitest'
import { workflow } from './workflow'

test('puts the command and every shard in the workflow', () => {
  const yaml = workflow('uv run pytest tests -m "not slow"', 3)
  expect(yaml).toContain('run: uv run pytest tests -m "not slow"\n')
  expect(yaml).toContain('shard: [1, 2, 3]')
  expect(yaml).toContain('shards: 3')
})

test('quotes a command YAML would misread', () => {
  expect(workflow('pytest -k "a: b"', 2)).toContain('run: "pytest -k \\"a: b\\""')
  expect(workflow('"my pytest" tests', 2)).toContain('run: "\\"my pytest\\" tests"')
  expect(workflow('  ', 2)).toContain('run: pytest\n')
})
