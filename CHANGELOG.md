# Changelog

All notable changes to pytest-hopper are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Estimate monthly queue builds and plan costs on the pricing page.
- Pass `--hopper-shards` or `HOPPER_SHARDS` to accept a fixed share when the queue allowance runs out. The Action does this automatically and shows a notice.

- Static splitting compatible with pytest-split: `--splits`, `--group`, `--splitting-algorithm`, `--store-durations`, `--durations-path` and the `.test_durations` format.
- Queue mode (`--hopper-queue`): runners claim whole test files from a coordinator, with leases, heartbeats, recovery from dead runners, and reruns of only failed tests on a later attempt.
- Coordination protocol v0 (draft).
- Queue mode reports how long each worker was blocked on the coordinator, how much of that was waiting for other workers' files, and how many requests it had to resend.
- `--hopper-match-by-position`: accept a runner whose parametrized test names differ from the build's, such as a computed float whose last digit depends on the CPU, by matching them by position. Off by default.
- Queue mode signs in with GitHub's OIDC token when the job has `permissions: id-token: write`, so no secret needs setting up. `HOPPER_TOKEN` still works and takes priority.
- A GitHub Action that runs a pytest command as one shard of a suite. It uses the queue, or a static split for pull requests that GitHub gives no way to sign in (forks and Dependabot).
- `--hopper-shard`: the coordinator refuses a second pytest run on the same shard. Before, running pytest again after a failure found the build finished, ran nothing and passed.

### Changed

- Queue mode sends reports in the background and makes the next claim while the current file's last tests run, so a distant coordinator no longer adds two round trips per file to every worker. Claims ask for enough work (`want_ms`) to cover the next claim, so runs of very short files come several to a lease.
- One request reports every file finished since the last one. Before, each file took its own request, so a suite ending in many short files left every runner waiting for the backlog, 7 s or more on a 4-runner scikit-learn build.
- A request with no answer is sent again after 5 s rather than 15 s, with a longer wait on each further try.
- The queue mode summary shows how many requests a worker made, with their median and slowest times.

### Fixed

- Queue mode with pytest-xdist (`-n`) stops with an explanation. Before, it ran no tests.
- Two runners whose machines share a host name and process ID no longer get the same worker ID.
- A lease claimed ahead of time is heartbeated from the moment it is granted. Before, it was heartbeated only once the current file's last test began, so a long test in between let it expire and another runner ran the same file again.
