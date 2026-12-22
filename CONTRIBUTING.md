# Contributing to Hopper

Thanks for helping. Hopper is early, so please open an issue before starting a large change.

## Setup

You need [uv](https://docs.astral.sh/uv/). It installs a suitable Python for you.

```bash
git clone https://github.com/visveshkhanna/hopper.git
cd hopper
uv sync
uv run pytest
```

## Before you open a pull request

```bash
uv run ruff format .
uv run ruff check .
uv run ty check packages action
uv run pytest
```

- Add a test for every behaviour change and bug fix. Tests should check what a user sees: exit codes, which tests ran, files written.
- Add a line under `Unreleased` in [CHANGELOG.md](CHANGELOG.md) for user-facing changes.
- Keep the plugin's only runtime dependency pytest.

## Queue mode

Queue mode has one rule above all others: a build must never pass with tests missing. Read [ADR 2](docs/adr/0002-file-level-queue-at-least-once.md) and [the protocol](docs/protocol.md) before changing it. When in doubt, fail the run.

## Commits

Imperative subject under about 72 characters, no trailing period, and a body that explains why.
