import hashlib
import json

import pytest

from evalgates.errors import Refusal
from evalgates.seal import read_lock, verify_seal, write_lock
from evalgates.util import sha256_bytes, utc_now

from helpers import GATES, run


def test_hash_is_sha256_of_the_file(work, capsys):
    (work / "gates.toml").write_bytes(b"abc\n")
    code, out = run(capsys, "hash", "gates.toml")
    assert code == 0
    assert out.strip() == hashlib.sha256(b"abc\n").hexdigest()


def test_hash_ignores_line_ending_style():
    assert sha256_bytes(b"a\r\nb\r\n") == sha256_bytes(b"a\nb\n")
    assert sha256_bytes(b"a\nb\n") != sha256_bytes(b"a\nb")
    assert sha256_bytes(b"a\n") != sha256_bytes(b"b\n")


def test_seal_writes_hash_and_time(work, capsys, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1796720400")
    (work / "gates.toml").write_text(GATES, encoding="utf-8")
    code, out = run(capsys, "seal", "gates.toml")
    assert code == 0
    lock = json.loads((work / "gates.toml.lock").read_text(encoding="utf-8"))
    assert lock["sha256"] == sha256_bytes(GATES.encode())
    assert lock["sealed_at"] == "2026-12-08T09:00:00Z"
    assert lock["gates_file"] == "gates.toml"
    assert "sealed_at 2026-12-08T09:00:00Z" in out


def test_clock_without_the_variable_is_real_utc(monkeypatch):
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    stamp = utc_now()
    assert stamp.endswith("Z") and len(stamp) == 20 and stamp.startswith("20")


def test_clock_ignores_a_bad_variable(monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "soon")
    assert utc_now().endswith("Z")


def test_seal_again_with_same_gates_keeps_the_first_time(work, capsys, monkeypatch):
    (work / "gates.toml").write_text(GATES, encoding="utf-8")
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1796720400")
    run(capsys, "seal", "gates.toml")
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1796806800")
    code, out = run(capsys, "seal", "gates.toml")
    assert code == 0 and "2026-12-08T09:00:00Z" in out


def test_seal_refuses_to_replace_a_lock_for_other_gates(work, capsys):
    gates = work / "gates.toml"
    gates.write_text(GATES, encoding="utf-8")
    run(capsys, "seal", "gates.toml")
    old = (work / "gates.toml.lock").read_text(encoding="utf-8")
    gates.write_text(GATES.replace("0.7", "0.6"), encoding="utf-8")
    code, out = run(capsys, "seal", "gates.toml")
    assert code == 2 and "--force" in out
    assert (work / "gates.toml.lock").read_text(encoding="utf-8") == old


def test_seal_force_replaces_the_lock(work, capsys):
    gates = work / "gates.toml"
    gates.write_text(GATES, encoding="utf-8")
    run(capsys, "seal", "gates.toml")
    gates.write_text(GATES.replace("0.7", "0.6"), encoding="utf-8")
    code, _ = run(capsys, "seal", "gates.toml", "--force")
    assert code == 0
    lock = json.loads((work / "gates.toml.lock").read_text(encoding="utf-8"))
    assert lock["sha256"] == sha256_bytes(gates.read_bytes())


def test_seal_refuses_gates_that_do_not_parse(work, capsys):
    (work / "gates.toml").write_text("[[gate]]\nname = 'x'\n", encoding="utf-8")
    code, out = run(capsys, "seal", "gates.toml")
    assert code == 3
    assert not (work / "gates.toml.lock").exists()


def test_seal_missing_file(work, capsys):
    code, out = run(capsys, "seal", "nope.toml")
    assert code == 3 and "cannot read gates file" in out


def test_seal_to_another_lock_path(work, capsys):
    (work / "gates.toml").write_text(GATES, encoding="utf-8")
    code, _ = run(capsys, "seal", "gates.toml", "--lock", "other.lock")
    assert code == 0 and (work / "other.lock").exists()
    assert not (work / "gates.toml.lock").exists()


def test_verify_without_a_lock_when_unsealed():
    status = verify_seal("abc", "nowhere", unsealed=True)
    assert not status.sealed


def test_verify_with_matching_lock(work):
    data = GATES.encode()
    write_lock(data, "gates.toml", "x.lock")
    status = verify_seal(sha256_bytes(data), "x.lock")
    assert status.sealed and status.sealed_at.endswith("Z")


def test_verify_missing_lock_is_refused(work):
    with pytest.raises(Refusal, match="no lock file"):
        verify_seal("abc", "x.lock")


def test_verify_changed_gates_is_refused_even_when_unsealed_is_set(work):
    write_lock(b"original\n", "gates.toml", "x.lock")
    with pytest.raises(Refusal, match="no longer matches its lock"):
        verify_seal(sha256_bytes(b"edited\n"), "x.lock", unsealed=True)


@pytest.mark.parametrize("text", ["not json", "[1, 2]", '{"sha256": 5}', '{"other": 1}'])
def test_damaged_lock_is_refused(work, text):
    (work / "x.lock").write_text(text, encoding="utf-8")
    with pytest.raises(Refusal):
        read_lock("x.lock")


def test_read_lock_of_missing_file_is_none(work):
    assert read_lock("x.lock") is None
