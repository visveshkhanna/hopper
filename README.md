# Hopper

**Split your pytest suite across CI runners so every shard finishes at the same time.**

Static splits drift as tests change, and one slow runner holds up the whole build. Hopper keeps the pytest-split workflow you already have and adds a queue: every runner claims whole test files until none are left. Fast runners take more files. A runner that dies loses its files to the others. A build never passes with tests missing.

> **Status: pre-release.** Hopper is being validated against real suites. Nothing is published yet.

```bash
# Static: a drop-in for pytest-split
pytest --splits 4 --group 1

# Queue: runners share the suite through a coordinator
pytest --hopper-queue --hopper-url "$HOPPER_URL" --hopper-build "$BUILD_ID"
```

## GitHub Actions

The Action needs no account, no secret for signing in, and nothing added to your test environment:

```yaml
jobs:
  test:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      id-token: write # lets the job prove which repository it runs for
    strategy:
      fail-fast: false
      matrix:
        shard: [1, 2, 3, 4]
    steps:
      - uses: actions/checkout@v7
      # ... install Python and your dependencies as usual ...
      - uses: visveshkhanna/hopper@main
        with:
          run: pytest
          shard: ${{ matrix.shard }}
          shards: 4
          url: ${{ vars.HOPPER_URL }}
```

There is no release and no public coordinator yet, so today this works only with a coordinator you have access to.

- **Forks and Dependabot:** GitHub usually gives these pull requests no way to sign in. The Action then splits the suite statically into `shards` parts and says so in the run's annotations. Every test still runs. Any other missing setup fails the job.
- **Other matrix dimensions:** each combination, such as a Django version, gets its own queue. Add them to the matrix as usual.
- **Two suites in one job:** give each step its own `name`. In a matrix, include the other dimensions in it, such as `integration-${{ matrix.django }}`. By default the name is the job and its matrix values, and a second suite under the same name is refused.
- **One pytest run per step:** a second run on the same shard is refused, since it would find the work done and pass without running anything. To try failures again, use "Re-run failed jobs", which runs only the failed tests.
- **tox and nox:** let `PYTHONPATH`, `PYTEST_ADDOPTS`, `HOPPER_*`, `GITHUB_*` and `ACTIONS_ID_TOKEN_*` through to pytest (`pass_env` in tox). If they are dropped, the step fails and says so.
- **Not supported yet:** pytest-xdist (`-n`) in queue mode.

Inputs are described in [action.yml](action.yml).

## More

See [packages/pytest-hopper](packages/pytest-hopper/README.md) for options and guarantees, and [docs/protocol.md](docs/protocol.md) for how runners coordinate.

## Repository

| Path | Contents |
|---|---|
| [`packages/pytest-hopper`](packages/pytest-hopper) | the pytest plugin |
| [`action.yml`](action.yml), [`action`](action) | the GitHub Action |
| [`bench`](bench) | the benchmark against pytest-split on public suites |
| [`site`](site) | the website and documentation |
| [`docs/protocol.md`](docs/protocol.md) | the coordination protocol |
| [`docs/adr`](docs/adr) | architecture decisions |

## License

[Apache License 2.0](LICENSE). Copyright 2026 Visvesh Khanna.
