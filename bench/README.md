# Benchmark

Runs one pinned public suite two ways at the same time, on separate GitHub runners: split by the real [pytest-split](https://github.com/jerry-git/pytest-split), and through Hopper's queue. Start it from the `bench` workflow; its job summary has the results.

| File | What it does |
|---|---|
| `suite.sh` | installs the suite and one plugin, pinned |
| `run_shard.py` | runs one shard, times it, and can kill it partway like a lost runner |
| `hopper_recorder.py` | records every test's outcome and duration, the same way in both modes |
| `summarize.py` | compares wall time, shard balance, job minutes and every test's outcome |
| `durations/` | recorded timings for `durations: fresh` |

Queue runs need a coordinator that serves this repository: its address is the `HOPPER_URL` repository secret, and the jobs sign in with GitHub's OIDC token. The coordinator remembers timings, so with `durations: none` only the first run of a suite is really without them. To measure what a lost runner costs, set `kill_after`, then re-run the failed jobs.

Runner speed varies, so one run proves little. Repeat a configuration and compare the modes within each run.

In scikit-learn, `test_lml_gradient`'s names contain computed numbers whose last digit differs between GitHub's runners, so queue mode runs with `--hopper-match-by-position`. The summary rounds such numbers before it compares the two modes.
