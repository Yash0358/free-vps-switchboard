# Free VPS Switchboard — prototype

This is a **local simulation only** of the first proposed recovery workflow. It does not use SSH, containers, provider APIs, cloud credentials, or the network. It never changes any real VPS.

The simulation copies one JSON workload-state file from a simulated primary directory to a simulated standby directory through a separate local backup folder. It verifies the copy with SHA-256 and requires an explicit simulated fencing attestation before recovery.

## Requirements

- Python 3.10 or later
- No third-party packages

## Try it: the local demo flow

Run these commands from this directory. Every command is local and simulated; no real host, network, or cloud account is involved.

### 1. Initialize or reset the simulated environment

Create the two-host fixture (simulated primary, simulated standby, and an independent backup folder):

    python switchboard.py demo init

Recreate the fixture from scratch (this clears `.switchboard-demo/`):

    python switchboard.py demo reset

### 2. Inspect the current primary and standby state

    python switchboard.py demo status

(alias: `python switchboard.py demo inspect`)

Shows the host inventory, the workload state file on each host, the independent backups, and the last recovery record (if any).

### 3. Review the proposed recovery plan

    python switchboard.py demo plan

A dry run. It lists the hosts, runs the preflight safety checks, and describes exactly what a simulated recovery would change. Nothing is modified.

### 4. See the safety checks and understand what the simulated recovery changes

`demo plan` prints every preflight check as `[PASS]` or `[FAIL]` — primary state present, architecture match, standby RAM/disk and container runtime, and the independent backup location. If any check fails, recovery is blocked.

The host inventory is validated before it is used. Missing host objects, incorrect field types, and negative resource values produce a readable error instead of a Python traceback.

Recovery itself refuses to run until you attest that the old writer is fenced:

    python switchboard.py demo recover

This stops with an error. After you understand that `--fenced` is only a local attestation (it does not stop a process or fence any host), run:

    python switchboard.py demo recover --fenced

This copies the primary state through the backup folder, verifies SHA-256 at the backup and at the restore target, replaces the standby state file, and writes `last-recovery.json`. Routing and DNS are never changed, and no real host is contacted.

Each recovery uses a unique backup filename so repeated runs do not overwrite earlier simulated backups. The recovery record is written atomically.

### 5. Verify the result afterward

    python switchboard.py demo verify

Recomputes SHA-256 across the primary state, the backup, and the standby target, and compares them to `last-recovery.json`. Confirms the simulated restore is intact without contacting any host.

Verification rejects recovery-record paths that are absolute or point outside the expected local backup/standby folders.

## All demo commands

| Command | What it does |
|---|---|
| `demo init` | Creates the local two-host simulation fixture. |
| `demo reset` | Clears `.switchboard-demo/` and recreates the fixture. |
| `demo status` | Inspects primary/standby state, backups, and last recovery record. |
| `demo inspect` | Alias for `demo status`. |
| `demo plan` | Dry run: preflight safety checks and proposed changes. |
| `demo recover` | Refuses until the old writer is attested fenced (exit error). |
| `demo recover --fenced` | Simulates recovery: backup, restore, checksum verify, record. |
| `demo verify` | Re-verifies a completed simulated recovery by SHA-256. |

All simulated data lives in `.switchboard-demo/` next to the script. Remove that directory or use `demo reset` to clear it. No data leaves this machine.

## Prototype limitations

- The `--fenced` option is only a user attestation for this local demonstration. It does not stop a process or fence any host.
- The "health check" only verifies that the sample state file can be read.
- Routing and DNS remain manual.
- No real-server operations are implemented. Do not treat this prototype as a production recovery tool.

## Intended next implementation step

Keep the interfaces provider-neutral and add a separately reviewed SSH host adapter only after the manifest, backup behavior, fencing contract, and recovery interruption behavior have been designed.
