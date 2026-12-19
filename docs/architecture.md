# Architecture and storage

## Current local dashboard

```text
Browser -> local gateway :8000 -> owned app A :18081
                              -> owned app B :18082
                                     |
                              shared SQLite file
```

The gateway owns the app subprocess handles. Stop and restart act on those handles, never on an arbitrary process discovered by port. Health checks verify node identity and PID. All services bind to `127.0.0.1`.

Monitoring checks every 0.5 seconds and uses two failed checks before scheduled recovery. Requests can select a healthy alternate sooner. Recovery workers wait briefly, replace the failed owned process, and check readiness. Failed restarts back off from 2 seconds to at most 30 seconds. Recovery does not automatically move traffic away from a healthy survivor.

## Durable increments

`counter_store.py` uses an immediate SQLite transaction. A new request ID increments the counter and records its result atomically. A repeated ID returns its original value and original applying node, which can be older than the current counter value. The dashboard refreshes the live value separately.

A crash before commit leaves the operation unapplied; retrying its ID applies it once. A crash after commit but before the reply leaves a saved result; retrying retrieves it. This requires intact durable storage and clients that retain and reuse their IDs. The ledger grows without automatic retention limits in this prototype.

## Future multi-host use

The local shared SQLite file is not a remote storage adapter. Separate VPS disks do not share it. Future app deployments need an external database, shared uploaded-file storage, and suitable durable session/job state. Avoid relying on local disk for authoritative data that another node must immediately see.

Storage-service backups and recovery must be independent of the app servers. Authentication, encrypted transport, least-privilege database credentials, schema compatibility, connection limits, cross-provider egress and latency require explicit design. A shared service may itself fail; this project does not solve that service's availability.

Restarting or routing to a second app does not provide database replication or fence another writer. These features must be designed and tested separately before claims about remote recovery or production correctness.

## Filesystem recovery simulation

The independent CLI validates the backup checksum, writes a staged restore, validates that staged checksum, and only then atomically replaces the standby file. Verification failure preserves the previous standby and recovery record. This is not a distributed or power-loss-atomic transaction across both the standby file and recovery metadata: a failure after replacement but before metadata publication may leave an older record. The CLI is still a disposable simulation, not a production recovery engine.
