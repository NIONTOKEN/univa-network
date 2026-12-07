# UNIVA UHQC Mainnet Migration Proposal

**Core Guarantee:** Genesis #0 (`5,000,000 UNIVA`, 9 allocations, vesting schedule, and chain history) is **never silently modified**. Existing v5.0 PoA blocks remain permanently valid.

## Phase 1 — Shadow Hybrid Observation (Current Safe Default)
- **State Today:** `uhqc_engine` runs attached to `core/network.py` and `core/blockchain.py` in non-disruptive compatibility mode.
- Historical PoA blocks (`authority_pubkey` signed) remain valid (`uhqc_qc=None`).
- New validators can register (`ECDSA + ML-DSA-65 + ML-KEM-768`), undergo governance authorization, submit heartbeats, and display live telemetry on the PWA dashboard without breaking single-authority block production.

## Phase 2 — Testnet (`UNIVA_NETWORK=testnet`, Chain ID `210002`) Multi-Node Quorum Trial
1. Bootstrap >= 4 independent validator hosts (e.g., TR, DE, NL, SG) on testnet.
2. Require dual-signed `UHQC_PROPOSAL`, `UHQC_VOTE`, and `>= 2/3` `QuorumCertificate` for every block height above a scheduled testnet activation height `H_test`.
3. Exercise scheduled fault-injection drills (validator disconnect -> `OFFLINE_JAILED` -> cooldown -> signed rejoin, plus equivocation slashing verification).

## Phase 3 — Mainnet Controlled Activation (`H_uhqc_activate`)
1. Publish an on-chain governance manifest announcing activation block height `H_uhqc_activate` (`>= current_height + grace_blocks`) and initial authorized Genesis validator set (`>= 4` distributed keys held on separate hosts/HSMs).
2. Enforce strict transition rule at `block.index >= H_uhqc_activate`:
   - Every mainnet block MUST carry a valid `uhqc_qc` verified by `FinalityEngine.verify_quorum_certificate()` (`>= 2/3` weight of active validators using `ECDSA + NIST FIPS 204 ML-DSA-65`).
   - Enable persistent UHQC state snapshots (`univa_uhqc_state.json`) so finalized heights, validator sets, jailed timers, and slashed status survive full node restarts.
3. Optional Phase 4: Deploy WebAssembly (`liboqs` / ML-DSA-65) in `pwa/index.html` so end-user browser wallets can co-sign transactions directly with FIPS 204 ML-DSA-65.
