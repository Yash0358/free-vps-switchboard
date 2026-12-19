# Free VPS Switchboard

An experimental, open-source project for exploring provider-neutral application switching and recovery.

The current release includes a static provider planner, a working local switching dashboard, and a separate filesystem recovery simulation. **Remote VPS deployment and recovery are not implemented yet.** The local dashboard controls two Python processes on your computer; it does not connect to cloud accounts or move workloads between VPS providers.

Licensed under [MIT](LICENSE). This source package is ready for review and local use; preparing it does not publish it to GitHub or deploy a website.

![Local switching dashboard with healthy servers and persistent counter](docs/images/dashboard.jpg)

*Screenshot from an isolated disposable local demo. Test addresses, process IDs and counter values are illustrative.*

## Requirements

- Python 3.10 or newer, with the standard `sqlite3` module.
- A modern browser.
- Node.js only if you want to run the optional provider-planner interaction checks.
- No Python packages, cloud account, payment card, Docker, or GitHub connection are required for the local demo.

## Start the local switching dashboard

From the project root:

```sh
python local-lab/dashboard.py
```

On systems where Python is named `python3`, substitute `python3` for `python`.

Open **http://127.0.0.1:8000/**. The dashboard starts and owns:

| Component | Address |
| --- | --- |
| Dashboard and gateway | `127.0.0.1:8000` |
| App server A | `127.0.0.1:18081` |
| App server B | `127.0.0.1:18082` |

These three ports must be free. Startup refuses an occupied port; it does not terminate the process using it. The app binds only to loopback and does not change firewalls, DNS, system services, or other applications. Run one dashboard instance at a time.

Use **Add 1**, switch between A and B, and check that the saved counter stays the same. **Stop A/B** simulates a failure: traffic moves to a healthy server and the stopped process restarts automatically. A recovered standby does not automatically take traffic back. The event log records switching, recovery, and counter results.

Stop the lab with **Ctrl+C in its terminal**. Its counter remains saved in `local-lab/lab-data/counter.sqlite3`. Restarting the dashboard reuses that database. Do not delete `lab-data/` if you want to keep the value and saved request history. The event log and initial route reset each session; B is initially selected.

If neither server is healthy, the gateway temporarily returns HTTP 503 and cannot accept new counter writes. The dashboard stays available while automatic recovery runs. A brief interruption during detection or restart is expected.

## Shared storage requirements

For a future multi-provider deployment, application instances must be able to access their persistent state independently of any individual VPS disk. A shared database is part of that requirement, not the entire requirement.

| Application data | Recommended placement |
| --- | --- |
| Database records | An external database reachable by all app servers |
| Uploaded images and documents | Shared object storage or another durable file service |
| Login sessions, queues and background-job state | A shared service or durable database |
| Code and configuration | Reproducible deployment artifacts; secrets supplied separately |
| Temporary files and disposable cache | Local VPS storage can be appropriate |

**Local VPS files are not automatically synchronized.** If an app writes uploads to server A's disk, server B cannot serve those uploads just because both use the same database. Users must adapt their applications and operate appropriate storage services. The current tool does not automatically detect every local-storage dependency.

Our local demo deliberately uses one SQLite file shared by two processes on the **same computer**. It does not share that file across a network or replicate it between machines. Do not mount this SQLite file on arbitrary network storage as a substitute for a multi-host database design.

A shared database does not guarantee zero data loss, uninterrupted service, or maximum speed. Its own availability, backups, latency, transaction semantics, and recovery procedures matter. See [storage and architecture](docs/architecture.md).

## Counter update and retry behavior

Each logical increment has a unique request ID. The counter change and that ID's result commit in one SQLite transaction. Retrying the same ID returns the saved result without applying another increment, including after a backend or dashboard restart.

The browser retains an unconfirmed request ID in this tab's session storage and offers **Retry pending increment**. Do not generate a new ID for an uncertain update: that represents a new increment. Closing the tab can discard its pending session state. Saved server-side request records remain in the database; no pruning is currently implemented.

This is a lab demonstration, not a blanket exactly-once delivery guarantee. A database loss, deleted request history, incorrectly reused IDs, or a client that abandons its pending operation can invalidate the intended behavior. See [API and testing](docs/testing.md).

## Other included tools

### Provider comparison and runbook planner

```sh
python -m http.server 8001 --bind 127.0.0.1 --directory web
```

Open http://127.0.0.1:8001/. This static interface compares provider offers, estimates workload fit, builds fallback chains, and generates a planning runbook. Its browser switch walkthrough is a simulation and is not connected to the live local dashboard.

Provider evidence is a **7 December 2026 snapshot**, not live capacity, account eligibility, pricing, or uptime monitoring. Always check the official links before relying on an offer. A credit-funded trial is not permanent free hosting.

### Filesystem recovery simulation

```sh
python cli-demo/switchboard.py demo init
python cli-demo/switchboard.py demo status
python cli-demo/switchboard.py demo plan
python cli-demo/switchboard.py demo recover --fenced
python cli-demo/switchboard.py demo verify
```

This copies sample data between local folders. `--fenced` is an operator attestation only: it does not stop a real writer or fence a server. See the [CLI guide](cli-demo/README.md).

## Run checks

From the project root:

```sh
python -m unittest discover -s tests -p "test_*.py"
node tests/check.cjs
node --check web/app.js
node --check web/providers.js
```

Python tests use temporary databases and simulation folders. Unit tests mock the controller interfaces; crash tests launch disposable workers; a controller integration test starts its own app processes on OS-assigned loopback ports. The integration test excludes ports 4321, 8000, 18081 and 18082. It never contacts the running dashboard or stops any existing server. Node checks exercise the static planner in a simulated DOM. These tests do not validate a real cloud deployment. See [the test guide](docs/testing.md) for test scope and platform limits.

The standard suite also starts an isolated HTTP dashboard on a random loopback port to test token validation, Host/Origin rejection, invalid actions and duplicate requests.

Optional Chromium browser checks require an additional test-only dependency:

```sh
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
python -m unittest discover -s tests/browser -p "test_*.py" -v
```

GitHub Actions is configured for Linux, macOS and Windows with Python 3.10, 3.11 and 3.13. Chromium browser jobs run on Linux and macOS with Python 3.10. The workflow uses read-only repository permissions and performs checks only; it does not deploy or publish the app. These jobs cannot run on GitHub until the repository is uploaded, and adding the workflow is not evidence that every matrix job has passed.

The standard suite and both Playwright browser tests have passed locally on Windows/Python 3.11. Linux/macOS and the other Python versions remain pending CI validation.

## Limitations and roadmap

Implemented locally: manual switching, health checks, automatic failover, automatic child-process restart with backoff, shared SQLite persistence, and durable request-ID deduplication.

Not implemented: SSH/cloud adapters, remote provisioning, public traffic routing, TLS termination, multi-host database replication, real writer fencing, production authentication, automatic provider allowance renewal, distributed controller coordination, or production storage-dependency detection.

The gateway, local computer, and SQLite disk are shared failure dependencies. Provider-wide recovery cannot be inferred from two local processes. Free capacity and account approvals are outside the tool's control. There is no uptime SLA or guarantee of perpetually free operation.

Next work should define a workload manifest and remote adapter contract, choose a proper external data service, then validate recovery on disposable remote servers. Keep test fault controls isolated from production designs.

## Project layout

```text
local-lab/   Local gateway, app processes, counter and browser controls
web/         Static provider planner and browser simulation
cli-demo/    Independent filesystem recovery simulation
tests/       Controller, recovery, database, crash and static-planner checks
docs/        Architecture, storage requirements, API and test scope
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), and [CHANGELOG.md](CHANGELOG.md). Driver.js assets retain their separate upstream [MIT license](web/driver-LICENSE.txt). Provider names and links do not imply affiliation or endorsement.
