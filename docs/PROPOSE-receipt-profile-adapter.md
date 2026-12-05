# PROPOSE: szl-governed-receipt-profile/v1 adapter design

- **Status:** PROPOSE-ONLY design document. No runtime code, schema, or verifier changes in this PR. Stays OPEN for owner adjudication.
- **Profile:** szl-governed-receipt-profile/v1, hosted at governed-receipt-spec docs/szl-receipt-v1-profile.md (PR #66, squash tip 126a16e370447cd43828c424cfc51f011f4f38a0).
- **Design provenance:** OUROBOROS lane-C Kimi advisory nonces DPASSC1-DESIGN-7a4e19 (unified design), DPASSC2R-RECONCILE-4d9f2a (reconciliation ruling: profile over format), DPASSC3-ADAPTERS-8c21e7 (this adapter design). Receipts in SZLHOLDINGS/wave-logs mesh/2026-12-04/ouroboros/lane-c-*/.
- **No deployment witness:** nothing here claims this adapter is deployed, signed, trusted, or executed. Qualification, when it exists, is replay of the complete pinned fixture matrix per profile section 10.

## Adapter scope

Propose-only adapter pinning verifier artifacts and interpreting receipts/*.json alignment pins with signature=null as UNSIGNED_HONEST.

## Non-goals

- No conversion of null signatures into authenticated or signature-verified receipts (5).
- No deployment witness, hardware attestation, or trust upgrade for alignment pins (0,5).
- No floating verifier dependency, browser-path qualification, or partial fixture acceptance (2,10).
- No SHA3 inference from digest length or silent migration of existing pins (4).

## Design (proposed)

- Define pin_manifest shape {profile,verifier_revision,schema_revision,fixture_revision,artifacts:[{path,sha256}],key_mode}.
- Define resolve_pin(manifest), verify_artifact_bytes(path,expected_sha256), and qualify(fixtures,pin) as proposed adapter operations (10,11).
- Recompute every artifact SHA-256 from resolved bytes; a manifest string alone is never evidence of artifact integrity (9.2).
- Interpret signature=null as UNSIGNED_HONEST with signature outcome SKIP; permit integrity-only qualification only when no signature is required (5).
- Pin in-toto-attestation 0.9.3 and cryptography 50.0.1 alongside verifier source and schema revisions; qualification uses the offline verifier only (1,2).
- Bind alignment pins to source_tip, revision, observed_at, valid_until, and recomputed artifact_sha256 when freshness is claimed (9.2).
- Classify pin file observations as MEASURED, external source claims as REPORTED, and caller alignment assertions as CALLER_DECLARED (9.1).
- Unknown schema labels, missing pinned artifacts, hash mismatches, and incomplete executed_checks fail closed; stale freshness never yields FRESH (9.2,10,12).
- Store qualification output with all revisions, key mode, executed checks, and fixture results; reject partial subsets (10).

## Test plan (proposed conformance vectors)

- Verify every pinned artifact by recomputed SHA-256 and test missing, altered, and wrong-path artifacts as failures (9.2,10).
- Assert signature=null remains UNSIGNED_HONEST and SKIP, never signature-verified or authenticated (5).
- Test mixed signed and unsigned fixtures with exact PASS, FAIL, and SKIP expectations under pinned dependencies (2,5,12).
- Test stale valid_until, source_tip mismatch, and artifact hash mismatch produce STALE or UNAVAILABLE, never FRESH (9.2).
- Test unknown schema labels, duplicate keys, malformed chains, non-finite floats, and filtered subsets across the full matrix (3,9.4,12).
- Test qualification records lacking any required revision, key mode, or executed check are rejected (10).

## Migration note

Existing receipts/*.json remain valid unsigned honest pins; new manifests and freshness labels are additive and never rehash or upgrade legacy signatures (4,5,9).

## Cross-repo note

All five designs are PROPOSE-ONLY under section 11: owner adjudication is required, no runtime changes or deployment witnesses are claimed, and qualification uses only the complete pinned offline fixture replay (10).
