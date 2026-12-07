# UNIVA Hybrid Quorum Consensus (UHQC) — Technical Specification

**Protocol Version:** `UHQC/1.0` over `UNIVA Network v5.0` (Chain ID `210001` / `0x33451`)

## 1. Architectural Overview
UHQC layers a four-part hybrid consensus and validator framework onto UNIVA's sovereign Layer-1 blockchain without modifying the 5,000,000 UNIVA fixed-supply Genesis #0 or existing account/transaction rules:

1. **Quantum Shield (`core/uhqc/quantum_shield.py`):** Standardized Post-Quantum Cryptography using **NIST FIPS 204 (`ML-DSA-65`)** signatures and **NIST FIPS 203 (`ML-KEM-768`)** key encapsulation via OpenSSL 3.5+ / Python `cryptography 49.0.0`, bound with classical `secp256k1` ECDSA in an AND-gate hybrid scheme plus HKDF-SHA256 + AES-256-GCM P2P transport envelopes.
2. **Validator Manager (`core/uhqc/validator_manager.py`):** End-to-end validator state machine (`PENDING_AUTH` -> `ACTIVE` -> `OFFLINE_JAILED` -> `ACTIVE` or `SLASHED` / `REVOKED`), dual proof-of-possession registration, governance authorization, liveness tracking, double-vote detection & slashing, and cooldown-gated signed rejoin.
3. **Ant Colony Engine (`core/uhqc/ant_colony.py`):** Adaptive pheromone trails (`[0.10, 100.0]`) driving deterministic SHA-256 weighted proposer rotation (`weight * tau`), periodic evaporation (`1 - rho`), low-latency reinforcement, fault penalties, and P2P peer route ranking (`tau / sqrt(rtt)`).
4. **Bee Intelligence Engine (`core/uhqc/bee_intelligence.py`):** Independent block/transaction scouting (`scout_block_candidate`), per-validator waggle telemetry (`valid, quality_score, latency_ms, anomalies`), and weighted swarm approval gating before quorum voting/finality.
5. **Finality Engine & Protocol (`core/uhqc/finality_engine.py`, `core/uhqc/protocol.py`):** Domain-separated canonical wire messages (`UHQC_PROPOSAL`, `UHQC_VOTE`, `UHQC_FINALITY_QC`, `UHQC_HEARTBEAT`, `UHQC_EVIDENCE_DOUBLE_VOTE`, `UHQC_VALIDATOR_JOIN`, `UHQC_VALIDATOR_REJOIN`) with replay protection and `>= 2/3` supermajority `QuorumCertificate (QC)` production enforcing irreversible fork finality.

## 2. Quorum & Fork-Choice Mathematics
- Active validator weights `{w_i}` satisfy `W_total = sum(w_i for v_i in ACTIVE)`.
- Quorum requires `W_voted * 3 >= W_total * 2` AND Bee Swarm evaluation approval (`positive_weight * 3 >= total_active_weight * 2` and `negative_weight * 3 < total_active_weight`).
- Finalized blocks at `height <= finalized_height` cannot be reverted by `Blockchain.replace_chain()`.

## 3. Block & Chain Compatibility
- `Block.uhqc_qc` stores an optional QuorumCertificate dictionary excluded from `Block.calculate_hash()` so historical PoA blocks (#0..#4) retain bit-identical hashes.
- `Blockchain.accept_block()` and `_validate_chain_state()` verify attached `uhqc_qc` cryptographically via `FinalityEngine.verify_quorum_certificate()` and reject any forged or tampered certificate.
