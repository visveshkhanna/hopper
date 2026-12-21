# Changelog

All notable changes to pytest-hopper are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Static splitting compatible with pytest-split: `--splits`, `--group`, `--splitting-algorithm`, `--store-durations`, `--durations-path` and the `.test_durations` format.
- Queue mode (`--hopper-queue`): runners claim whole test files from a coordinator, with leases, heartbeats, recovery from dead runners, and reruns of only failed tests on a later attempt.
- Coordination protocol v0 (draft).
