// The GitHub Action: works out how this runner shares the suite, then runs the
// user's pytest command with the Hopper plugin on it.
//
// Node because every runner and job container has it; the standard library only,
// so the file GitHub runs is the file in the repository.

import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { appendFileSync, cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { constants, tmpdir } from 'node:os'
import { delimiter, join } from 'node:path'

const env = process.env

class SetupError extends Error {}

const input = (name) => (env[`INPUT_${name.toUpperCase()}`] ?? '').trim()

function shardInputs() {
  const [shard, shards] = ['shard', 'shards'].map((name) => {
    const value = input(name)
    if (!/^[1-9]\d*$/.test(value))
      throw new SetupError(`\`${name}\` must be a whole number from 1, not "${value}".`)
    return Number(value)
  })
  if (shard > shards)
    throw new SetupError(`\`shard\` is ${shard} but \`shards\` is ${shards}. Set \`shards\` to the number of runners.`)
  return { shard, shards }
}

function matrixInput() {
  const parsed = JSON.parse(input('matrix') || 'null')
  return parsed && Object.keys(parsed).length > 0 ? parsed : undefined
}

/**
 * What the runners of one suite have in common and other runners do not. Two
 * configurations sharing an ID would each run only part of the suite.
 */
function configuration(matrix, { shard, shards }) {
  const name = input('name')
  if (name) return name
  if (!matrix) {
    if (shards === 1) return env.GITHUB_JOB
    throw new SetupError(
      'This job has no matrix, so Hopper cannot tell which jobs share the suite. Set `name` to the same value in each.',
    )
  }
  // With 2 shards declared as 4, a static split would leave half the suite out.
  const jobs = Number(input('job-total'))
  if (shards > jobs)
    throw new SetupError(`\`shards\` is ${shards}, but the matrix has only ${jobs} job(s), so tests would be left out.`)
  const isShard = (key) => String(matrix[key]) === String(shard)
  const keys = Object.keys(matrix)
  const shardKeys = isShard('shard') ? ['shard'] : keys.filter(isShard)
  if (shardKeys.length !== 1)
    throw new SetupError(
      `Hopper cannot tell which matrix value is the shard (${shard}). Call it \`shard\` in the matrix, or set ` +
        '`name` to a value that is the same for every runner sharing the suite and different for the rest.',
    )
  const rest = keys
    .filter((key) => key !== shardKeys[0])
    .sort()
    .map((key) => `${key}=${typeof matrix[key] === 'object' ? JSON.stringify(matrix[key]) : matrix[key]}`)
    .join(',')
  const id = rest ? `${env.GITHUB_JOB}/${rest}` : env.GITHUB_JOB
  return id.length <= 150 ? id : `${env.GITHUB_JOB}/${createHash('sha256').update(rest).digest('hex').slice(0, 16)}`
}

/** Why GitHub gives this run no secrets and no identity token, or undefined if it does. */
function restricted() {
  if (!env.GITHUB_EVENT_PATH || !existsSync(env.GITHUB_EVENT_PATH)) return undefined
  const pr = JSON.parse(readFileSync(env.GITHUB_EVENT_PATH, 'utf8')).pull_request
  if (!pr) return undefined
  // A deleted fork leaves no head repository.
  if (pr.head?.repo?.id !== pr.base?.repo?.id) return 'pull requests from forks'
  if (pr.user?.login === 'dependabot[bot]') return "Dependabot's pull requests"
  return undefined
}

/**
 * Queue, unless GitHub withholds what signing in needs. Every runner of a
 * workflow run sees the same event, so they all choose the same mode.
 * Anything else missing is a mistake in the workflow: say so, rather than
 * quietly run without the queue for ever.
 */
function chooseMode(url) {
  const canSignIn = Boolean(env.HOPPER_TOKEN || (env.ACTIONS_ID_TOKEN_REQUEST_URL && env.ACTIONS_ID_TOKEN_REQUEST_TOKEN))
  if (url && canSignIn) return { mode: 'queue' }
  const why = restricted()
  if (why) return { mode: 'static', why }
  throw new SetupError(
    url
      ? 'Hopper cannot sign in. Give the job `permissions: { contents: read, id-token: write }`.'
      : 'Hopper needs its coordinator\'s address: set `url`.',
  )
}

/**
 * A directory for PYTHONPATH holding the plugin and just enough metadata for
 * pytest to find it. It works in whatever environment the command uses, with
 * nothing installed there: the plugin needs only pytest.
 */
function pluginDirectory(scratch) {
  const source = join(import.meta.dirname, '..', 'packages', 'pytest-hopper', 'src', 'pytest_hopper')
  const version = /__version__ = "([^"]+)"/.exec(readFileSync(join(source, '__init__.py'), 'utf8'))[1]
  const dir = join(scratch, 'plugin')
  cpSync(source, join(dir, 'pytest_hopper'), { recursive: true })
  const info = join(dir, `pytest_hopper-${version}.dist-info`)
  mkdirSync(info)
  writeFileSync(join(info, 'METADATA'), `Metadata-Version: 2.1\nName: pytest-hopper\nVersion: ${version}\n`)
  writeFileSync(join(info, 'entry_points.txt'), '[pytest11]\nhopper = pytest_hopper.plugin\n')
  return dir
}

function bash() {
  // A bare `bash` on Windows can be WSL's, which cannot see the runner's tools.
  const git = join(env.ProgramFiles ?? 'C:\\Program Files', 'Git', 'bin', 'bash.exe')
  return process.platform === 'win32' && existsSync(git) ? git : 'bash'
}

function runCommand(command, childEnv) {
  return new Promise((resolve, reject) => {
    const posix = process.platform !== 'win32'
    const child = spawn(bash(), ['--noprofile', '--norc', '-eo', 'pipefail', '-c', command], {
      cwd: input('working-directory') || undefined,
      env: childEnv,
      stdio: 'inherit',
      detached: posix,
    })
    // A cancelled job signals only this process. Pass it to the whole group, so
    // pytest can hand its files back at once.
    for (const signal of ['SIGINT', 'SIGTERM'])
      process.on(signal, () => {
        try {
          posix ? process.kill(-child.pid, signal) : child.kill(signal)
        } catch {
          // It has already gone.
        }
      })
    child.on('error', reject)
    child.on('close', (code, signal) => resolve(code ?? 128 + constants.signals[signal]))
  })
}

async function main() {
  const command = input('run')
  if (!command) throw new SetupError('Set `run` to the command that runs pytest.')
  // Everything is checked in both modes, so a mistake does not wait for the first fork to show.
  const sharding = shardInputs()
  const config = configuration(matrixInput(), sharding)
  const { shard, shards } = sharding
  const url = input('url') || env.HOPPER_URL
  const { mode, why } = chooseMode(url)

  const scratch = mkdtempSync(join(env.RUNNER_TEMP || tmpdir(), 'hopper-'))
  const loaded = join(scratch, 'loaded')
  const options = mode === 'queue' ? '--hopper-queue' : `--splits ${shards} --group ${shard}`
  const childEnv = {
    ...env,
    PYTHONPATH: [pluginDirectory(scratch), env.PYTHONPATH].filter(Boolean).join(delimiter),
    // Options rather than HOPPER_QUEUE: if the plugin does not load, pytest
    // stops at an option it does not know instead of running the whole suite.
    PYTEST_ADDOPTS: [env.PYTEST_ADDOPTS, options].filter(Boolean).join(' '),
    HOPPER_QUEUE: '',
    HOPPER_LOADED_FILE: loaded,
  }
  if (mode === 'queue') {
    childEnv.HOPPER_URL = url
    childEnv.HOPPER_BUILD_ID = `${env.GITHUB_REPOSITORY}/${env.GITHUB_RUN_ID}/${config}`
    childEnv.HOPPER_SHARD = String(shard)
    childEnv.HOPPER_SHARDS = String(shards)
    console.log(`Hopper: shard ${shard} of ${shards}, requesting the queue for "${config}".`)
  } else {
    console.log(
      `::notice title=Hopper is splitting this run without its queue::GitHub gives ${why} no way to sign in, so ` +
        `each of the ${shards} runners takes a fixed share of the tests. Every test still runs.`,
    )
  }
  if (env.GITHUB_OUTPUT) appendFileSync(env.GITHUB_OUTPUT, `mode=${mode}\n`)

  const code = await runCommand(command, childEnv)
  if (code === 0 && !existsSync(loaded))
    throw new SetupError(
      'The command passed, but no pytest run in it used Hopper. tox and similar tools drop environment variables: ' +
        'let PYTHONPATH, PYTEST_ADDOPTS, HOPPER_*, GITHUB_* and ACTIONS_ID_TOKEN_* through (`pass_env` in tox).',
    )
  return code
}

try {
  process.exitCode = await main()
} catch (error) {
  if (!(error instanceof SetupError)) throw error
  console.log(`::error title=Hopper::${error.message}`)
  process.exitCode = 1
}
