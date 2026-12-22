# 3. Save one fixed split at join

Date: 2026-12-23. Status: accepted.

## Context

When a queue allowance runs out, every test still needs a runner. Two workers can agree on the manifest digest and disagree on collection order or local timings. If each computes its own share, both can choose the same tests and leave others out.

## Decision

The coordinator chooses the mode once and saves one partition for the entire build when it returns a fixed split. Each shard gets the same assignment on retries and later attempts. Only workers that send the shard count opt in. A build first seen on a re-run uses the queue because only a subset of shards may return.

## Consequences

Workers validate their part before running it. There is no ledger to recover a dead worker’s files or confirm the whole build. CI must require every shard and retry each failed shard’s full part.
