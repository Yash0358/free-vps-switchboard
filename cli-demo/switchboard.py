#!/usr/bin/env python3
"""Local-only recovery-flow prototype. It never connects to a VPS or network."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def _on_rmtree_error(func, path, exc_info):
    """shutil.rmtree onerror handler: clear the read-only bit and retry.

    Directories created under OneDrive on Windows can carry the read-only
    attribute, which makes shutil.rmtree fail. This keeps reset local and
    simulated; no external system is touched.
    """
    os.chmod(path, stat.S_IWRITE)
    func(path)

ROOT = Path(__file__).resolve().parent
DEMO = ROOT / ".switchboard-demo"
PRIMARY = DEMO / "hosts" / "primary"
STANDBY = DEMO / "hosts" / "standby"
BACKUPS = DEMO / "independent-backups"
APP_FILE = Path("workload") / "state.json"


def canonical_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RuntimeError(f"Required demo file is missing: {path.relative_to(ROOT)}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON in {path.relative_to(ROOT)}: {exc}") from exc
    if not isinstance(value, dict):
        raise RuntimeError(f"Expected a JSON object in {path.relative_to(ROOT)}")
    return value


def load_inventory() -> dict:
    """Load and validate the local host fixture before commands use it."""
    inventory = load_json(DEMO / "hosts.json")
    for role in ("primary", "standby"):
        host = inventory.get(role)
        if not isinstance(host, dict):
            raise RuntimeError(f"Host inventory must contain a '{role}' object.")
        for field in ("kind", "architecture"):
            if not isinstance(host.get(field), str) or not host[field].strip():
                raise RuntimeError(f"Host inventory '{role}.{field}' must be a non-empty string.")
        if not isinstance(host.get("container_runtime"), bool):
            raise RuntimeError(f"Host inventory '{role}.container_runtime' must be true or false.")
        for field in ("available_ram_gb", "available_disk_gb"):
            value = host.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                raise RuntimeError(f"Host inventory '{role}.{field}' must be a non-negative number.")
    return inventory


def initialize(reset: bool = False) -> None:
    if DEMO.exists():
        if not reset:
            print(f"Demo already exists at {DEMO.relative_to(ROOT)}.")
            print("Run 'python switchboard.py demo reset' to recreate the local fixture.")
            return
        shutil.rmtree(DEMO, onerror=_on_rmtree_error)

    primary_data = {
        "service": "sample-counter",
        "revision": 1,
        "message": "This state exists on the simulated primary.",
    }
    (PRIMARY / APP_FILE).parent.mkdir(parents=True, exist_ok=True)
    (PRIMARY / APP_FILE).write_bytes(canonical_bytes(primary_data))
    (STANDBY / "workload").mkdir(parents=True, exist_ok=True)
    BACKUPS.mkdir(parents=True, exist_ok=True)
    (DEMO / "hosts.json").write_text(
        json.dumps(
            {
                "primary": {
                    "kind": "simulated-linux-host",
                    "architecture": "x86_64",
                    "container_runtime": True,
                    "available_ram_gb": 2,
                    "available_disk_gb": 10,
                },
                "standby": {
                    "kind": "simulated-linux-host",
                    "architecture": "x86_64",
                    "container_runtime": True,
                    "available_ram_gb": 2,
                    "available_disk_gb": 10,
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print("Created a local two-host simulation.")
    print(f"Primary state: {PRIMARY.relative_to(ROOT) / APP_FILE}")
    print(f"Standby:      {STANDBY.relative_to(ROOT)}")
    print(f"Backups:      {BACKUPS.relative_to(ROOT)}")
    print("No network access or real server changes were made.")


def safety_checks(inventory: dict) -> list[tuple[str, bool, str]]:
    """Return (name, passed, detail) for each preflight safety check.

    Every check is local and simulated: file presence, host-inventory values,
    and directory state under .switchboard-demo/. No host is contacted.
    """
    primary = inventory.get("primary", {})
    standby = inventory.get("standby", {})
    primary_state = PRIMARY / APP_FILE

    return [
        (
            "Primary workload state file exists",
            primary_state.is_file(),
            f"present at {primary_state.relative_to(ROOT)}"
            if primary_state.is_file()
            else "missing",
        ),
        (
            "Primary and standby architecture match",
            primary.get("architecture") == standby.get("architecture"),
            f"primary={primary.get('architecture')}, standby={standby.get('architecture')}",
        ),
        (
            "Standby has a container runtime",
            bool(standby.get("container_runtime")),
            f"container_runtime={bool(standby.get('container_runtime'))}",
        ),
        (
            "Standby meets the sample RAM requirement (>= 1 GB)",
            standby["available_ram_gb"] >= 1,
            f"available_ram_gb={standby.get('available_ram_gb')}",
        ),
        (
            "Standby meets the sample disk requirement (>= 1 GB)",
            standby["available_disk_gb"] >= 1,
            f"available_disk_gb={standby.get('available_disk_gb')}",
        ),
        (
            "Independent backup location exists",
            BACKUPS.is_dir(),
            str(BACKUPS.relative_to(ROOT)),
        ),
    ]


def preflight() -> tuple[dict, list[str]]:
    inventory = load_inventory()
    issues: list[str] = []
    for name, ok, detail in safety_checks(inventory):
        if not ok:
            issues.append(f"{name}: {detail}")
    return inventory, issues


def show_plan() -> int:
    try:
        inventory = load_inventory()
        checks = safety_checks(inventory)
    except (RuntimeError, ValueError, TypeError) as exc:
        print(f"Preflight stopped: {exc}", file=sys.stderr)
        return 2

    print("RECOVERY PLAN — SIMULATION ONLY")
    print()
    print("Hosts:")
    print(f"  Primary: {inventory['primary']['kind']} ({inventory['primary']['architecture']})")
    print(f"  Standby: {inventory['standby']['kind']} ({inventory['standby']['architecture']})")
    print("Workload: sample-counter; persistent state file; 1 GB RAM / 1 GB disk")
    print()
    print("Safety checks (preflight):")
    all_ok = True
    for name, ok, detail in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
        if not ok:
            all_ok = False
    print()
    if not all_ok:
        print("BLOCKED: recovery cannot proceed until the failed checks above are resolved.")
        print("Dry run only: no files were changed.")
        return 2

    print("Proposed simulated recovery changes:")
    print("  - Copy the primary workload state file through the independent backup folder.")
    print("  - Verify the copy with SHA-256 at the backup and at the restore target.")
    print("  - Replace the standby workload state file with the verified copy.")
    print("  - Record last-recovery.json with checksums and the fencing attestation.")
    print("  - No routing or DNS changes. No real host is contacted or modified.")
    print()
    print("Sequence: preflight -> independent backup -> restore -> checksum verify -> health check")
    print("Approval required: fence the old writer before recovery (rerun with --fenced).")
    print("Dry run only: no files were changed.")
    return 0


def recover(fenced: bool) -> int:
    temporary = None
    if not fenced:
        print(
            "Refusing recovery: first confirm the old writer is stopped or fenced. "
            "For this local demo, rerun with --fenced after understanding that it is only an attestation.",
            file=sys.stderr,
        )
        return 3

    try:
        _, issues = preflight()
        if issues:
            print("Recovery blocked:", file=sys.stderr)
            for issue in issues:
                print(f"  - {issue}", file=sys.stderr)
            return 2

        print("Safety checks: all preflight checks passed for the simulated fixture.")

        source = PRIMARY / APP_FILE
        source_hash = digest(source)
        # Keep repeated recoveries in the same second from overwriting backups.
        stamp = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}-{time.time_ns()}Z"
        backup = BACKUPS / f"sample-counter-{stamp}.json"
        backup.write_bytes(source.read_bytes())
        backup_hash = digest(backup)
        if source_hash != backup_hash:
            print("Recovery verification failed: backup checksum differs; standby unchanged.", file=sys.stderr)
            return 4

        target = STANDBY / APP_FILE
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".json.partial")
        temporary.write_bytes(backup.read_bytes())
        target_hash = digest(temporary)
        if source_hash != backup_hash or source_hash != target_hash:
            print("Recovery verification failed: source, backup, and target checksums differ.", file=sys.stderr)
            return 4
        temporary.replace(target)

        result = {
            "service": "sample-counter",
            "status": "restored-and-verified",
            "source_sha256": source_hash,
            "backup": backup.relative_to(ROOT).as_posix(),
            "target": target.relative_to(ROOT).as_posix(),
            "routing_changed": False,
            "operator_fenced_old_writer": True,
            "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        }
        record_path = DEMO / "last-recovery.json"
        record_temp = record_path.with_suffix(".json.partial")
        record_temp.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        record_temp.replace(record_path)
        print("Simulation recovery completed and verified.")
        print(f"Backup:  {backup.relative_to(ROOT)}")
        print(f"Target:  {target.relative_to(ROOT)}")
        print(f"SHA-256: {target_hash}")
        print("Health check: sample state file is readable.")
        print("Routing was not changed. No real host was contacted.")
        return 0
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        print(f"Recovery stopped safely: {exc}", file=sys.stderr)
        return 5
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError as exc:
                print(f"Could not clean up staged restore: {exc}", file=sys.stderr)


def show_status() -> int:
    try:
        inventory = load_inventory()
    except (RuntimeError, ValueError, TypeError) as exc:
        print(f"Simulation not initialized: {exc}", file=sys.stderr)
        print("Start with: python switchboard.py demo init", file=sys.stderr)
        return 2

    print("SIMULATION STATE — SIMULATION ONLY")
    print()
    print("Hosts:")
    print(f"  Primary: {inventory['primary']['kind']} ({inventory['primary']['architecture']})")
    print(f"  Standby: {inventory['standby']['kind']} ({inventory['standby']['architecture']})")
    print()
    print("Workload state files:")
    for label, host_dir in (("Primary", PRIMARY), ("Standby", STANDBY)):
        state = host_dir / APP_FILE
        if state.is_file():
            try:
                value = load_json(state)
                print(f"  {label}: {state.relative_to(ROOT)}")
                for line in json.dumps(value, indent=2).splitlines():
                    print(f"    {line}")
            except (RuntimeError, ValueError, TypeError) as exc:
                print(f"  {label}: {state.relative_to(ROOT)} — unreadable: {exc}")
        else:
            print(f"  {label}: {state.relative_to(ROOT)} — not present")
    print()
    print("Independent backups:")
    if BACKUPS.is_dir():
        backups = sorted(BACKUPS.glob("*.json"))
        if backups:
            for backup in backups:
                print(f"  - {backup.relative_to(ROOT)} (sha256={digest(backup)[:16]}...)")
        else:
            print("  (none)")
    else:
        print("  missing")
    print()
    last_recovery = DEMO / "last-recovery.json"
    if last_recovery.is_file():
        print("Last recovery record:")
        try:
            record = load_json(last_recovery)
            print(f"  Status:        {record.get('status')}")
            print(f"  Target:        {record.get('target')}")
            print(f"  Source SHA-256:{record.get('source_sha256')}")
            print(f"  Recorded at:   {record.get('recorded_at_utc')}")
            print(f"  Fenced:        {record.get('operator_fenced_old_writer')}")
        except (RuntimeError, ValueError, TypeError) as exc:
            print(f"  unreadable: {exc}")
    else:
        print("No recovery has been recorded yet.")
    print("No network access or real server changes were made.")
    return 0


def verify_recovery() -> int:
    last_recovery = DEMO / "last-recovery.json"
    if not last_recovery.is_file():
        print(
            "No recovery record found. Run 'python switchboard.py demo recover --fenced' first.",
            file=sys.stderr,
        )
        return 2
    try:
        record = load_json(last_recovery)
    except (RuntimeError, ValueError, TypeError) as exc:
        print(f"Recovery record unreadable: {exc}", file=sys.stderr)
        return 2

    if record.get("service") != "sample-counter" or record.get("status") != "restored-and-verified":
        print("Recovery record has an unsupported service or status.", file=sys.stderr)
        return 2

    def recorded_path(key: str, expected_parent: Path, expected_name: str | None = None) -> Path:
        raw = record.get(key)
        if not isinstance(raw, str) or not raw:
            raise RuntimeError(f"Recovery record field '{key}' must be a non-empty relative path.")
        candidate = Path(raw)
        if candidate.is_absolute():
            raise RuntimeError(f"Recovery record field '{key}' must be relative to this project.")
        resolved = (ROOT / candidate).resolve()
        if resolved.parent != expected_parent.resolve():
            raise RuntimeError(f"Recovery record field '{key}' points outside its expected demo location.")
        if expected_name is not None and resolved.name != expected_name:
            raise RuntimeError(f"Recovery record field '{key}' does not name the expected file.")
        return resolved

    try:
        backup_path = recorded_path("backup", BACKUPS)
        target_path = recorded_path("target", STANDBY / APP_FILE.parent, APP_FILE.name)
    except (RuntimeError, OSError, ValueError) as exc:
        print(f"Recovery record path rejected: {exc}", file=sys.stderr)
        return 2

    source = PRIMARY / APP_FILE
    recorded_source_hash = record.get("source_sha256")
    if (
        not isinstance(recorded_source_hash, str)
        or len(recorded_source_hash) != 64
        or any(char not in "0123456789abcdef" for char in recorded_source_hash.lower())
    ):
        print("Recovery record has an invalid source SHA-256 value.", file=sys.stderr)
        return 2

    print("VERIFY SIMULATED RECOVERY — SIMULATION ONLY")
    print()

    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str) -> None:
        results.append((name, ok, detail))

    source_ok = source.is_file()
    check(
        "Primary workload state file readable",
        source_ok,
        str(source.relative_to(ROOT)) if source_ok else "missing",
    )
    try:
        source_hash = digest(source) if source_ok else None
    except OSError as exc:
        source_hash = None
        check("Primary workload state file readable", False, str(exc))

    backup_ok = backup_path.is_file()
    check(
        "Independent backup file exists",
        backup_ok,
        str(backup_path.relative_to(ROOT.resolve())) if backup_ok else "missing",
    )
    try:
        backup_hash = digest(backup_path) if backup_ok else None
    except OSError as exc:
        backup_hash = None
        check("Independent backup file readable", False, str(exc))

    target_ok = target_path.is_file()
    check(
        "Standby workload state file readable (health check)",
        target_ok,
        str(target_path.relative_to(ROOT.resolve())) if target_ok else "missing",
    )
    try:
        target_hash = digest(target_path) if target_ok else None
    except OSError as exc:
        target_hash = None
        check("Standby workload state file readable (health check)", False, str(exc))

    hashes_match = bool(
        source_hash and backup_hash and target_hash and source_hash == backup_hash == target_hash
    )
    check("SHA-256 matches across source, backup, and target", hashes_match, source_hash or "-")

    matches_record = bool(recorded_source_hash and source_hash == recorded_source_hash)
    check(
        "Source checksum matches last-recovery.json record",
        matches_record,
        recorded_source_hash or "-",
    )

    print()
    for name, ok, detail in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    print()
    if all(ok for _, ok, _ in results):
        print("Verification passed: the simulated restore is intact and unchanged.")
        print("No host was contacted; only local files were inspected.")
        return 0
    print("Verification failed: do not treat the standby as recovered until re-checked.", file=sys.stderr)
    return 1


def demo_command(args: argparse.Namespace) -> int:
    if args.action == "init":
        initialize()
        return 0
    if args.action == "reset":
        initialize(reset=True)
        return 0
    if not DEMO.exists():
        print("No simulation found. Start with: python switchboard.py demo init", file=sys.stderr)
        return 2
    if args.action in ("status", "inspect"):
        return show_status()
    if args.action == "plan":
        return show_plan()
    if args.action == "recover":
        return recover(fenced=args.fenced)
    if args.action == "verify":
        return verify_recovery()
    return 2


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Local-only prototype for planning and simulating manual VPS recovery."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    demo_parser = subparsers.add_parser("demo", help="run the filesystem-only two-host simulation")
    demo_parser.add_argument(
        "action",
        choices=("init", "reset", "status", "inspect", "plan", "recover", "verify"),
        help=(
            "initialize or reset the fixture, inspect primary/standby state "
            "(status/inspect), review a dry-run plan, simulate recovery, or verify a recovery"
        ),
    )
    demo_parser.add_argument(
        "--fenced",
        action="store_true",
        help="attest that the old writer is fenced; required for the simulated recovery action",
    )
    args = parser.parse_args()
    if args.command == "demo":
        return demo_command(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
