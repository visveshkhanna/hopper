# Coordination protocol v0

How a pytest-hopper worker and a Hopper coordinator share one build. This is a draft: v0 may change without notice until 0.1.0 ships.

## Terms

| Term | Meaning |
|---|---|
| **Build** | One test configuration run across several workers. All workers of a build must collect the same tests. Different matrix configurations (Python version, OS, dependency set) are different builds. |
| **Worker** | One pytest process, usually one CI runner. |
| **Attempt** | A run of the build. Attempt 1 runs every test; a later attempt retries failed and unfinished tests in a queue, or the whole share of each returning shard in a fixed split. |
| **Manifest** | Every selected test, grouped by file, with optional known durations, and a digest of the sorted node IDs. |
| **Lease** | A time-limited grant of one file to one worker. Heartbeats extend it. |

## Queue guarantees

1. **No silent gaps.** A build is complete only when every test in the manifest has a recorded outcome. A worker exits 0 only after the coordinator confirms that.
2. **At-least-once execution.** A file may run more than once when a lease expires (a dead or stalled worker). It never runs zero times.
3. **First complete report wins.** Once a file is done, later reports for it are acknowledged as duplicates and change nothing.
4. **Every request is retryable.** Joins, reports and releases are idempotent. Claims carry a client-generated `request` ID; a retried claim returns the original answer.
5. **Same suite or refusal.** A worker whose manifest digest differs from the build's is refused with `409 manifest_mismatch`, unless it asked to match by position and its names differ only in their parameters.

## Transport

JSON over HTTPS. Every path is under `/v0/builds/{build}/`, with the build ID URL-encoded. Authentication is `Authorization: Bearer <token>` (not enforced by the local coordinator). The token is either:

- **A GitHub Actions OIDC token** whose audience is the coordinator's origin (such as `https://hopper.example`). The coordinator checks GitHub's signature and reads the repository from it. Build IDs are private to a repository: two repositories using the same ID get two builds. The token expires within minutes, so a worker replaces it as the run goes on.
- **A shared token** the coordinator was configured with.

A missing, expired or invalid token gets `401`, and a repository the coordinator does not serve gets `403`.

Every POST body includes:

```json
{ "worker": "runner-3", "attempt": 1 }
```

Errors are `{"error": "<code>", "message": "<what to do>"}` with status 400, 401, 403, 404, 409 or 422. Clients retry on connection errors, 429 and 5xx with exponential backoff, and give up after a deadline (pytest-hopper: 60 s by default), failing the run.

## Operations

### `POST join`

```json
{ "worker": "w1", "attempt": 1,
  "manifest": { "digest": "sha256:…", "files": [ { "path": "tests/test_a.py", "tests": [ { "id": "tests/test_a.py::test_x", "duration": 0.42 } ] } ] },
  "shard": "2", "shards": 4,
  "environment": { "python": "3.12.8", "platform": "linux", "pytest": "9.2.0" } }
```

Creates the build if it does not exist. A higher `attempt` than the build's starts that attempt. The queue answer is unchanged:

```json
{ "build": "…", "attempt": 1, "state": "running", "lease_ttl_ms": 30000, "heartbeat_ms": 5000 }
```

`shard` is optional and names the CI shard the worker runs on. Each shard has one worker per attempt: a second one gets `409 shard_taken`. Without this, running pytest again on a finished build would find nothing left to do and pass, even if the first run had failures; and two configurations sharing a build ID by mistake would each run only part of the suite. A retried join from the same worker is accepted.

Errors: `409 manifest_mismatch` (the message and the `extra` and `missing` lists give examples of the tests that differ, and `only_parameters_differ` says whether matching by position would accept the worker), `409 stale_attempt` (the build has moved to a later attempt), `409 shard_taken` (another worker of this attempt runs on that shard).

**Matching by position.** With `"match_by_position": true` in the request, a worker whose digest differs is accepted if every difference is in the parameters of a test's name (the part in brackets). The files must be the same. In a file whose names are not all equal, the tests must line up in manifest order, so each file's `tests` are sent in collection order: each pair is either equal, or two names of the same function that the other side does not have. The answer then maps the build's name to the worker's for every test that differs:

```json
{ "renames": { "tests/test_a.py::test_x[0.30000000000000004]": "tests/test_a.py::test_x[0.3]" } }
```

Leases, reports and status always use the build's names; the worker translates. The answer depends only on the build's manifest and the request, so a retried join gets the same one.

#### Fixed answer

Sending `shards` advertises support for a fixed answer. Send it only when both values are known whole numbers with `1 <= shard <= shards`. The shard identifier stays a string and the count is a JSON number.

The coordinator chooses once per build on attempt 1. A build first seen at a later attempt always uses the queue. For a capable worker over the monthly queue allowance the coordinator can return:

```json
{ "build": "…", "attempt": 1, "mode": "static", "reason": "over_limit",
  "message": "Monthly queue allowance used. Check your plan.",
  "files": [ { "path": "tests/test_a.py", "tests": ["tests/test_a.py::test_x"] } ],
  "renames": {} }
```

The coordinator computes and saves one partition for the build. Together the parts cover the manifest exactly once. A retried join and every later attempt return the same whole part for that shard. A different or missing count or an invalid shard on a fixed build gets `409 shards_mismatch`.

Workers never split this answer locally. Translate the build's names with `renames` as above, validate the entire part, then run it in local collection order. An empty `files` list passes. There are no claims, heartbeats, reports, releases or final confirmation. These operations return `409 static_build`. CI must require every shard to pass.

### `POST claim`

```json
{ "worker": "w1", "attempt": 1, "request": "6f1c…", "want_ms": 700 }
```

`want_ms` is optional. It asks for at least that much estimated work: the coordinator adds the next longest pending files to the lease until their estimates reach it (capped at 10 s and 64 files). A worker far from the coordinator uses it so that files shorter than a round trip do not leave it idle between claims. Without it, a lease holds one file.

Returns one of:

```json
{ "kind": "lease", "lease": { "id": "1.7", "files": [ { "path": "tests/test_a.py", "tests": ["…"] } ], "expires_in_ms": 30000 } }
{ "kind": "wait", "retry_ms": 500 }
{ "kind": "complete" }
```

`wait` means workers, possibly this one, hold the remaining files, or their reports have not landed yet. Keep polling: if one dies, its lease expires and the file is handed out again. Files are handed out longest first, by known duration.

A lease's files can be reported in separate requests. It stays live, and needs heartbeats, until every one of its files is reported or it is released; when it expires, its unreported files go back to pending.

### `POST heartbeat`

```json
{ "worker": "w1", "attempt": 1, "leases": ["1.7"] }
```

Returns `{"active": [...], "lost": [...]}`. A lost lease is not fatal: the worker may still finish and report the file.

### `POST report`

```json
{ "worker": "w1", "attempt": 1,
  "files": [ { "lease": "1.7", "file": "tests/test_a.py",
               "results": [ { "id": "tests/test_a.py::test_x", "outcome": "passed", "duration": 0.41 } ] } ] }
```

One request can report several finished files, from one lease or many, so that a run of short files does not cost a round trip each.

`outcome` is one of `passed`, `failed`, `skipped`, `error`, `xfailed`, `xpassed`. Each file's results must name exactly the tests the lease granted for that file, or the coordinator answers `422 incomplete_report`. Returns an answer per file, in order; `duplicate` means the file was already done:

```json
{ "files": [ { "file": "tests/test_a.py", "accepted": true, "duplicate": false } ] }
```

Files are recorded independently: if one is refused, the request fails, but the files before it stay recorded. Sending the request again is safe, since those come back as duplicates.

A report on an expired lease is accepted if nobody has finished the file yet.

### `POST release`

```json
{ "worker": "w1", "attempt": 1, "leases": ["1.8"] }
```

Hands unstarted files back at once, for example when the worker stops on `-x`.

### `GET status`

```json
{ "build": "…", "attempt": 1, "state": "complete", "workers": 4,
  "files": { "pending": 0, "leased": 0, "done": 212 },
  "totals": { "tests": 1834, "passed": 1830, "failed": 1, "skipped": 3, "error": 0, "xfailed": 0, "xpassed": 0, "missing": 0 },
  "failed": ["tests/test_b.py::test_y"] }
```

## Worker exit codes (pytest-hopper)

| Code | Meaning |
|---|---|
| 0 | Every test this worker ran passed, and the queue is complete. For a fixed split only this shard’s share is confirmed. |
| 1 | A test this worker ran failed. |
| 3 | The coordinator was unreachable, coverage could not be confirmed, or the join mode or fixed assignment was invalid. |
| 4 | The coordinator refused this worker, for example because its collection differs from the build's. |
