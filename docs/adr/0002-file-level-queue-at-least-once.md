# 2. File-level queue with at-least-once execution

Date: 2026-12-21. Status: accepted.

## Context

The brief names two risks for queue mode: order-dependent tests and session-scoped fixtures, and the guarantee that a distributed build never skips or double-counts a test.

## Decision

**Unit of work: a whole file.** Workers claim one file at a time. Module- and class-scoped fixtures behave as in a normal run, and tests that depend on running after another test in the same file keep working. Balance is coarser than per-test queueing; a single very slow file bounds the build time.

**One pytest session per worker.** Each worker collects the full suite once and replaces pytest's run loop. It claims the next file before running the last test it holds, so pytest's `nextitem` keeps session fixtures alive between files. Session fixtures are set up once per worker, not once per file. The end-to-end suite checks this.

**No round trip on the test thread.** A coordinator a few hundred milliseconds away, two requests per file and hundreds of files cost a worker minutes (about 110 s per worker on sympy from GitHub runners). Reports go out on a single background I/O thread, and the next claim starts once the estimated time left in the held files falls under twice the measured claim latency. A lease stays in the heartbeat set until its report is acknowledged, so a slow report never lets the lease expire.

**At-least-once, never zero.** Exactly-once is impossible when a worker can die after running a test and before reporting it. The ledger therefore guarantees:

- a build is complete only when every manifest test has an outcome;
- an expired lease returns its file to the queue, and the file may run again elsewhere;
- the first complete report for a file wins, and later ones are recorded as duplicates;
- a report must name exactly the tests it was granted.

**Fail closed.** If the coordinator cannot be reached within the retry deadline, the worker exits 3. It never falls back to passing.

## Consequences

- A test with side effects outside the process (a shared database, files) may see a second run after a crash, as it would after a CI retry.
- With `-x`, the stopping worker releases its unstarted files, and its failure shows in its own exit code. If it stopped mid-file, the file reruns elsewhere, so the build's ledger may record that test as passed.
- Order dependence *across* files is not preserved: files run in duration order, not collection order. Phase 2 measures how often real suites rely on it.
