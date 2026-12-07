"""
UNIVA Hybrid Quorum Consensus (UHQC) — Ant Colony Engine
=======================================================
Adaptive distributed organization inspired by Ant Colony Optimization (ACO):
  - Maintains bounded pheromone trails for active validators & P2P routes
  - Deterministic weighted proposer rotation (verifiable across all honest nodes)
  - Automatic pheromone evaporation, reinforcement on valid rounds, and sharp
    decay on missed rounds / latency spikes / slashing
"""

import hashlib
import math
from typing import Any, Dict, List, Optional


MIN_PHEROMONE = 0.10
MAX_PHEROMONE = 100.0
DEFAULT_PHEROMONE = 10.0


class AntColonyEngine:
    """Adaptive pheromone-based scheduler for validator rotation and peer routing."""

    def __init__(self, evaporation_rate: float = 0.05) -> None:
        self.evaporation_rate = max(0.001, min(0.5, float(evaporation_rate)))
        self.validator_pheromones: Dict[str, float] = {}
        self.route_pheromones: Dict[str, float] = {}
        self.route_latencies_ms: Dict[str, float] = {}

    def ensure_validator(self, validator_id: str, initial: float = DEFAULT_PHEROMONE) -> float:
        if validator_id not in self.validator_pheromones:
            self.validator_pheromones[validator_id] = max(MIN_PHEROMONE, min(MAX_PHEROMONE, float(initial)))
        return self.validator_pheromones[validator_id]

    def get_pheromone(self, validator_id: str) -> float:
        return self.validator_pheromones.get(validator_id, MIN_PHEROMONE)

    def evaporate(self) -> None:
        """Apply global pheromone evaporation across validators and peer routes."""
        decay = 1.0 - self.evaporation_rate
        for vid in list(self.validator_pheromones.keys()):
            self.validator_pheromones[vid] = round(
                max(MIN_PHEROMONE, self.validator_pheromones[vid] * decay), 6
            )
        for pid in list(self.route_pheromones.keys()):
            self.route_pheromones[pid] = round(
                max(MIN_PHEROMONE, self.route_pheromones[pid] * decay), 6
            )

    def reinforce_validator(self, validator_id: str, delta: float = 2.0, latency_ms: float = 50.0) -> float:
        """Deposit pheromone proportional to successful participation and low latency."""
        cur = self.ensure_validator(validator_id)
        latency_factor = 1.0 / (1.0 + max(0.0, float(latency_ms)) / 500.0)
        new_val = min(MAX_PHEROMONE, cur + float(delta) * latency_factor)
        self.validator_pheromones[validator_id] = round(new_val, 6)
        return self.validator_pheromones[validator_id]

    def penalize_validator(self, validator_id: str, multiplier: float = 0.5) -> float:
        """Reduce pheromone when a validator misses slots, delays, or acts faults."""
        cur = self.ensure_validator(validator_id)
        new_val = max(MIN_PHEROMONE, cur * max(0.0, min(0.99, float(multiplier))))
        self.validator_pheromones[validator_id] = round(new_val, 6)
        return self.validator_pheromones[validator_id]

    def slash_validator(self, validator_id: str) -> None:
        self.validator_pheromones[validator_id] = 0.0

    def select_proposer(
        self,
        active_validators: List[Dict[str, Any]],
        height: int,
        round_num: int,
        prev_hash: str,
    ) -> Optional[str]:
        """
        Deterministically select block proposer from active validators using
        SHA-256(prev_hash|height|round) weighted by (weight * pheromone).
        Every honest node computes the identical proposer for a given slot.
        """
        eligible = sorted(
            [v for v in active_validators if int(v.get("weight", 0)) > 0],
            key=lambda x: x["validator_id"],
        )
        if not eligible:
            return None

        scored: List[tuple] = []
        total_score = 0.0
        for v in eligible:
            vid = v["validator_id"]
            w = max(1.0, float(v.get("weight", 1)))
            tau = max(MIN_PHEROMONE, self.ensure_validator(vid))
            # Bounded weight * pheromone^alpha (alpha=1.0)
            s = w * tau
            scored.append((vid, s))
            total_score += s

        if total_score <= 0:
            return eligible[0]["validator_id"]

        seed_bytes = f"UNIVA-ACO-PROPOSER|{prev_hash}|{height}|{round_num}".encode("utf-8")
        digest_int = int.from_bytes(hashlib.sha256(seed_bytes).digest()[:8], "big")
        target = (digest_int / float(1 << 64)) * total_score

        acc = 0.0
        for vid, s in scored:
            acc += s
            if target <= acc:
                return vid
        return scored[-1][0]

    def record_route_metric(self, peer_id: str, rtt_ms: float, success: bool = True) -> float:
        cur = self.route_pheromones.get(peer_id, DEFAULT_PHEROMONE)
        self.route_latencies_ms[peer_id] = round(max(1.0, float(rtt_ms)), 3)
        if success:
            gain = 2.0 / (1.0 + max(1.0, float(rtt_ms)) / 250.0)
            cur = min(MAX_PHEROMONE, cur + gain)
        else:
            cur = max(MIN_PHEROMONE, cur * 0.4)
        self.route_pheromones[peer_id] = round(cur, 6)
        return self.route_pheromones[peer_id]

    def rank_peers(self, peer_ids: List[str]) -> List[str]:
        def score(pid: str) -> float:
            tau = self.route_pheromones.get(pid, DEFAULT_PHEROMONE)
            rtt = self.route_latencies_ms.get(pid, 100.0)
            return tau / math.sqrt(max(1.0, rtt))

        return sorted(list(peer_ids), key=score, reverse=True)

    def snapshot(self) -> Dict[str, Any]:
        return {
            "evaporation_rate": self.evaporation_rate,
            "validator_pheromones": dict(self.validator_pheromones),
            "route_pheromones": dict(self.route_pheromones),
            "route_latencies_ms": dict(self.route_latencies_ms),
        }
