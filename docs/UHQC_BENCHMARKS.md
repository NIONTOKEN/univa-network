# UNIVA UHQC Performance Benchmark Report

**Execution Command:** `python -m core.uhqc.benchmark`
**Environment:** Windows (Python 3.14.6, `cryptography 49.0.0`, single-host CPU execution)

## 1. Measured Results

| Operation | Iterations / Scope | Measured Average | Min / Max / p95 | Notes |
|---|---|---|---|---|
| **Hybrid Sign (`ECDSA secp256k1 + ML-DSA-65`)** | 25 iterations | **3.676 ms** | p95: **5.863 ms** | Uses pure SHA-256 ECDSA + NIST FIPS 204 `ML-DSA-65` (`cryptography`) |
| **Hybrid Verify (`ECDSA secp256k1 + ML-DSA-65`)** | 25 iterations | **5.411 ms** | p95: **8.021 ms** | Strict AND-gate verification of both classical & PQ signatures |
| **NIST FIPS 203 `ML-KEM-768` Encapsulate + Decapsulate** | 25 iterations | **0.881 ms** | — | Produces 32-byte HKDF-SHA256 P2P session key |
| **Full 4-Validator UHQC Finality Round** | 10 sequential blocks | **134.424 ms** | Min: **101.184 ms** / Max: **225.744 ms** | Includes Ant proposer pick, block build + PoW diff=1, 4x Bee Scout validations, 4x hybrid votes, >=2/3 QC sealing, and chain commit |
| **4-Validator `QuorumCertificate` Independent Verification** | 10 certificates | **15.393 ms** | — | Re-verifies all 4 ECDSA + ML-DSA-65 signatures in QC |
| **Single-Host Consensus Round Throughput** | Derived from 10 rounds | **7.44 rounds/sec** | — | Single-process CPU benchmark (excludes wide-area network RTT) |

## 2. Cryptographic Key & Signature Wire Footprint
- `ML-DSA-65` Public Key: `1,952 bytes`
- `ML-DSA-65` Signature: `3,309 bytes`
- `ML-KEM-768` Encapsulation Key: `1,184 bytes`
- `ML-KEM-768` Ciphertext: `1,088 bytes`
- `secp256k1` Public Key: `64 bytes` / Signature: `64 bytes`

## 3. Honest Benchmark Boundaries
- These measurements reflect **in-process local CPU execution** on one Windows workstation.
- Wide-area network latency (TCP/WebSocket TLS + ML-DSA-65 3.3 KB signatures per validator vote across geographically distributed nodes) will dominate real multi-host finality time (~150–600 ms expected WAN propagation overhead per round).
