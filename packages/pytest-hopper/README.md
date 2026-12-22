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
| `--hopper-worker` | `HOPPER_WORKER_ID` | This runner's ID. Defaults to the host name and a random suffix. |
| `--hopper-shard` | `HOPPER_SHARD` | Which CI shard this is, such as its matrix number. A second pytest run on the same shard and attempt is refused. Set it: without it, running pytest again on a finished build passes without running anything. |
| `--hopper-attempt` | `HOPPER_ATTEMPT`, `GITHUB_RUN_ATTEMPT` | A higher attempt reruns only the tests that failed or never finished. |
| `--hopper-timeout` | `HOPPER_TIMEOUT` | Seconds to retry an unreachable coordinator before failing (default 60). |
| `--hopper-match-by-position` | `HOPPER_MATCH_BY_POSITION=1` | Accept parametrized names that differ between runners. See [Names that differ between runners](#names-that-differ-between-runners). |

### Signing in from GitHub Actions

There is no account or token to set up. Let the job prove which repository it runs for:

```yaml
permissions:
  contents: read
  id-token: write
```

pytest-hopper then asks GitHub for a short-lived signed token and renews it during the run. The token names the repository, branch, commit and workflow. The coordinator also receives test names, timings and outcomes. It never sees your code or secrets. GitHub does not give this permission to pull requests from forks, so those runs cannot use queue mode. The [GitHub Action](../../README.md#github-actions) splits them statically instead.

For a coordinator that uses a shared token instead, set `HOPPER_TOKEN`. It takes priority.

### Guarantees

- A run never passes with tests missing. If the coordinator cannot confirm that every collected test was run, pytest exits with code 3.
- A runner whose collection differs from the others' is refused (exit code 4) rather than running a different suite.
- A file is never split across runners, so module and class fixtures behave as in a normal run. Session fixtures are set up once per runner.
- After a crash a file may run twice: once on the runner that died and again on the runner that took it over. Tests are never skipped to avoid that.

pytest-xdist does not work with queue mode yet; `-n` is refused.

### Test order

Files run longest first, not in collection order, and which files share a runner changes from build to build. A test that only passes when certain files run before or after it will show up. For example, in sympy 1.14.0, `physics/control/tests/test_control_plots.py::test_pole_zero` fails whenever `physics/control/tests/test_lti.py` has already run in the same process, with or without Hopper. Within a file, tests keep their collection order.

### Names that differ between runners

pytest puts parameter values in test names, and a computed value can differ between machines. In scikit-learn 1.10.0, one runner collects `test_lml_gradient[…316.2277660168379…]` and another `test_lml_gradient[…316.22776601683796…]`. By default the second runner is refused, because Hopper cannot tell that these are the same test.

The best fix is to give the parameters fixed names with pytest's `ids=`. If you cannot, pass `--hopper-match-by-position` on every runner. Names that are equal still match each other. The names left over in a file are matched by position, and only if the whole file lines up: the same number of tests, in the same order, with each pair belonging to the same test function. Anything else is still refused.

Do not use it if parameter values are random, or if their order changes from run to run (iterating over a set, for example). When every name in a file differs, Hopper cannot see that the order changed. It could then match a test to the wrong one, and a test could go unrun without the build failing.

See [docs/protocol.md](../../docs/protocol.md) for the coordination protocol.
