# Tests and API

## Repeatable source checks

Run the README's commands from the project root. The Python suite covers:

- Temporary SQLite databases: atomic rollback, durable replay, request ID validation, concurrent duplicate submissions, and integrity checks.
- Real disposable subprocess crashes immediately before and after commit: reopen the database, retry the same request through another node identity, and verify one committed result.
- Mocked controller interfaces: malformed health responses, continued monitoring, failover without automatic failback, both-down recovery, standby restart, restart backoff, and cleanup after stop failures.
- Temporary CLI fixtures: a bad backup or staged restore cannot replace existing standby data or the previous recovery record; successful recovery still verifies.

`test_live_controller.py` additionally exercises real HTTP between a controller instance and two owned app processes on OS-assigned loopback ports, with a temporary database. It tests actual before/after-commit backend exits, same-ID retry, automatic failover/restart without failback, both-backends-down recovery, and cleanup. It never starts the public dashboard listener. It explicitly excludes ports 4321, 8000, 18081 and 18082. Tests do not contact existing local servers or terminate unrelated processes. Static-planner checks require Node.js and use a simulated DOM.

`test_http_auth.py` exercises the real dashboard request handlers through an isolated random-port listener: missing/wrong/non-ASCII action tokens, foreign and null origins, unexpected hosts, malformed actions, protected fault endpoints and authorized idempotent writes. There is no login system; these tests cover local action authorization, not production user identity.

Optional browser tests live in `tests/browser/` and are deliberately separate from standard discovery. Install `requirements-browser.txt`, install Chromium with `python -m playwright install chromium`, then run `python -m unittest discover -s tests/browser -p "test_*.py" -v`. They check one-click counter updates, switching, automatic recovery, value persistence after reload, and rejection of a browser-origin action without a token. They create their own fixture and do not use the live lab. Browser screenshots are written under ignored `test-artifacts/`.

The 24 standard tests and both Python Playwright/Chromium browser tests have passed locally on Windows/Python 3.11, including from a virtual environment. Backend workers launch directly with the base interpreter to keep process ownership correct under Windows virtual environments. Local HTTP listeners avoid reverse DNS during startup, and Unix port checks permit reuse after a previous connection closes. Regression checks cover worker selection, DNS-free binding, and real process recovery. `.github/workflows/ci.yml` defines standard jobs for Ubuntu, macOS and Windows with Python 3.10/3.11/3.13, and Chromium jobs for Ubuntu/macOS with Python 3.10. See [GitHub Actions](https://github.com/Yash0358/free-vps-switchboard/actions/workflows/ci.yml) for results at each commit. Remote VPS and disk-failure validation remain outstanding.

CI setup follows [GitHub's Python guidance](https://docs.github.com/en/actions/tutorials/build-and-test-code/python) and [Playwright's CI guidance](https://playwright.dev/python/docs/ci). Browser dependencies are optional and pinned in `requirements-browser.txt`; application runtime still uses the standard library only.

During development, the local lab was also exercised with real child-process crashes before commit and after commit before response, concurrent duplicate HTTP submissions, both backends stopping together, automatic failover/restart, and full dashboard restart. Those are local observations, not evidence of cloud or disk-failure resilience. The live test counter and machine-specific runtime logs are excluded from this source package.

## Authenticated local API

GET `/api/status` returns node health, active route, recovery state, and the session event log. GET `/api/counter` reads the selected backend's current saved value. GET `/health` reads the selected app's health. These reads may trigger route recovery.

POST requests require `Content-Type: application/json`, the dashboard's per-session `X-Lab-Token`, an allowed local Host, and a compatible Origin. The page receives the token at render time. There is no public login or multi-user permission model; do not expose this lab through a public tunnel or reverse proxy.

POST `/api/counter` accepts exactly `{"request_id":"unique-operation-id"}`. IDs must be 8-128 ASCII letters, digits, underscores or hyphens. Keep one ID for every retry of the same logical increment; use a different ID for a new increment. The response includes `value`, `request_id`, serving `node`, original `applied_node`, and `replayed`.

POST `/api/action` accepts an `action` of `switch`, `stop`, or `restart` and a `node` of `a` or `b`. Stop is a simulated failure and triggers automatic recovery.

POST `/api/test/crash-counter` accepts `request_id` and `phase` (`before_commit` or `after_commit`). It intentionally crashes the selected owned test backend at that transaction boundary, then exercises same-ID retry and normal recovery. This authenticated fault endpoint exists for the disposable local lab; it must not become a production management feature.

When no backend is healthy, reads return 503 and unconfirmed updates can fail after bounded retries. Keep the request ID and retry after recovery. An HTTP error alone does not prove that the increment was not committed.
