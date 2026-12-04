# SPDX-License-Identifier: Apache-2.0
# © 2026 SZL Holdings · Stephen P. Lutar · ORCID 0009-0001-0110-4173
"""Adversarial test suite for the szl-pin portability chain (FA4/TK lane).

Every vector is deterministic and offline. The suite asserts:
- records embed kernel-computed pin reports (never a report parameter)
- parity is recomputed on every replay; honest INVALID reports (malformed
  heads, duplicate repository names) and the honest empty census are valid
  evidence, never coerced
- the chain is fail-closed: tamper, forge, orphan, or go nonfinite and it
  rejects
- probes measure the kernel's own controls honestly
- no receipt authorizes trust: production_admission stays NOT_EVALUATED and
  Λ stays Conjecture 1 — untouched

The pin kernel is all-crypto-free by construction (SHA-256 only, no
signing), so unlike the szl-invariants chain there is no optional-crypto
branch to guard: the suite runs identically in every environment.
"""

import copy
import json
import os

import pytest

from szl_pin import pin_diff, pin_estate
from szl_pin import portability as sp

SPEC_ALL = {
    "clean_pin": True,
    "invalid_head": True,
    "duplicate_repo": True,
    "empty_census": True,
    "multi_run": True,
}

SPEC_MIN = {
    "clean_pin": True,
    "invalid_head": False,
    "duplicate_repo": False,
    "empty_census": False,
    "multi_run": False,
}


def _demo_pairs():
    return [
        ["szl-crosscheck", "a" * 40],
        ["szl-eclipse", "b" * 40],
        ["szl-ci-witness", "c" * 40],
    ]


def _clean_record(relpath="runs/clean/report.json"):
    return sp.make_record(relpath, _demo_pairs())


def _chain_with_clean_record():
    record = _clean_record()
    chain = sp.build_chain([record], SPEC_MIN)
    return chain, record


# --- strict_load -----------------------------------------------------------


def test_strict_load_accepts_plain_object():
    obj = sp.strict_load('{"a": 1, "b": [true, null, "x"]}')
    assert obj == {"a": 1, "b": [True, None, "x"]}


def test_strict_load_refuses_duplicate_keys():
    with pytest.raises(sp.ChainError) as caught:
        sp.strict_load('{"a": 1, "a": 2}')
    assert "STRICT_LOAD_DUPLICATE_KEY" in str(caught.value)


def test_strict_load_refuses_nan():
    with pytest.raises(sp.ChainError) as caught:
        sp.strict_load('{"a": NaN}')
    assert "STRICT_LOAD_NONFINITE" in str(caught.value)


def test_strict_load_refuses_infinity():
    with pytest.raises(sp.ChainError) as caught:
        sp.strict_load('{"a": Infinity}')
    assert "STRICT_LOAD_NONFINITE" in str(caught.value)


def test_strict_load_refuses_neg_infinity():
    with pytest.raises(sp.ChainError) as caught:
        sp.strict_load('{"a": -Infinity}')
    assert "STRICT_LOAD_NONFINITE" in str(caught.value)


def test_strict_load_refuses_malformed_text():
    with pytest.raises(sp.ChainError) as caught:
        sp.strict_load('{"a": 1,,}')
    assert "STRICT_LOAD_MALFORMED" in str(caught.value)


def test_strict_load_refuses_non_string():
    with pytest.raises(sp.ChainError) as caught:
        sp.strict_load({"a": 1})
    assert "STRICT_LOAD_MALFORMED" in str(caught.value)


# --- normalize_relpath ------------------------------------------------------


def test_normalize_backslash_to_posix():
    assert sp.normalize_relpath("runs\\clean\\report.json") == "runs/clean/report.json"


def test_normalize_refuses_drive_prefix():
    with pytest.raises(sp.ChainError) as caught:
        sp.normalize_relpath("C:/runs/report.json")
    assert "RELPATH_DRIVE_PREFIX_REFUSED" in str(caught.value)


def test_normalize_refuses_absolute():
    with pytest.raises(sp.ChainError) as caught:
        sp.normalize_relpath("/runs/report.json")
    assert "RELPATH_ABSOLUTE_REFUSED" in str(caught.value)
    with pytest.raises(sp.ChainError):
        sp.normalize_relpath("\\runs\\report.json")


def test_normalize_refuses_traversal():
    with pytest.raises(sp.ChainError) as caught:
        sp.normalize_relpath("runs/../report.json")
    assert "RELPATH_TRAVERSAL_REFUSED" in str(caught.value)


def test_normalize_refuses_empty_and_non_string():
    with pytest.raises(sp.ChainError):
        sp.normalize_relpath("")
    with pytest.raises(sp.ChainError):
        sp.normalize_relpath(None)


def test_normalize_refuses_empty_component():
    with pytest.raises(sp.ChainError) as caught:
        sp.normalize_relpath("runs//report.json")
    assert "RELPATH_MALFORMED" in str(caught.value)


# --- make_record -----------------------------------------------------------


def test_make_record_runs_kernel_and_embeds_report():
    record = _clean_record()
    report = record["recorded_report"]
    assert record["relpath"] == "runs/clean/report.json"
    assert report["state"] == "MEASURED"
    assert report["schema"] == "szl.estate-pin/v1"
    assert report["pinned_repos"] == 3
    assert sp._hash_is_hex64(report["estate_hash"])
    assert report["captured_by"] == "operator"
    assert report["note"] == ""


def test_make_record_invalid_head_is_valid_evidence():
    record = sp.make_record("runs/badhead/report.json", [["szl-eclipse", "not-a-sha"]])
    report = record["recorded_report"]
    assert report["state"] == "INVALID"  # honest INVALID, never coerced
    assert "head must be a 40-char hex SHA" in report["detail"]
    assert sp.replay_record(record)["parity"] is True  # reproducing it passes


def test_make_record_duplicate_repo_is_valid_evidence():
    record = sp.make_record("runs/duprepo/report.json", [["Repo", "a" * 40], ["repo", "b" * 40]])
    report = record["recorded_report"]
    assert report["state"] == "INVALID"
    assert "duplicate repository name" in report["detail"]


def test_make_record_empty_census_is_measured_zero():
    record = sp.make_record("runs/empty/report.json", [], note="no repos supplied")
    report = record["recorded_report"]
    assert report["state"] == "MEASURED"
    assert report["pinned_repos"] == 0
    assert sp.replay_record(record)["parity"] is True  # honest zero, parity PASS


def test_make_record_refuses_non_list_pairs():
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/report.json", "not-a-list")
    assert "PAIRS_MALFORMED" in str(caught.value)


def test_make_record_refuses_non_sequence_entry():
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/report.json", [["ok", "a" * 40], 42])
    assert "PAIRS_ENTRY_MALFORMED" in str(caught.value)


def test_make_record_refuses_wrong_arity_entry():
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/report.json", [["repo", "a" * 40, "extra"]])
    assert "PAIRS_ENTRY_MALFORMED" in str(caught.value)


def test_make_record_refuses_non_string_captured_by():
    with pytest.raises(sp.ChainError) as caught:
        sp.make_record("runs/x/report.json", _demo_pairs(), captured_by=7)
    assert "RECORD_CAPTURED_BY_MALFORMED" in str(caught.value)


def test_make_record_normalizes_relpath():
    record = sp.make_record("runs\\clean\\report.json", _demo_pairs())
    assert record["relpath"] == "runs/clean/report.json"


def test_make_record_deterministic():
    one = _clean_record()
    two = _clean_record()
    assert sp.canonical_json(one) == sp.canonical_json(two)


def test_make_record_report_matches_direct_kernel_call():
    record = _clean_record()
    direct = pin_estate(_demo_pairs(), captured_by="operator", note="")
    assert record["recorded_report"] == direct


# --- replay / record_id ----------------------------------------------------


def test_replay_parity_pass_on_honest_record():
    assert sp.replay_record(_clean_record())["parity"] is True


def test_replay_parity_fail_on_tampered_report():
    record = _clean_record()
    record["recorded_report"]["pinned_repos"] = 99
    assert sp.replay_record(record)["parity"] is False


def test_replay_parity_fail_on_tampered_pairs():
    record = _clean_record()
    record["pairs"][0][1] = "f" * 40
    assert sp.replay_record(record)["parity"] is False


def test_replay_parity_fail_on_tampered_note():
    record = _clean_record()
    record["note"] = "rewritten-after-recording"
    assert sp.replay_record(record)["parity"] is False


def test_replay_rejects_missing_fields():
    record = _clean_record()
    del record["recorded_report"]
    with pytest.raises(sp.ChainError) as caught:
        sp.replay_record(record)
    assert "RECORD_MISSING_FIELD" in str(caught.value)


def test_record_id_changes_on_tamper():
    record = _clean_record()
    before = sp.record_id(record)
    record["pairs"][0][1] = "e" * 40
    assert sp.record_id(record) != before


# --- build_chain -----------------------------------------------------------


def test_build_chain_basic_fields():
    chain, _ = _chain_with_clean_record()
    assert chain["kind"] == sp.CHAIN_KIND
    assert chain["spec"] == SPEC_MIN
    assert chain["prev"] == sp.GENESIS
    assert chain["signature"] == sp.UNSIGNED_HONEST
    assert chain["production_admission"] == "NOT_EVALUATED"
    assert chain["lambda_status"] == sp.LAMBDA_STATUS
    assert chain["labels"] == sp.LABELS_HONESTY["labels"]
    assert len(chain["records"]) == 1


def test_build_chain_inputs_are_record_hashes():
    chain, record = _chain_with_clean_record()
    assert chain["inputs"]["runs/clean/report.json"] == sp.record_id(record)


def test_build_chain_refuses_empty_records():
    with pytest.raises(sp.ChainError) as caught:
        sp.build_chain([], SPEC_MIN)
    assert "BUILD:NO_RECORDS" in str(caught.value)


def test_build_chain_refuses_non_bool_spec():
    spec = dict(SPEC_MIN)
    spec["clean_pin"] = 1
    with pytest.raises(sp.ChainError) as caught:
        sp.build_chain([_clean_record()], spec)
    assert "SPEC_FLAG_NOT_BOOL" in str(caught.value)


def test_build_chain_refuses_unknown_spec_flag():
    spec = dict(SPEC_MIN)
    spec["extra_flag"] = True
    with pytest.raises(sp.ChainError) as caught:
        sp.build_chain([_clean_record()], spec)
    assert "SPEC_UNKNOWN_FLAG" in str(caught.value)


def test_build_chain_refuses_missing_spec_flag():
    spec = dict(SPEC_MIN)
    del spec["clean_pin"]
    with pytest.raises(sp.ChainError) as caught:
        sp.build_chain([_clean_record()], spec)
    assert "SPEC_MISSING_FLAG" in str(caught.value)


def test_build_chain_refuses_duplicate_relpath():
    with pytest.raises(sp.ChainError) as caught:
        sp.build_chain([_clean_record(), _clean_record()], SPEC_MIN)
    assert "BUILD:DUPLICATE_RELPATH" in str(caught.value)


def test_build_chain_prev_linking():
    chain1, _ = _chain_with_clean_record()
    record2 = sp.make_record("runs/second/report.json", _demo_pairs(), note="second capture")
    chain2 = sp.build_chain([record2], SPEC_MIN, prev=chain1["self_hash"])
    assert chain2["prev"] == chain1["self_hash"]


def test_build_chain_self_hash_blank_idiom():
    chain, _ = _chain_with_clean_record()
    recomputed = copy.deepcopy(chain)
    recomputed["self_hash"] = ""
    expected = sp._sha256_hex(sp._strict_canon(recomputed))
    assert chain["self_hash"] == expected


def test_build_chain_refuses_nonfinite_record():
    record = _clean_record()
    record["recorded_report"]["smuggled"] = float("nan")
    with pytest.raises(sp.ChainError) as caught:
        sp.build_chain([record], SPEC_MIN)
    assert "NONFINITE_REFUSED" in str(caught.value)


def test_build_chain_seals_invalid_report_as_honest_evidence():
    record = sp.make_record("runs/badhead/report.json", [["szl-eclipse", "not-a-sha"]])
    chain = sp.build_chain([record], SPEC_MIN)
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "VERIFIED"
    assert verdict["parity_pass"] == 1  # honest INVALID pins verify by parity


# --- verify_receipts -------------------------------------------------------


def test_verify_honest_chain_verified():
    chain, _ = _chain_with_clean_record()
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "VERIFIED"
    assert verdict["fail_reasons"] == []
    assert verdict["n_audited"] == 1
    assert verdict["parity_pass"] == 1
    assert verdict["production_admission"] == "NOT_EVALUATED"
    assert verdict["lambda_status"] == sp.LAMBDA_STATUS


def test_verify_tampered_record_rejects():
    chain, _ = _chain_with_clean_record()
    chain["records"][0]["recorded_report"]["pinned_repos"] = 2
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    # tampering a sealed record breaks the input hash before parity is reached
    assert any("INPUT_HASH_MISMATCH" in r for r in verdict["fail_reasons"])
    assert any("SELF_HASH_MISMATCH" in r for r in verdict["fail_reasons"])


def test_verify_parity_fail_with_consistent_hash():
    # parity-fail path: report tampered but the input hash re-rendered to
    # match, so verification reaches the replay and computes parity False
    chain, _ = _chain_with_clean_record()
    record = chain["records"][0]
    record["recorded_report"]["pinned_repos"] = 2
    chain["inputs"][record["relpath"]] = sp.record_id(record)
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("PARITY_FAIL" in r for r in verdict["fail_reasons"])
    assert verdict["parity_pass"] == 0


def test_verify_tampered_inputs_rejects():
    chain, _ = _chain_with_clean_record()
    chain["records"][0]["pairs"][0][1] = "9" * 40
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("INPUT_HASH_MISMATCH" in r for r in verdict["fail_reasons"])


def test_verify_orphan_input_rejects():
    chain, _ = _chain_with_clean_record()
    chain["inputs"]["runs/ghost/report.json"] = "0" * 64
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("INPUT_ORPHAN" in r for r in verdict["fail_reasons"])


def test_verify_missing_record_input_rejects():
    chain, _ = _chain_with_clean_record()
    del chain["inputs"]["runs/clean/report.json"]
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("INPUT_HASH_MISMATCH" in r for r in verdict["fail_reasons"])


def test_verify_wrong_kind_raises():
    chain, _ = _chain_with_clean_record()
    chain["kind"] = "other/v9"
    with pytest.raises(sp.ChainError) as caught:
        sp.verify_receipts(chain)
    assert "KIND_MISMATCH" in str(caught.value)


def test_verify_forged_signature_rejects():
    chain, _ = _chain_with_clean_record()
    chain["signature"] = "MERKLE_SIGNED_BY_SOMEONE"
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("SIGNATURE_NOT_UNSIGNED_HONEST" in r for r in verdict["fail_reasons"])


def test_verify_self_hash_mismatch_rejects():
    chain, _ = _chain_with_clean_record()
    chain["self_hash"] = "f" * 64
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("SELF_HASH_MISMATCH" in r for r in verdict["fail_reasons"])


def test_verify_lambda_status_tamper_rejects():
    chain, _ = _chain_with_clean_record()
    chain["lambda_status"] = "Conjecture 2 (upgraded by this chain)"
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("SELF_HASH_MISMATCH" in r for r in verdict["fail_reasons"])


def test_verify_bad_prev_rejects():
    chain, _ = _chain_with_clean_record()
    chain["prev"] = "xyz"
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("PREV_MALFORMED" in r for r in verdict["fail_reasons"])


def test_verify_non_dict_raises():
    with pytest.raises(sp.ChainError) as caught:
        sp.verify_receipts(["not", "a", "chain"])
    assert "VERIFY:CHAIN_MALFORMED" in str(caught.value)


def test_verify_production_admission_stays_not_evaluated():
    chain, _ = _chain_with_clean_record()
    chain["production_admission"] = "ADMIT"
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    # the honest verdict itself never carries admission
    assert verdict["production_admission"] == "NOT_EVALUATED"


def test_verify_wall_ms_reported_never_gates():
    chain, _ = _chain_with_clean_record()
    verdict = sp.verify_receipts(chain)
    assert verdict["wall_ms"] is None or isinstance(verdict["wall_ms"], (int, float))
    assert verdict["decision"] == "VERIFIED"  # timing never influenced it


def test_verify_rejects_records_without_list():
    chain, _ = _chain_with_clean_record()
    chain["records"] = {"relpath": "runs/clean/report.json"}
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("RECORDS_MALFORMED" in r for r in verdict["fail_reasons"])


def test_verify_shape_error_recorded_and_not_audited():
    # a structurally broken record is recorded as a fail reason and never
    # counted as audited; the input hash is re-rendered to match so the
    # verdict comes from the record-shape refusal itself
    chain, _ = _chain_with_clean_record()
    record = chain["records"][0]
    record["pairs"] = "not-a-list"
    record["recorded_report"] = {"state": "FAKE"}
    chain["inputs"][record["relpath"]] = sp._sha256_hex(sp._strict_canon(record))
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("PAIRS_MALFORMED" in r for r in verdict["fail_reasons"])
    assert verdict["n_audited"] == 0


def test_verify_nonfinite_chain_recorded_not_crashed():
    chain, _ = _chain_with_clean_record()
    chain["records"][0]["recorded_report"]["smuggled"] = float("nan")
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "REJECTED"
    assert any("NONFINITE" in r or "CHAIN_NONFINITE" in r for r in verdict["fail_reasons"])


# --- synth fixtures --------------------------------------------------------


def test_synth_fixture_set_deterministic():
    one = sp.synth_fixture_set(SPEC_ALL)
    two = sp.synth_fixture_set(SPEC_ALL)
    assert sp.canonical_json(one) == sp.canonical_json(two)


def test_synth_all_flags_fixture_names():
    names = [name for name, _, _, _ in sp.synth_fixture_set(SPEC_ALL)]
    assert names == ["clean", "badhead", "duprepo", "empty", "clean-run2"]


def test_synth_no_fixtures_selected_raises():
    spec = {flag: False for flag in sp.SYNTH_SPEC_FLAGS}
    with pytest.raises(sp.ChainError) as caught:
        sp.synth_fixture_set(spec)
    assert "SYNTH:NO_FIXTURES_SELECTED" in str(caught.value)


def test_synth_fixture_statuses_honest():
    for name, pairs, captured_by, note in sp.synth_fixture_set(SPEC_ALL):
        record = sp.make_record(
            "runs/%s/report.json" % name, pairs, captured_by=captured_by, note=note
        )
        report = record["recorded_report"]
        if name == "clean":
            assert report["state"] == "MEASURED"
            assert report["pinned_repos"] == 3
        elif name == "badhead":
            assert report["state"] == "INVALID"
        elif name == "duprepo":
            assert report["state"] == "INVALID"
        elif name == "empty":
            assert report["state"] == "MEASURED"
            assert report["pinned_repos"] == 0
        # every fixture replays to the same honest report
        assert sp.replay_record(record)["parity"] is True


def test_build_synth_rundir_writes_canonical_files(tmp_path):
    records, relpaths = sp.build_synth_rundir(str(tmp_path), SPEC_ALL)
    assert len(records) == 5
    assert "runs/clean/pairs.json" in relpaths
    assert "runs/empty/pairs.json" in relpaths
    pairs_path = os.path.join(str(tmp_path), "runs", "clean", "pairs.json")
    with open(pairs_path, "r", encoding="utf-8") as handle:
        loaded = json.load(handle)
    assert loaded == _demo_pairs()


def test_synth_rundir_records_replay_parity(tmp_path):
    records, _ = sp.build_synth_rundir(str(tmp_path), SPEC_ALL)
    for record in records:
        assert sp.replay_record(record)["parity"] is True


def test_synth_chain_round_trip_verified(tmp_path):
    records, _ = sp.build_synth_rundir(str(tmp_path), SPEC_ALL)
    chain = sp.build_chain(records, SPEC_ALL)
    verdict = sp.verify_receipts(chain)
    assert verdict["decision"] == "VERIFIED"
    assert verdict["n_audited"] == 5
    assert verdict["parity_pass"] == 5


def test_synth_rundir_refuses_bad_root():
    with pytest.raises(sp.ChainError) as caught:
        sp.build_synth_rundir("", SPEC_ALL)
    assert "SYNTH:ROOT_MALFORMED" in str(caught.value)


# --- probes ----------------------------------------------------------------


def test_probe_engines_measures_ten_controls():
    result = sp.probe_engines()
    assert result["n_total"] == 10
    assert [p["probe"] for p in result["probes"]][0] == "c1_canon_determinism"
    assert [p["probe"] for p in result["probes"]][-1] == "c10_kernel_surface_complete"


def test_probe_engines_all_ok():
    result = sp.probe_engines()
    assert result["all_ok"] is True
    assert result["n_ok"] == 10


def test_probe_engines_deterministic():
    one = sp.probe_engines()
    two = sp.probe_engines()
    assert sp.canonical_json(one) == sp.canonical_json(two)


def test_probe_machine_cpu_number_or_unavailable():
    machine = sp.probe_machine()
    assert isinstance(machine["cpu"], int) or machine["cpu"] == "UNAVAILABLE"


def test_probe_machine_ram_number_or_unavailable():
    machine = sp.probe_machine()
    assert isinstance(machine["ram"], int) or machine["ram"] == "UNAVAILABLE"


def test_labels_honesty_map():
    labels = sp.LABELS_HONESTY["labels"]
    for key in (
        "recorded_report",
        "parity",
        "inputs",
        "self_hash",
        "signature",
        "wall_ms",
        "production_admission",
        "lambda_status",
    ):
        assert key in labels
    assert "NOT_EVALUATED" in labels["production_admission"]
    assert "Conjecture 1" in labels["lambda_status"]


def test_kernel_doctrine_untouched_by_port():
    # the port must not have changed the kernel it replays
    assert pin_estate(_demo_pairs())["state"] == "MEASURED"
    drift = pin_diff(
        pin_estate(_demo_pairs()),
        pin_estate([["szl-crosscheck", "a" * 40], ["szl-eclipse", "9" * 40], ["szl-ci-witness", "c" * 40]]),
    )
    assert drift["moved"] == ["szl-eclipse"]
    assert drift["same"] is False
