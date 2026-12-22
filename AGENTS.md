# Agent Rules

Rules for coding agents working in this repository. People should read [CONTRIBUTING.md](CONTRIBUTING.md), which covers the same ground in more detail.

## Project

Hopper splits a pytest suite across CI runners. Static mode is a drop-in for pytest-split. Queue mode lets runners claim whole test files from a coordinator until none are left, so fast runners take more work and a dead runner's files go to the others.

| Path | What it does |
|---|---|
| `packages/pytest-hopper` | the published PyPI package: options, static splitting, durations file, queue-mode run loop, protocol client |
| `action.yml`, `action` | the GitHub Action: picks queue or static mode, and runs the user's command with the plugin on `PYTHONPATH` |
| `docs/protocol.md` | the coordination protocol, the contract between the plugin and any coordinator |
| `docs/adr` | architecture decisions; read 0002 before touching queue mode |
| `bench` | pytest-split against queue mode on pinned public suites, run by the manual `bench` workflow |
| `site` | the website and docs (Next.js static export, Fumadocs), served as static files by Cloudflare |
| `.github` | CI and the benchmark workflow |

The coordinator lives in the private `hopper-cloud` repository (see [ADR 1](docs/adr/0001-open-client-hosted-coordinator.md)). Its end-to-end suite installs this plugin from a sibling checkout, so a plugin change should be checked there too: `cd ../hopper-cloud && pnpm e2e`.

## Commands

```bash
uv sync                 # install the workspace
uv run pytest           # plugin tests
uv run ruff check .     # lint
uv run ruff format .    # format
uv run ty check packages action   # type check
```

Run all four before every commit.

For the site, in `site/`:

```bash
pnpm install
pnpm dev                # http://localhost:3000
pnpm run check          # lint, types, tests and build; run before every commit that touches it
pnpm run deploy         # builds and deploys to the Cloudflare development address
```

## Correctness rules

These protect Hopper's one promise: a build never passes with tests missing.

- Queue mode fails closed. Any path where the plugin cannot confirm with the coordinator that every test ran must exit non-zero (3), never 0.
- Never skip a test to avoid running it twice. Running twice after a crash is acceptable; running zero times is not.
- Every protocol request must be safe to retry. A new request type needs an idempotency story in `docs/protocol.md`.
- Fixture lifetimes are part of the contract: keep claiming the next file before the last held test runs, so `nextitem` is never `None` while work remains.
- Do not change the manifest digest or the build ID suffix without bumping the protocol version.

## Dependencies

- The plugin depends on pytest only. Use the standard library for everything else: the plugin installs into other people's test environments, where any extra dependency can conflict.
- Supported: Python 3.10 to 3.14, pytest 7.4 and later. Keep `requires-python` and the CI matrix in step.
- Use `uv`, never pip, for this repository. Check the latest version on PyPI before adding a dev dependency.

## Code style

- Ruff formats and lints; do not fight it. Type-annotate everything; `ty` must pass.
- Small modules with one job. Plain functions over classes, except for long-lived state (the queue runner).
- Errors that reach a user say what went wrong and what to do next.
- Comments explain why, not what.

## Tests

- Unit tests sit in `packages/pytest-hopper/tests`. Plugin behaviour inside pytest uses `pytester`.
- Assert what a user can observe: exit codes, which tests ran, files written.
- New behaviour and every bug fix come with a test.

## Site

- Colours are the variables in `site/src/app/global.css`: a pure black ground, peacock blue for a pass, copper orange for a failure. One typeface, Archivo, wide for headings.
- Every number is measured. `site/src/home/suite.json` holds recorded timings, `runs.ts` lists every run of the version it quotes, losses included, and the terminal output is the plugin's own. Never invent or drop a result.
- A change to an option, exit code or Action input changes `site/content/docs` too.
- `public/_headers` keeps search engines away (`noindex`) until the site has its own domain.
- Never put a coordinator's or a deployment's address in this repository.

## Commits

- Author: Visvesh Khanna <visveshkhanna@gmail.com>.
- One logical change per commit, imperative subject under about 72 characters, no trailing period, a body that explains why.
- No AI attribution trailers.
- User-facing changes get a line under `Unreleased` in `CHANGELOG.md`.
