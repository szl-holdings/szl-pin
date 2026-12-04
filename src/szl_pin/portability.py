# SPDX-License-Identifier: Apache-2.0
# © 2026 SZL Holdings · Stephen P. Lutar · ORCID 0009-0001-0110-4173
"""Portability chain over recorded estate-pin reports (FA4/TK lane).

Doctrine (inherits the pin kernel's honesty box):
- FAIL-CLOSED. Every structural doubt is a typed ChainError with a stable
  code, or an honest INVALID kernel report; nothing is waived.
- PARITY IS COMPUTED, NEVER ASSERTED. A record carries no report parameter:
  the recorded report is produced by RUNNING pin_estate itself, and every
  verification re-runs the kernel and compares canonical bytes. Any report
  the kernel honestly emits — including INVALID pins (duplicate repository
  names, malformed heads, mismatched estate hashes) and the honest empty
  census (MEASURED with pinned_repos 0) — is valid recorded evidence;
  reproducing the same report is a parity PASS. Statuses are never coerced.
  No manufactured green.
- PROBE-FREE VERIFICATION. verify_receipts re-renders the chain and re-runs
  the kernel in-package. No network, no clock, no environment probes gate
  the verdict. The chain is sealed with an honest UNSIGNED_HONEST signature:
  this module never signs anything, and signature material other than
  UNSIGNED_HONEST fails closed.
- ALL-CRYPTO-FREE BY CONSTRUCTION. The pin kernel has no optional-crypto
  path: every hash is plain SHA-256 and the chain never signs. There is no
  HAS_CRYPTO branch here because the kernel offers nothing to skip.
- RUN-RELATIVE PATHS. Artifact paths are run-relative POSIX paths. Windows
  backslashes are normalized to "/", drive prefixes and absolute paths are
  refused, traversal components are refused. No Windows path ever enters
  canonical bytes.
- HONESTY BOUNDARY (inherited from the kernel): a parity-PASS receipt is
  NOT proof that the pinned heads describe a real estate census, and NO
  receipt authorizes trust, admission, or promotion. A pin is a snapshot
  of supplied facts, not proof of census completeness or health.
  production_admission stays NOT_EVALUATED by construction, and Λ
  (governance trust) stays Conjecture 1 — untouched by this module and by
  the kernel it replays.
- wall_ms timings are REPORTED, never gating.
"""

from __future__ import annotations

import hashlib
import json
import os
import time

from .pin import pin_diff, pin_estate

__all__ = [
    "CHAIN_KIND",
    "ChainError",
    "GENESIS",
    "LABELS_HONESTY",
    "LAMBDA_STATUS",
    "PRODUCTION_ADMISSION",
    "UNSIGNED_HONEST",
    "build_chain",
    "build_synth_rundir",
    "canonical_json",
    "make_record",
    "normalize_relpath",
    "probe_engines",
    "probe_machine",
    "record_id",
    "replay_record",
    "strict_load",
    "synth_fixture_set",
    "verify_receipts",
]

CHAIN_KIND = "szl-pin/portability-chain/v1"
GENESIS = "0" * 64
UNSIGNED_HONEST = "UNSIGNED_HONEST"
PRODUCTION_ADMISSION = "NOT_EVALUATED"
LAMBDA_STATUS = "Conjecture 1 (open) — untouched by these pins"

SYNTH_SPEC_FLAGS = (
    "clean_pin",
    "invalid_head",
    "duplicate_repo",
    "empty_census",
    "multi_run",
)

LABELS_HONESTY = {
    "labels": {
        "recorded_report": "kernel-computed by pin_estate, embedded verbatim, never a parameter",
        "parity": "recomputed by re-running the kernel on every verify",
        "inputs": "sha256 over strict canonical record bytes, keyed by run-relative POSIX path",
        "self_hash": "sha256 over canonical chain bytes with self_hash blanked",
        "signature": "UNSIGNED_HONEST: this module never signs; anything else fails closed",
        "wall_ms": "reported, never gating",
        "production_admission": "NOT_EVALUATED; no receipt authorizes trust, admission, or promotion",
        "lambda_status": "Conjecture 1 (open) — untouched; no pin proves or upgrades Λ",
    }
}


class ChainError(Exception):
    """Fail-closed structural error with a stable code."""


def _sha256_hex(data) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(obj) -> str:
    """Canonical text: sorted keys, compact separators, finite numbers only."""
    try:
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except ValueError as exc:
        raise ChainError("NONFINITE_REFUSED") from exc
    except TypeError as exc:
        raise ChainError("CANON_TYPE_REFUSED") from exc


def _strict_canon(obj) -> bytes:
    """Canonical bytes, refusing NaN/Infinity and non-JSON values."""
    return canonical_json(obj).encode("utf-8")


def _bad_constant(name):
    raise ChainError("STRICT_LOAD_NONFINITE")


def strict_load(text):
    """JSON load refusing duplicate keys, NaN and Infinity. Fail-closed."""

    def _no_dupes(pairs):
        seen = set()
        for key, _ in pairs:
            if key in seen:
                raise ChainError("STRICT_LOAD_DUPLICATE_KEY")
            seen.add(key)
        return dict(pairs)

    if not isinstance(text, str):
        raise ChainError("STRICT_LOAD_MALFORMED")
    try:
        return json.loads(text, object_pairs_hook=_no_dupes, parse_constant=_bad_constant)
    except ChainError:
        raise
    except Exception as exc:
        raise ChainError("STRICT_LOAD_MALFORMED") from exc


def normalize_relpath(path) -> str:
    """Run-relative POSIX path; backslashes normalized, drives refused."""
    if not isinstance(path, str) or not path:
        raise ChainError("RELPATH_MALFORMED")
    if ":" in path:
        raise ChainError("RELPATH_DRIVE_PREFIX_REFUSED")
    if path.startswith("/") or path.startswith("\\"):
        raise ChainError("RELPATH_ABSOLUTE_REFUSED")
    norm = path.replace("\\", "/")
    if norm.startswith("/"):
        raise ChainError("RELPATH_ABSOLUTE_REFUSED")
    parts = norm.split("/")
    if ".." in parts:
        raise ChainError("RELPATH_TRAVERSAL_REFUSED")
    if any(part == "" for part in parts):
        raise ChainError("RELPATH_MALFORMED")
    return norm


def _validate_pairs(value, where):
    """Structural pair check. Semantic faults stay kernel-computed INVALID."""
    if value is None:
        return None
    if not isinstance(value, (list, tuple)):
        raise ChainError(where + ":PAIRS_MALFORMED")
    checked = []
    for index, item in enumerate(value):
        if (
            not isinstance(item, (list, tuple))
            or isinstance(item, (str, bytes))
            or len(item) != 2
        ):
            raise ChainError(where + ":PAIRS_ENTRY_MALFORMED:%d" % index)
        checked.append([item[0], item[1]])
    return checked


def _validate_record_shape(record, where):
    if not isinstance(record, dict):
        raise ChainError(where + ":RECORD_MALFORMED")
    for field in ("relpath", "pairs", "captured_by", "note", "recorded_report"):
        if field not in record:
            raise ChainError(where + ":RECORD_MISSING_FIELD:" + field)
    normalize_relpath(record["relpath"])
    _validate_pairs(record["pairs"], where)
    if not isinstance(record["captured_by"], str):
        raise ChainError(where + ":RECORD_CAPTURED_BY_MALFORMED")
    if not isinstance(record["note"], str):
        raise ChainError(where + ":RECORD_NOTE_MALFORMED")
    if not isinstance(record["recorded_report"], dict):
        raise ChainError(where + ":RECORD_REPORT_MALFORMED")


def make_record(relpath, pairs, captured_by="operator", note=""):
    """Build a record by RUNNING the kernel. No report parameter."""
    rel = normalize_relpath(relpath)
    checked = _validate_pairs(pairs, "RECORD")
    if not isinstance(captured_by, str):
        raise ChainError("RECORD_CAPTURED_BY_MALFORMED")
    if not isinstance(note, str):
        raise ChainError("RECORD_NOTE_MALFORMED")
    report = pin_estate(checked, captured_by=captured_by, note=note)
    return {
        "relpath": rel,
        "pairs": checked,
        "captured_by": captured_by,
        "note": note,
        "recorded_report": report,
    }


def record_id(record) -> str:
    """Deterministic record identity: sha256 over strict canonical bytes."""
    _validate_record_shape(record, "RECORD")
    return _sha256_hex(_strict_canon(record))


def replay_record(record):
    """Re-run the kernel in-package and COMPUTE parity. Never trusted."""
    _validate_record_shape(record, "REPLAY")
    replayed = pin_estate(
        record["pairs"], captured_by=record["captured_by"], note=record["note"]
    )
    parity = canonical_json(replayed) == canonical_json(record["recorded_report"])
    return {"relpath": record["relpath"], "parity": bool(parity), "replayed_report": replayed}


def _validate_spec(spec, where):
    if not isinstance(spec, dict):
        raise ChainError(where + ":SPEC_MALFORMED")
    for flag in SYNTH_SPEC_FLAGS:
        if flag not in spec:
            raise ChainError(where + ":SPEC_MISSING_FLAG:" + flag)
        if not isinstance(spec[flag], bool):
            raise ChainError(where + ":SPEC_FLAG_NOT_BOOL:" + flag)
    for key in spec:
        if key not in SYNTH_SPEC_FLAGS:
            raise ChainError(where + ":SPEC_UNKNOWN_FLAG:" + key)


def build_chain(records, spec, prev=GENESIS):
    """Seal records into an honest unsigned chain."""
    _validate_spec(spec, "BUILD")
    if not isinstance(records, (list, tuple)) or len(records) == 0:
        raise ChainError("BUILD:NO_RECORDS")
    if not isinstance(prev, str) or len(prev) != 64:
        raise ChainError("BUILD:PREV_MALFORMED")
    seen = set()
    inputs = {}
    checked = []
    for record in records:
        _validate_record_shape(record, "BUILD")
        rel = record["relpath"]
        if rel in seen:
            raise ChainError("BUILD:DUPLICATE_RELPATH:" + rel)
        seen.add(rel)
        checked.append(record)
        inputs[rel] = _sha256_hex(_strict_canon(record))
    chain = {
        "kind": CHAIN_KIND,
        "spec": spec,
        "inputs": inputs,
        "records": checked,
        "prev": prev,
        "signature": UNSIGNED_HONEST,
        "production_admission": PRODUCTION_ADMISSION,
        "lambda_status": LAMBDA_STATUS,
        "labels": LABELS_HONESTY["labels"],
        "self_hash": "",
    }
    chain["self_hash"] = _sha256_hex(_strict_canon(chain))
    return chain


def _hash_is_hex64(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def verify_receipts(chain):
    """Fail-closed, probe-free verification: re-render bundle, re-run kernel."""
    t0 = time.monotonic()
    fail_reasons = []

    def verdict(decision):
        return {
            "decision": decision,
            "fail_reasons": fail_reasons,
            "n_audited": n_audited,
            "parity_pass": parity_pass,
            "wall_ms": reported_ms,
            "production_admission": PRODUCTION_ADMISSION,
            "lambda_status": LAMBDA_STATUS,
        }

    n_audited = 0
    parity_pass = 0
    reported_ms = None

    if not isinstance(chain, dict):
        raise ChainError("VERIFY:CHAIN_MALFORMED")
    if chain.get("kind") != CHAIN_KIND:
        raise ChainError("VERIFY:KIND_MISMATCH")
    if chain.get("signature") != UNSIGNED_HONEST:
        fail_reasons.append("SIGNATURE_NOT_UNSIGNED_HONEST")

    spec = chain.get("spec")
    inputs = chain.get("inputs")
    records = chain.get("records")
    prev = chain.get("prev")
    self_hash = chain.get("self_hash")

    spec_ok = True
    try:
        _validate_spec(spec, "VERIFY")
    except ChainError as exc:
        spec_ok = False
        fail_reasons.append(str(exc))
    if not _hash_is_hex64(prev or ""):
        fail_reasons.append("PREV_MALFORMED")
    if not _hash_is_hex64(self_hash or ""):
        fail_reasons.append("SELF_HASH_MALFORMED")

    recomputed = dict(chain) if isinstance(chain, dict) else {}
    if recomputed:
        recomputed["self_hash"] = ""
        try:
            expect = _sha256_hex(_strict_canon(recomputed))
        except ChainError as exc:
            expect = None
            fail_reasons.append("CHAIN_NONFINITE:" + str(exc))
        if expect is not None and self_hash != expect:
            fail_reasons.append("SELF_HASH_MISMATCH")

    if not isinstance(inputs, dict):
        fail_reasons.append("INPUTS_MALFORMED")
    if not isinstance(records, list) or not records:
        fail_reasons.append("RECORDS_MALFORMED")
        records = []

    seen = set()
    for index, record in enumerate(records):
        where = "VERIFY:RECORD[%d]" % index
        try:
            _validate_record_shape(record, where)
        except ChainError as exc:
            fail_reasons.append(str(exc))
            continue
        rel = record["relpath"]
        if rel in seen:
            fail_reasons.append(where + ":DUPLICATE_RELPATH")
            continue
        seen.add(rel)
        n_audited += 1
        try:
            rendered = _sha256_hex(_strict_canon(record))
        except ChainError as exc:
            fail_reasons.append(where + ":NONFINITE:" + str(exc))
            continue
        if not isinstance(inputs, dict) or inputs.get(rel) != rendered:
            fail_reasons.append(where + ":INPUT_HASH_MISMATCH")
            continue
        try:
            outcome = replay_record(record)
        except ChainError as exc:
            fail_reasons.append(where + ":REPLAY:" + str(exc))
            continue
        if outcome["parity"]:
            parity_pass += 1
        else:
            fail_reasons.append(where + ":PARITY_FAIL")

    if spec_ok and isinstance(inputs, dict) and seen:
        for rel in inputs:
            if rel not in seen:
                fail_reasons.append("VERIFY:INPUT_ORPHAN:" + str(rel))

    reported_ms = round((time.monotonic() - t0) * 1000.0, 3)
    decision = "VERIFIED" if not fail_reasons else "REJECTED"
    return verdict(decision)


def _demo_pairs():
    """A clean three-repo census, the kernel's own documented shape."""
    return [
        ["szl-crosscheck", "a" * 40],
        ["szl-eclipse", "b" * 40],
        ["szl-ci-witness", "c" * 40],
    ]


def synth_fixture_set(spec):
    """Deterministic fixtures chosen by bool flags.

    Every fixture is replayable with zero environment dependence: the kernel
    is pure and offline. Honest INVALID reports (malformed head, case-folded
    duplicate repository names) are valid recorded evidence — reproducing
    them is a parity PASS, never a manufactured green. The empty census is
    an honest MEASURED zero, not a fabricated success.
    """
    _validate_spec(spec, "SYNTH")
    fixtures = []
    if spec["clean_pin"]:
        fixtures.append(("clean", _demo_pairs(), "operator", ""))
    if spec["invalid_head"]:
        fixtures.append(
            ("badhead", [["szl-eclipse", "not-a-sha"]], "operator", "")
        )
    if spec["duplicate_repo"]:
        fixtures.append(
            ("duprepo", [["Repo", "a" * 40], ["repo", "b" * 40]], "operator", "")
        )
    if spec["empty_census"]:
        fixtures.append(("empty", [], "operator", "no repos supplied"))
    if spec["multi_run"]:
        fixtures.append(("clean-run2", _demo_pairs(), "operator", "second capture"))
    if not fixtures:
        raise ChainError("SYNTH:NO_FIXTURES_SELECTED")
    return fixtures


def build_synth_rundir(root, spec):
    """Render fixture files under root/runs/<name>/ and return records.

    Returns (records, relpaths). Pair censuses are written as strict
    canonical JSON; relpaths are run-relative POSIX paths and the records
    embed the same inputs they render, so replay never depends on the
    filesystem.
    """
    fixtures = synth_fixture_set(spec)
    if not isinstance(root, str) or not root:
        raise ChainError("SYNTH:ROOT_MALFORMED")
    records = []
    relpaths = []
    for name, pairs, captured_by, note in fixtures:
        rel_pairs = "runs/%s/pairs.json" % name
        path_pairs = os.path.join(root, rel_pairs.replace("/", os.sep))
        os.makedirs(os.path.dirname(path_pairs), exist_ok=True)
        with open(path_pairs, "wb") as handle:
            handle.write(_strict_canon(pairs))
        relpaths.append(rel_pairs)
        records.append(
            make_record(
                "runs/%s/report.json" % name,
                pairs,
                captured_by=captured_by,
                note=note,
            )
        )
    return records, relpaths


def probe_engines():
    """MEASURE the kernel's own deterministic controls c1-c10.

    Probes are measurements, not assertions of quality: each control
    reports ok honestly. Every probe is crypto-free (SHA-256 only), so the
    set replays identically in every environment.
    """
    probes = []

    def measure(pid, fn):
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001 - probe must never crash the bundle
            ok, detail = False, "EXC:" + type(exc).__name__
        probes.append({"probe": pid, "ok": bool(ok), "detail": str(detail)})

    def _c1():
        obj = {"b": 1, "a": 2}
        one = canonical_json(obj)
        two = canonical_json(obj)
        return one == two and isinstance(one, str), "canon_determinism"

    def _c2():
        return canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}', "canon_sorted_compact"

    def _c3():
        return (
            _sha256_hex(b"abc")
            == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            "sha256_hex_mirror",
        )

    def _c4():
        pin = pin_estate(_demo_pairs())
        expected = _sha256_hex(
            json.dumps({"entries": pin["entries"]}, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
        return pin["estate_hash"] == expected, "estate_hash_chain_idiom"

    def _c5():
        pin = pin_estate(_demo_pairs())
        return (
            pin["state"] == "MEASURED"
            and pin["pinned_repos"] == 3
            and _hash_is_hex64(pin["estate_hash"]),
            "clean_pin_measured",
        )

    def _c6():
        report = pin_estate([["szl-eclipse", "not-a-sha"]])
        return report["state"] == "INVALID", "invalid_head:" + report["state"]

    def _c7():
        report = pin_estate([["Repo", "a" * 40], ["repo", "b" * 40]])
        return report["state"] == "INVALID", "duplicate_casefold:" + report["state"]

    def _c8():
        one = pin_estate(_demo_pairs())
        two = pin_estate(
            [["szl-crosscheck", "a" * 40], ["szl-eclipse", "9" * 40], ["szl-ci-witness", "c" * 40], ["szl-vertical-forge", "d" * 40]]
        )
        drift = pin_diff(one, two)
        return (
            drift["state"] == "MEASURED"
            and drift["moved"] == ["szl-eclipse"]
            and drift["added"] == ["szl-vertical-forge"]
            and drift["removed"] == []
            and drift["same"] is False,
            "pin_diff_names_drift",
        )

    def _c9():
        pin = pin_estate([])
        return (
            pin["state"] == "MEASURED" and pin["pinned_repos"] == 0,
            "empty_census_measured_zero",
        )

    def _c10():
        import szl_pin

        registry = list(getattr(szl_pin, "__all__", []))
        return (
            registry == ["pin_diff", "pin_estate"]
            and callable(szl_pin.pin_diff)
            and callable(szl_pin.pin_estate),
            "kernel_surface:%d" % len(registry),
        )

    measure("c1_canon_determinism", _c1)
    measure("c2_canon_sorted_compact", _c2)
    measure("c3_sha256_hex_mirror", _c3)
    measure("c4_estate_hash_chain_idiom", _c4)
    measure("c5_clean_pin_measured", _c5)
    measure("c6_invalid_head_invalid", _c6)
    measure("c7_duplicate_repo_casefold_invalid", _c7)
    measure("c8_pin_diff_names_drift", _c8)
    measure("c9_empty_census_measured_zero", _c9)
    measure("c10_kernel_surface_complete", _c10)

    return {
        "probes": probes,
        "n_total": len(probes),
        "n_ok": sum(1 for p in probes if p["ok"]),
        "all_ok": all(p["ok"] for p in probes),
    }


def probe_machine():
    """Machine facts, number-or-UNAVAILABLE. Reported, never gating."""
    cpu = os.cpu_count()
    if isinstance(cpu, int) and cpu > 0:
        cpu_report = cpu
    else:
        cpu_report = "UNAVAILABLE"
    ram_report = "UNAVAILABLE"  # no stdlib RAM probe; honest unavailable
    return {"cpu": cpu_report, "ram": ram_report}
