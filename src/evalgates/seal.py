"""The lock file: the hash of the gates file and the time it was sealed."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from evalgates.errors import InputError, Refusal
from evalgates.util import sha256_bytes, utc_now

LOCK_VERSION = 1


@dataclass(frozen=True)
class SealStatus:
    sealed: bool
    sealed_at: str | None
    lock_path: str


def default_lock_path(gates_path: str | Path) -> Path:
    return Path(str(gates_path) + ".lock")


def read_lock(lock_path: str | Path) -> dict | None:
    """The lock as a dict, or None if there is no lock file."""
    path = Path(lock_path)
    if not path.exists():
        return None
    try:
        lock = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refusal(f"the lock file '{lock_path}' cannot be read: {exc}") from None
    if not isinstance(lock, dict) or not isinstance(lock.get("sha256"), str):
        raise Refusal(f"the lock file '{lock_path}' is not a lock file written by evalgates seal")
    return lock


def write_lock(gates_bytes: bytes, gates_path: str | Path, lock_path: str | Path, force: bool = False) -> dict:
    """Seal the gates. An existing lock for different gates is not replaced unless force is set."""
    digest = sha256_bytes(gates_bytes)
    existing = read_lock(lock_path)
    if existing is not None and existing["sha256"] != digest and not force:
        raise Refusal(
            f"'{lock_path}' already seals different gates. Sealing again would hide that the gates "
            "changed. Use --force only if you mean to replace the seal."
        )
    if existing is not None and existing["sha256"] == digest:
        return existing
    lock = {
        "evalgates_lock": LOCK_VERSION,
        "gates_file": Path(gates_path).name,
        "sha256": digest,
        "sealed_at": utc_now(),
    }
    try:
        Path(lock_path).write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        raise InputError(f"cannot write the lock file '{lock_path}': {exc.strerror or exc}") from None
    return lock


def verify_seal(gates_sha: str, lock_path: str | Path, unsealed: bool = False) -> SealStatus:
    """Refuses if the gates differ from the lock. A missing lock is refused unless unsealed is set."""
    lock = read_lock(lock_path)
    if lock is None:
        if unsealed:
            return SealStatus(False, None, str(lock_path))
        raise Refusal(
            f"no lock file at '{lock_path}'. Seal the gates before the run with `evalgates seal`, "
            "or pass --unsealed to see a verdict that carries no promise."
        )
    if lock["sha256"] != gates_sha:
        raise Refusal(
            f"the gates file no longer matches its lock. Sealed hash {lock['sha256']}, "
            f"hash now {gates_sha}. The pass marks were edited after they were sealed."
        )
    return SealStatus(True, lock.get("sealed_at"), str(lock_path))
