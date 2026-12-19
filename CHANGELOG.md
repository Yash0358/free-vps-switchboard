# Changelog

## Unreleased — review fixes

- Launch stdlib backend workers directly with the base Python interpreter so Windows virtual environments preserve process ownership/PID checks.

- Add Linux/macOS/Windows CI matrices, including Python 3.10.
- Add real HTTP action-authorization tests and optional Chromium browser checks.
- Reject non-ASCII invalid action tokens cleanly.
- Add an isolated-demo screenshot and document CI validation limits.
- Make dashboard node-address labels reflect the configured backend ports.

- Verify backup and staged restore before replacing existing standby data.
- Treat non-object health JSON as unhealthy instead of terminating monitoring.
- Attempt cleanup of every owned child even if stopping one fails.
- Add controller, CLI regression and actual subprocess transaction-crash tests.
- Remove project-specific wording from provider notes and clarify test/platform coverage.

## 0.1.0 — experimental source package

- Provider comparison, fallback planning and browser simulation.
- Local A/B switching dashboard with health monitoring and automatic failover.
- Automatic recovery of owned failed app processes with restart backoff.
- Shared local SQLite counter and durable request-ID replay protection.
- Authenticated local fault tests at before/after transaction commit boundaries.
- Separate filesystem backup/restore simulation.
- Setup, storage, architecture, contribution and security documentation.

Remote VPS adapters and production deployment remain future work.
