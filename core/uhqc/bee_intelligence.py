"""
UNIVA Hybrid Quorum Consensus (UHQC) — Bee Intelligence Module
=============================================================
Collective swarm validation inspired by honeybee scout -> waggle-dance -> quorum:
  - Scouts perform independent cryptographic, structural & state checks on proposals
  - Waggle signals carry per-validator validity verdict, latency & anomaly flags
  - Swarm aggregation computes weighted confidence score & prevents bad blocks
"""

import time
from typing import Any, Dict, List, Optional


class BeeIntelligenceEngine:
    """Collective independent verification & swarm fitness evaluator."""

    def __init__(self) -> None:
        # (height, round, block_hash) -> {validator_id: signal_dict}
        self._waggle_signals: Dict[tuple, Dict[str, Dict[str, Any]]] = {}
        self.last_confidence_score: float = 0.0
        self.total_evaluations: int = 0
        self.total_anomalies_blocked: int = 0

    @staticmethod
    def scout_block_candidate(blockchain: Any, block: Any) -> Dict[str, Any]:
        """
        Independent local validator verification ("bee scouting") of a proposed block:
        Checks index continuity, previous_hash, PoW/difficulty, merkle root, timestamp,
        authority rules (if active), and every non-coinbase tx against current state.
        """
        anomalies: List[str] = []
        t0 = time.perf_counter()
        try:
            from core.blockchain import calculate_merkle_root
            from core.wallet import validate_address

            if not blockchain.chain:
                return {"valid": False, "anomalies": ["missing_genesis"], "latency_ms": 0.0}

            prev = blockchain.last_block
            if block.index != prev.index + 1:
                anomalies.append("index_mismatch")
            if block.previous_hash != prev.hash:
                anomalies.append("previous_hash_mismatch")
            if block.hash != block.calculate_hash():
                anomalies.append("block_hash_mismatch")
            if block.merkle_root != calculate_merkle_root(block.transactions):
                anomalies.append("merkle_root_mismatch")
            if not block.hash.startswith("0" * block.difficulty):
                anomalies.append("difficulty_target_failed")
            mtp = blockchain.get_median_time_past(11) if hasattr(blockchain, "get_median_time_past") else 0.0
            if block.timestamp <= mtp or block.timestamp > time.time() + 7200:
                anomalies.append("timestamp_out_of_bounds")
            if not validate_address(block.miner_address, network=blockchain.network):
                anomalies.append("invalid_proposer_address")

            if not block.transactions or block.transactions[0].get("type") != "coinbase":
                anomalies.append("missing_coinbase")
            else:
                cb = block.transactions[0]
                if abs(float(block.reward)) > 1e-8:
                    anomalies.append("non_zero_inflation_reward")
                if cb.get("to") != block.miner_address:
                    anomalies.append("coinbase_recipient_mismatch")

            # Independently validate all user transactions against pre-block state
            seen_ids = set()
            total_fees = 0.0
            with blockchain._lock:
                orig_pending = blockchain.pending_transactions
                blockchain.pending_transactions = []
                try:
                    for tx in block.transactions[1:]:
                        tid = tx.get("tx_id")
                        if not tid or tid in seen_ids:
                            anomalies.append(f"duplicate_or_missing_txid:{tid}")
                            continue
                        if not blockchain.verify_transaction(tx, include_pending=True, block_timestamp=block.timestamp):
                            anomalies.append(f"invalid_tx:{str(tid)[:16]}")
                            continue
                        seen_ids.add(tid)
                        blockchain.pending_transactions.append(tx)
                        total_fees = round(total_fees + float(tx.get("fee", 0.0)), 8)
                finally:
                    blockchain.pending_transactions = orig_pending

            if block.transactions and block.transactions[0].get("type") == "coinbase":
                expected_cb = round(float(block.reward) + total_fees, 8)
                if abs(float(block.transactions[0].get("amount", -1)) - expected_cb) > 1e-8:
                    anomalies.append("coinbase_fee_mismatch")
        except Exception as exc:
            anomalies.append(f"scout_exception:{exc}")

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        return {
            "valid": len(anomalies) == 0,
            "anomalies": anomalies,
            "tx_checked": max(0, len(getattr(block, "transactions", [])) - 1),
            "latency_ms": elapsed_ms,
            "quality_score": 1.0 if len(anomalies) == 0 else max(0.0, 1.0 - 0.35 * len(anomalies)),
        }

    def submit_waggle_signal(
        self,
        validator_id: str,
        height: int,
        round_num: int,
        block_hash: str,
        report: Dict[str, Any],
        weight: int = 1,
    ) -> Dict[str, Any]:
        key = (int(height), int(round_num), str(block_hash))
        bucket = self._waggle_signals.setdefault(key, {})
        sig = {
            "validator_id": validator_id,
            "valid": bool(report.get("valid", False)),
            "quality_score": float(report.get("quality_score", 1.0 if report.get("valid") else 0.0)),
            "latency_ms": float(report.get("latency_ms", 1.0)),
            "anomalies": list(report.get("anomalies", [])),
            "weight": max(1, int(weight)),
            "timestamp": time.time(),
        }
        bucket[validator_id] = sig
        return sig

    def evaluate_swarm(
        self,
        height: int,
        round_num: int,
        block_hash: str,
        total_active_weight: int,
    ) -> Dict[str, Any]:
        key = (int(height), int(round_num), str(block_hash))
        signals = self._waggle_signals.get(key, {})
        positive_weight = 0
        negative_weight = 0
        weighted_quality = 0.0
        anomalies: List[str] = []

        for s in signals.values():
            w = int(s["weight"])
            if s["valid"]:
                positive_weight += w
                weighted_quality += w * s["quality_score"]
            else:
                negative_weight += w
                anomalies.extend(s["anomalies"])

        total_w = max(1, int(total_active_weight))
        confidence = round(min(1.0, weighted_quality / total_w), 4)
        approved = (positive_weight * 3 >= total_w * 2) and (negative_weight * 3 < total_w)

        self.total_evaluations += 1
        self.last_confidence_score = confidence
        if not approved and negative_weight > 0:
            self.total_anomalies_blocked += 1

        return {
            "height": height,
            "round": round_num,
            "block_hash": block_hash,
            "signals_count": len(signals),
            "positive_weight": positive_weight,
            "negative_weight": negative_weight,
            "total_active_weight": total_active_weight,
            "confidence_score": confidence,
            "approved": approved,
            "anomalies": sorted(set(anomalies)),
        }

    def snapshot(self) -> Dict[str, Any]:
        return {
            "last_confidence_score": self.last_confidence_score,
            "total_evaluations": self.total_evaluations,
            "total_anomalies_blocked": self.total_anomalies_blocked,
            "active_rounds_tracked": len(self._waggle_signals),
        }
