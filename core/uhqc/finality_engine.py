"""
UNIVA Hybrid Quorum Consensus (UHQC) — Finality Engine
======================================================
Coordinates deterministic 2/3+ BFT-quorum finality over UNIVA Sovereign L1:
  - Ant Colony selects deterministic weighted leader for (height, round)
  - Leader creates hybrid-signed block proposal (ECDSA + NIST ML-DSA-65)
  - Independent active validators run Bee Scouting & submit signed votes
  - ValidatorManager enforces single-vote-per-(height, round) & slashes equivocation
  - >= 2/3 weighted quorum produces an immutable QuorumCertificate (QC)
  - Finalized blocks cannot be rolled back or reorged
"""

import hashlib
import json
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from core.uhqc.ant_colony import AntColonyEngine
from core.uhqc.bee_intelligence import BeeIntelligenceEngine
from core.uhqc.protocol import ConsensusMessageProtocol
from core.uhqc.quantum_shield import QuantumShield
from core.uhqc.validator_manager import ValidatorManager


class FinalityEngine:
    """Deterministic UHQC coordinator tying Ant Colony, Bee Intelligence, Quantum Shield & Validators."""

    def __init__(
        self,
        chain_id: int = 210001,
        ant_engine: Optional[AntColonyEngine] = None,
        bee_engine: Optional[BeeIntelligenceEngine] = None,
        validator_manager: Optional[ValidatorManager] = None,
        protocol: Optional[ConsensusMessageProtocol] = None,
    ) -> None:
        self.chain_id = int(chain_id)
        self.ant = ant_engine or AntColonyEngine()
        self.bee = bee_engine or BeeIntelligenceEngine()
        self.validators = validator_manager or ValidatorManager(chain_id=self.chain_id, ant_engine=self.ant)
        self.protocol = protocol or ConsensusMessageProtocol(chain_id=self.chain_id)
        self._lock = threading.RLock()

        # (height, round, block_hash) -> proposal bundle
        self.proposals: Dict[tuple, Dict[str, Any]] = {}
        # (height, round, block_hash) -> {validator_id: vote_record}
        self._round_votes: Dict[tuple, Dict[str, Dict[str, Any]]] = {}
        # height -> QuorumCertificate dict
        self.finality_certificates: Dict[int, Dict[str, Any]] = {}
        self.finalized_height: int = 0
        self.finalized_block_hash: str = ""

    @staticmethod
    def _build_candidate_block(blockchain: Any, proposer_id: str, extra_txs: Optional[List[dict]] = None):
        """Construct deterministic valid UNIVA PoA/UHQC candidate block without mutating chain yet."""
        from core.blockchain import Block, calculate_merkle_root
        with blockchain._lock:
            last = blockchain.last_block
            new_index = last.index + 1
            mtp = blockchain.get_median_time_past(11) if hasattr(blockchain, "get_median_time_past") else 0.0
            eff_ts = max(time.time(), mtp + 0.01, last.timestamp + 0.01)

            valid_txs: List[dict] = []
            seen_ids = set()
            total_fees = 0.0
            candidates = list(extra_txs) if extra_txs is not None else list(blockchain.pending_transactions)
            orig_pending = blockchain.pending_transactions
            blockchain.pending_transactions = []
            try:
                for tx in candidates:
                    tid = tx.get("tx_id")
                    if not tid or tid in seen_ids:
                        continue
                    if blockchain.verify_transaction(tx, include_pending=True, block_timestamp=eff_ts):
                        valid_txs.append(dict(tx))
                        seen_ids.add(tid)
                        blockchain.pending_transactions.append(dict(tx))
                        total_fees = round(total_fees + float(tx.get("fee", 0.0)), 8)
            finally:
                blockchain.pending_transactions = orig_pending

            coinbase = {
                "type": "coinbase",
                "from": "network_mint",
                "to": proposer_id,
                "amount": round(0.0 + total_fees, 8),
                "subsidy": 0.0,
                "fees": total_fees,
                "tx_id": hashlib.sha256(f"uhqc_cb_{new_index}_{proposer_id}_{eff_ts}".encode()).hexdigest(),
                "timestamp": eff_ts,
            }
            all_txs = [coinbase] + valid_txs
            merkle = calculate_merkle_root(all_txs)
            blk = Block(
                index=new_index,
                transactions=all_txs,
                previous_hash=last.hash,
                difficulty=blockchain.difficulty,
                reward=0.0,
                miner_address=proposer_id,
                merkle_root=merkle,
                timestamp=eff_ts,
            )
            nonce = 0
            target = "0" * blk.difficulty
            while True:
                blk.nonce = nonce
                h = blk.calculate_hash()
                if h.startswith(target):
                    blk.hash = h
                    break
                nonce += 1
            return blk

    def get_expected_proposer(self, blockchain: Any, height: int, round_num: int = 0) -> Optional[str]:
        active = self.validators.get_active_validators()
        prev_hash = blockchain.chain[height - 1].hash if (height > 0 and height - 1 < len(blockchain.chain)) else (
            blockchain.last_block.hash if blockchain.chain else ("0" * 64)
        )
        return self.ant.select_proposer(active, height, round_num, prev_hash)

    def propose_block(
        self,
        blockchain: Any,
        proposer_id: str,
        proposer_ecdsa_wallet: Any,
        proposer_mldsa65_seed: str,
        round_num: int = 0,
        authority_wallet: Optional[Any] = None,
        extra_txs: Optional[List[dict]] = None,
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        from core.wallet import normalize_address
        pid = normalize_address(proposer_id)
        if not self.validators.is_active(pid):
            return False, "proposer_not_active", None

        next_height = blockchain.height + 1
        expected = self.get_expected_proposer(blockchain, next_height, round_num)
        if expected != pid:
            return False, f"unexpected_proposer:expected={expected}", None

        blk = self._build_candidate_block(blockchain, pid, extra_txs=extra_txs)
        if authority_wallet is not None:
            blk.sign_authority(authority_wallet)

        blk_dict = blk.to_dict()
        proposal_msg = self.protocol.create_signed_message(
            "UHQC_PROPOSAL",
            pid,
            blk.index,
            round_num,
            {"block": blk_dict, "block_hash": blk.hash},
            proposer_ecdsa_wallet,
            proposer_mldsa65_seed,
        )
        key = (blk.index, int(round_num), blk.hash.lower())
        with self._lock:
            self.proposals[key] = {
                "block": blk,
                "block_dict": blk_dict,
                "message": proposal_msg,
                "proposer_id": pid,
                "created_at": time.time(),
            }
        return True, "proposed", self.proposals[key]

    def receive_proposal_message(self, proposal_msg: Dict[str, Any]) -> Tuple[bool, str]:
        ok, reason = self.protocol.verify_message(proposal_msg, self.validators, require_active=True)
        if not ok:
            return False, reason
        payload = proposal_msg.get("payload", {})
        blk_dict = payload.get("block")
        if not isinstance(blk_dict, dict):
            return False, "missing_block_payload"
        from core.blockchain import Block
        blk = Block.from_dict(blk_dict)
        if blk.hash != blk.calculate_hash() or blk.hash != payload.get("block_hash"):
            return False, "corrupt_proposal_hash"
        key = (blk.index, int(proposal_msg["round"]), blk.hash.lower())
        with self._lock:
            self.proposals[key] = {
                "block": blk,
                "block_dict": blk_dict,
                "message": proposal_msg,
                "proposer_id": proposal_msg["sender_id"],
                "created_at": time.time(),
            }
        return True, "proposal_accepted"

    def validate_and_vote(
        self,
        blockchain: Any,
        height: int,
        round_num: int,
        block_hash: str,
        validator_id: str,
        validator_ecdsa_wallet: Any,
        validator_mldsa65_seed: str,
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """Run independent Bee Scouting validation and cast hybrid-signed vote if valid."""
        from core.wallet import normalize_address
        vid = normalize_address(validator_id)
        if not self.validators.is_active(vid):
            return False, "validator_not_active", None

        key = (int(height), int(round_num), block_hash.lower())
        prop = self.proposals.get(key)
        if not prop:
            return False, "proposal_not_found", None

        # Independent swarm scout validation
        scout = self.bee.scout_block_candidate(blockchain, prop["block"])
        val_rec = self.validators.validators[vid]
        self.bee.submit_waggle_signal(vid, height, round_num, block_hash.lower(), scout, weight=val_rec["weight"])

        if not scout["valid"]:
            self.ant.penalize_validator(prop["proposer_id"], multiplier=0.4)
            return False, f"proposal_rejected_by_bee_scout:{','.join(scout['anomalies'])}", None

        vote_msg_str = f"UNIVA_UHQC_VOTE|{self.chain_id}|{int(height)}|{int(round_num)}|{block_hash.lower()}"
        sigs = QuantumShield.sign_hybrid(validator_ecdsa_wallet, validator_mldsa65_seed, "VOTE", vote_msg_str)
        ok, vreason, evidence = self.validators.record_vote_and_check_equivocation(
            vid, height, round_num, block_hash.lower(), sigs["ecdsa_sig"], sigs["mldsa65_sig"]
        )
        if not ok:
            return False, vreason, evidence

        with self._lock:
            votes = self._round_votes.setdefault(key, {})
            votes[vid] = {
                "validator_id": vid,
                "weight": int(val_rec["weight"]),
                "ecdsa_sig": sigs["ecdsa_sig"],
                "mldsa65_sig": sigs["mldsa65_sig"],
                "latency_ms": scout["latency_ms"],
                "timestamp": time.time(),
            }
        self.ant.reinforce_validator(vid, delta=1.5, latency_ms=scout["latency_ms"])
        return True, "voted", {"vote": votes[vid], "scout": scout}

    def try_finalize(
        self,
        blockchain: Any,
        height: int,
        round_num: int,
        block_hash: str,
        commit_to_chain: bool = True,
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """Check 2/3+ quorum & Bee swarm confidence; produce QuorumCertificate and finalize block."""
        key = (int(height), int(round_num), block_hash.lower())
        with self._lock:
            if height in self.finality_certificates:
                existing = self.finality_certificates[height]
                if existing["block_hash"] == block_hash.lower():
                    return True, "already_finalized", existing
                return False, "height_already_finalized_different_hash", None

            prop = self.proposals.get(key)
            if not prop:
                return False, "proposal_not_found", None

            total_w = self.validators.total_active_weight()
            if total_w <= 0:
                return False, "no_active_validators", None

            votes = self._round_votes.get(key, {})
            voted_w = 0
            valid_voters: Dict[str, Any] = {}
            for vid, v in votes.items():
                if not self.validators.is_active(vid):
                    continue
                voted_w += int(self.validators.validators[vid]["weight"])
                valid_voters[vid] = v

            # Strict BFT Supermajority Quorum: >= 2/3 of active weight
            if voted_w * 3 < total_w * 2:
                return False, f"quorum_not_reached:{voted_w}/{total_w}", None

            swarm = self.bee.evaluate_swarm(height, round_num, block_hash.lower(), total_w)
            if not swarm["approved"]:
                return False, f"bee_swarm_rejected:{','.join(swarm['anomalies'])}", None

            qc = {
                "protocol": "UHQC/1.0",
                "chain_id": self.chain_id,
                "height": int(height),
                "round": int(round_num),
                "block_hash": block_hash.lower(),
                "proposer_id": prop["proposer_id"],
                "total_active_weight": int(total_w),
                "voted_weight": int(voted_w),
                "quorum_threshold_num": 2,
                "quorum_threshold_den": 3,
                "bee_confidence": swarm["confidence_score"],
                "voter_count": len(valid_voters),
                "signatures": dict(valid_voters),
                "finalized_at": time.time(),
            }
            block_payload = dict(prop["block_dict"])
            block_payload["uhqc_qc"] = qc
            if commit_to_chain:
                if not blockchain.accept_block(block_payload):
                    return False, "blockchain_accept_failed", None
            self.finality_certificates[int(height)] = qc
            self.finalized_height = max(self.finalized_height, int(height))
            self.finalized_block_hash = block_hash.lower()
            if prop["proposer_id"] in self.validators.validators:
                self.validators.validators[prop["proposer_id"]]["proposals_committed"] += 1
            self.ant.reinforce_validator(prop["proposer_id"], delta=3.0, latency_ms=25.0)
            self.ant.evaporate()
            return True, "finalized", qc

    def verify_quorum_certificate(self, qc: Dict[str, Any]) -> Tuple[bool, str]:
        """Independently verify every dual signature (ECDSA + NIST ML-DSA-65) in a QuorumCertificate."""
        try:
            h = int(qc["height"])
            r = int(qc["round"])
            bhash = str(qc["block_hash"]).lower()
            total_w = int(qc["total_active_weight"])
            sigs = qc.get("signatures", {})
            if not isinstance(sigs, dict) or total_w <= 0:
                return False, "invalid_qc_structure"
            counted_w = 0
            vote_msg = f"UNIVA_UHQC_VOTE|{self.chain_id}|{h}|{r}|{bhash}"
            for vid, s in sigs.items():
                rec = self.validators.validators.get(vid)
                if not rec:
                    return False, f"unknown_signer:{vid}"
                ok = QuantumShield.verify_hybrid(
                    rec["ecdsa_pubkey"],
                    rec["mldsa65_pubkey"],
                    "VOTE",
                    vote_msg,
                    str(s.get("ecdsa_sig", "")),
                    str(s.get("mldsa65_sig", "")),
                )
                if not ok:
                    return False, f"invalid_qc_dual_signature:{vid}"
                counted_w += int(s.get("weight", 1))
            if counted_w * 3 < total_w * 2:
                return False, "insufficient_qc_quorum_weight"
            return True, "valid_qc"
        except Exception as exc:
            return False, f"qc_verify_error:{exc}"

    def snapshot(self) -> Dict[str, Any]:
        return {
            "protocol": "UHQC (UNIVA Hybrid Quorum Consensus)",
            "finalized_height": self.finalized_height,
            "finalized_block_hash": self.finalized_block_hash,
            "certificates_count": len(self.finality_certificates),
            "validator_counts": {
                "total": len(self.validators.validators),
                "active": len(self.validators.get_active_validators()),
                "offline_jailed": sum(1 for v in self.validators.validators.values() if v["status"] == "OFFLINE_JAILED"),
                "slashed": sum(1 for v in self.validators.validators.values() if v["status"] == "SLASHED"),
                "pending_auth": sum(1 for v in self.validators.validators.values() if v["status"] == "PENDING_AUTH"),
            },
            "double_vote_evidences": len(self.validators.double_vote_evidence),
            "bee_intelligence": self.bee.snapshot(),
            "ant_colony": self.ant.snapshot(),
            "quantum_shield": QuantumShield.get_algorithm_inventory(),
        }
