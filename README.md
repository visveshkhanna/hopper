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

See [packages/pytest-hopper](packages/pytest-hopper/README.md) for options and guarantees, and [docs/protocol.md](docs/protocol.md) for how runners coordinate.

## Repository

| Path | Contents |
|---|---|
| [`packages/pytest-hopper`](packages/pytest-hopper) | the pytest plugin |
| [`bench`](bench) | the benchmark against pytest-split on public suites |
| [`docs/protocol.md`](docs/protocol.md) | the coordination protocol |
| [`docs/adr`](docs/adr) | architecture decisions |

## License

[Apache License 2.0](LICENSE). Copyright 2026 Visvesh Khanna.
