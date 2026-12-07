# UNIVA UHQC Security Test Report

**Test Suite Executed:** `python -m pytest -v` (`23 passed, 0 failed`)

## 1. Adversarial Scenarios Verified in Automated Tests

| Security Control / Attack Vector | Verification Method (`tests/test_uhqc.py`, `tests/test_v5_poa_5m.py`) | Result |
|---|---|---|
| **Standardized PQ Enforcement (No Custom PQ Math)** | Verified NIST FIPS 204 `ML-DSA-65` & FIPS 203 `ML-KEM-768` via `cryptography 49.0.0`; confirmed `custom_crypto_used == False` | **PASSED** |
| **Hybrid Bypass Attack (Valid ECDSA + Forged ML-DSA-65)** | Passed valid `secp256k1` sig paired with tampered `ML-DSA-65` sig to `verify_hybrid()` | **REJECTED (`False`)** |
| **Cross-Domain Signature Replay** | Verified `SIGN` output from `"CONSENSUS_TEST"` against `"OTHER_DOMAIN"` | **REJECTED (`False`)** |
| **Validator Key Spoofing on Registration** | Submitted valid ECDSA/PQ keys under another `validator_id` address | **REJECTED (`ecdsa_pubkey_address_mismatch`)** |
| **Self-Authorization Privilege Escalation** | Called `authorize_validator(..., authorized_by_admin=False)` & proxied `POST /api/v1/uhqc/validators/authorize` without HMAC session | **REJECTED (`403 Forbidden`)** |
| **Non-Leader Block Proposal Attack** | Had an active non-selected validator submit a block proposal for `(height=1, round=0)` | **REJECTED (`unexpected_proposer`)** |
| **Sub-Quorum Premature Finalization (`2/4` votes)** | Attempted `try_finalize` with only 2 of 4 active weight (< 2/3) | **REJECTED (`quorum_not_reached:2/4`)** |
| **Invalid Overdraft Block Proposal (Bee Scout Defense)** | Proposed block spending `999 UNIVA` from a `50 UNIVA` balance | **REJECTED (`proposal_rejected_by_bee_scout`)** |
| **Double-Vote / Equivocation Attack** | Same validator signed `hash_A` then conflicting `hash_B` at `(height=5, round=0)` | **BLOCKED & INSTANTLY SLASHED (`weight=0`, `pheromone=0.0`)** |
| **Idempotent Duplicate Vote Inflation** | Same validator re-submitted exact same `(h, r, hash_A)` vote | **IGNORED (`duplicate_same_vote`, not double-counted)** |
| **Slashed Validator Self-Rejoin Attempt** | Slashed validator submitted signed rejoin proof | **REJECTED (`slashed_validator_cannot_self_rejoin`)** |
| **Early Offline-Jailed Rejoin Bypass** | Jailed validator requested rejoin before `rejoin_cooldown_sec` elapsed | **REJECTED (`rejoin_cooldown_active`)** |
| **P2P / Protocol Replay Attack** | Re-submitted identical signed `UHQC_HEARTBEAT` message with same `(chain_id, sender, nonce)` | **REJECTED (`replay_detected`)** |
| **Finality Fork Reversion Attempt** | Attempted `Blockchain.replace_chain()` with competing fork altering `finalized_height=1` | **REJECTED (`False`)** |
| **HTTP Security Headers & Admin Guard** | Checked CSP, `X-Content-Type-Options: nosniff`, `Referrer-Policy` + proxied admin `403` + HMAC session `200` | **PASSED** |

## 2. Critical Real Bug Discovered & Fixed During Security Testing
- During execution of `test_uhqc_api_and_svg_endpoints` with a real HMAC `X-Univa-Session` token, `core/network.py:_sign_master_session()` raised `NameError: name 'hmac' is not defined` because `import hmac` had been omitted in `core/network.py`. Adding `import hmac` resolved both Master Auth and UHQC Admin HMAC verification.
