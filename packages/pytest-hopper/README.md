# pytest-hopper

Split a pytest suite across CI runners so every shard finishes at the same time.

> **Status: pre-release prototype.** The options and protocol below may change before 0.1.0.

## Static splitting

A drop-in for [pytest-split](https://github.com/jerry-git/pytest-split): the same options and the same `.test_durations` file.

```bash
pytest --store-durations            # once, to record durations
pytest --splits 4 --group 1         # on runner 1 of 4
```

`--splitting-algorithm` is `duration_based_chunks` (default, contiguous chunks) or `least_duration` (better balance).

## Queue mode

Static splits drift as tests change, and one slow runner holds up the whole build. In queue mode every runner collects the suite once, then claims whole test files from a Hopper coordinator until none are left. Fast runners take more files; a runner that dies loses its files to the others.

```bash
pytest --hopper-queue --hopper-url "$HOPPER_URL" --hopper-build "$BUILD_ID"
```

| Option | Environment | Meaning |
|---|---|---|
| `--hopper-queue` | `HOPPER_QUEUE=1` | Turn queue mode on. |
| `--hopper-url` | `HOPPER_URL` | Coordinator URL. |
| `--hopper-build` | `HOPPER_BUILD_ID` | Shared by every runner of one test configuration. Must differ between matrix configurations. The Python version and platform are appended automatically. |
| `--hopper-worker` | `HOPPER_WORKER_ID` | This runner's ID. Defaults to host name and process ID. |
| `--hopper-attempt` | `HOPPER_ATTEMPT`, `GITHUB_RUN_ATTEMPT` | A higher attempt reruns only the tests that failed or never finished. |
| `--hopper-timeout` | `HOPPER_TIMEOUT` | Seconds to retry an unreachable coordinator before failing (default 60). |

### Guarantees

- A run never passes with tests missing. If the coordinator cannot confirm that every collected test was run, pytest exits with code 3.
- A runner whose collection differs from the others' is refused (exit code 4) rather than running a different suite.
- A file is never split across runners, so module and class fixtures behave as in a normal run. Session fixtures are set up once per runner.
- After a crash a file may run twice: once on the runner that died and again on the runner that took it over. Tests are never skipped to avoid that.

### Test order

Files run longest first, not in collection order, and which files share a runner changes from build to build. A test that only passes when certain files run before or after it will show up. For example, in sympy 1.14.0, `physics/control/tests/test_control_plots.py::test_pole_zero` fails whenever `physics/control/tests/test_lti.py` has already run in the same process, with or without Hopper. Within a file, tests keep their collection order.

See [docs/protocol.md](../../docs/protocol.md) for the coordination protocol.
