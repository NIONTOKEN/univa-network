"""
UNIVA Hybrid Quorum Consensus (UHQC) — Reproducible Performance Benchmark
Run via: python -m core.uhqc.benchmark
"""

import hashlib
import json
import statistics
import time

from core.blockchain import Blockchain, calculate_merkle_root
from core.transaction import canonical_tx_message
from core.uhqc import FinalityEngine, QuantumShield, ValidatorManager
from core.wallet import UnivaWallet


def _ms(sec: float) -> float:
    return round(sec * 1000.0, 3)


def run_benchmark(rounds: int = 10, pq_iters: int = 25) -> dict:
    w = UnivaWallet()
    pq = QuantumShield.generate_pq_identity()
    msg_bytes = b"UNIVA_UHQC_BENCHMARK_PAYLOAD_2026"
    msg_str = msg_bytes.decode()

    # 1. Standardized NIST FIPS 204 ML-DSA-65 + ECDSA Hybrid Sign/Verify
    t_sign_hybrid = []
    t_ver_hybrid = []
    for _ in range(pq_iters):
        t0 = time.perf_counter()
        sigs = QuantumShield.sign_hybrid(w, pq["mldsa65_private_seed"], "BENCH", msg_str)
        t_sign_hybrid.append((time.perf_counter() - t0) * 1000.0)

        t1 = time.perf_counter()
        ok = QuantumShield.verify_hybrid(
            w.public_key, pq["mldsa65_public_key"], "BENCH", msg_str, sigs["ecdsa_sig"], sigs["mldsa65_sig"]
        )
        assert ok
        t_ver_hybrid.append((time.perf_counter() - t1) * 1000.0)

    # 2. Standardized NIST FIPS 203 ML-KEM-768 + AES-256-GCM Session Setup
    t_kem = []
    for _ in range(pq_iters):
        t0 = time.perf_counter()
        ct, ss1 = QuantumShield.kem_encapsulate_session(pq["mlkem768_public_key"])
        ss2 = QuantumShield.kem_decapsulate_session(pq["mlkem768_private_seed"], ct)
        assert ss1 == ss2
        t_kem.append((time.perf_counter() - t0) * 1000.0)

    # 3. Full 4-Validator UHQC Finality Rounds (Proposal + 4x Bee Scout + Hybrid Votes + >=2/3 QC)
    sender = UnivaWallet()
    recv = UnivaWallet()
    bc = Blockchain(auto_load_path=None, network="mainnet")
    bc.authority_pubkeys = set()
    bc.chain[0].transactions = [{"type": "genesis", "to": sender.address, "amount": 100000.0, "timestamp": bc.chain[0].timestamp}]
    bc.chain[0].merkle_root = calculate_merkle_root(bc.chain[0].transactions)
    bc.chain[0].hash = bc.chain[0].calculate_hash()

    engine = FinalityEngine(chain_id=bc.chain_id)
    bc.uhqc_engine = engine
    actors = []
    for i in range(4):
        vw = UnivaWallet()
        vpq = QuantumShield.generate_pq_identity()
        ch = ValidatorManager.registration_challenge(bc.chain_id, vw.address, vw.public_key, vpq["mldsa65_public_key"], vpq["mlkem768_public_key"])
        rs = QuantumShield.sign_hybrid(vw, vpq["mldsa65_private_seed"], "VALIDATOR_REGISTER", ch)
        engine.validators.register_validator(
            vw.address, vw.public_key, vpq["mldsa65_public_key"], vpq["mlkem768_public_key"],
            rs["ecdsa_sig"], rs["mldsa65_sig"], moniker=f"BenchVal-{i+1}"
        )
        engine.validators.authorize_validator(vw.address, weight=1, authorized_by_admin=True)
        actors.append({"id": vw.address, "wallet": vw, "seed": vpq["mldsa65_private_seed"]})

    round_latencies = []
    qc_verify_latencies = []
    for r_idx in range(rounds):
        tx = {"type": "transfer", "from": sender.address, "to": recv.address, "amount": 1.0, "fee": 0.001, "nonce": r_idx, "public_key": sender.public_key}
        canon = canonical_tx_message(tx)
        tx["tx_id"] = hashlib.sha256(canon.encode()).hexdigest()
        tx["signature"] = sender.sign(canon)
        assert bc.add_transaction(tx)

        t0 = time.perf_counter()
        pid = engine.get_expected_proposer(bc, bc.height + 1, 0)
        p_actor = next(a for a in actors if a["id"] == pid)
        ok_p, _, prop = engine.propose_block(bc, p_actor["id"], p_actor["wallet"], p_actor["seed"], 0)
        assert ok_p
        for a in actors:
            ok_v, _, _ = engine.validate_and_vote(bc, prop["block"].index, 0, prop["block"].hash, a["id"], a["wallet"], a["seed"])
            assert ok_v
        ok_f, _, qc = engine.try_finalize(bc, prop["block"].index, 0, prop["block"].hash)
        assert ok_f
        round_latencies.append((time.perf_counter() - t0) * 1000.0)

        tv = time.perf_counter()
        assert engine.verify_quorum_certificate(qc)[0]
        qc_verify_latencies.append((time.perf_counter() - tv) * 1000.0)

    return {
        "pq_iterations": pq_iters,
        "consensus_rounds": rounds,
        "hybrid_sign_ms_avg": round(statistics.mean(t_sign_hybrid), 3),
        "hybrid_sign_ms_p95": round(sorted(t_sign_hybrid)[int(0.95 * (len(t_sign_hybrid) - 1))], 3),
        "hybrid_verify_ms_avg": round(statistics.mean(t_ver_hybrid), 3),
        "hybrid_verify_ms_p95": round(sorted(t_ver_hybrid)[int(0.95 * (len(t_ver_hybrid) - 1))], 3),
        "mlkem768_roundtrip_ms_avg": round(statistics.mean(t_kem), 3),
        "uhqc_4val_finality_round_ms_avg": round(statistics.mean(round_latencies), 3),
        "uhqc_4val_finality_round_ms_min": round(min(round_latencies), 3),
        "uhqc_4val_finality_round_ms_max": round(max(round_latencies), 3),
        "uhqc_qc_verify_4val_ms_avg": round(statistics.mean(qc_verify_latencies), 3),
        "estimated_single_tx_block_rounds_per_sec": round(1000.0 / statistics.mean(round_latencies), 2),
        "finalized_height": engine.finalized_height,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
