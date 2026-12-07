"""
UNIVA Hybrid Quorum Consensus (UHQC) — Validator Management Engine
=================================================================
Complete, verifiable validator lifecycle:
  1. Registration (ECDSA + NIST ML-DSA-65 + ML-KEM-768 keys with dual proof-of-possession)
  2. Explicit governance/admin authorization (PENDING_AUTH -> ACTIVE; self-promotion forbidden)
  3. Identity verification (dual ECDSA + ML-DSA-65 signature verification)
  4. Vote tracking & equivocation (double-vote) prevention + instant SLASHED transition
  5. Liveness / missed-slot / heartbeat drop detection (ACTIVE -> OFFLINE_JAILED)
  6. Signed rejoin process after cooldown (OFFLINE_JAILED -> ACTIVE)
"""

import time
from typing import Any, Dict, List, Optional, Tuple

from core.uhqc.ant_colony import AntColonyEngine, DEFAULT_PHEROMONE
from core.uhqc.quantum_shield import (
    MLDSA65_PUB_BYTES,
    MLKEM768_PUB_BYTES,
    QuantumShield,
)

STATUS_PENDING_AUTH = "PENDING_AUTH"
STATUS_ACTIVE = "ACTIVE"
STATUS_OFFLINE_JAILED = "OFFLINE_JAILED"
STATUS_SLASHED = "SLASHED"
STATUS_REVOKED = "REVOKED"


class ValidatorManager:
    """Manages UHQC validator identities, authorization, liveness, slashing, and rejoin."""

    def __init__(
        self,
        chain_id: int = 210001,
        ant_engine: Optional[AntColonyEngine] = None,
        max_missed_rounds: int = 3,
        heartbeat_timeout_sec: float = 30.0,
        rejoin_cooldown_sec: float = 5.0,
    ) -> None:
        self.chain_id = int(chain_id)
        self.ant_engine = ant_engine or AntColonyEngine()
        self.max_missed_rounds = max(1, int(max_missed_rounds))
        self.heartbeat_timeout_sec = max(2.0, float(heartbeat_timeout_sec))
        self.rejoin_cooldown_sec = max(0.0, float(rejoin_cooldown_sec))

        # validator_id -> record dict
        self.validators: Dict[str, Dict[str, Any]] = {}
        # (validator_id, height, round) -> {"block_hash": ..., "ecdsa_sig": ..., "mldsa65_sig": ...}
        self._votes: Dict[tuple, Dict[str, Any]] = {}
        self.double_vote_evidence: List[Dict[str, Any]] = []

    @staticmethod
    def registration_challenge(
        chain_id: int,
        validator_id: str,
        ecdsa_pubkey: str,
        mldsa65_pubkey: str,
        mlkem768_pubkey: str,
    ) -> str:
        return (
            f"UNIVA_UHQC_REGISTER|{chain_id}|{validator_id.strip().lower()}|"
            f"{ecdsa_pubkey.strip().lower()}|{mldsa65_pubkey.strip().lower()}|{mlkem768_pubkey.strip().lower()}"
        )

    @staticmethod
    def rejoin_challenge(
        chain_id: int,
        validator_id: str,
        height: int,
        tip_hash: str,
    ) -> str:
        return f"UNIVA_UHQC_REJOIN|{chain_id}|{validator_id.strip().lower()}|{int(height)}|{tip_hash.strip().lower()}"

    def register_validator(
        self,
        validator_id: str,
        ecdsa_pubkey: str,
        mldsa65_pubkey: str,
        mlkem768_pubkey: str,
        ecdsa_sig: str,
        mldsa65_sig: str,
        moniker: str = "",
        network: str = "mainnet",
    ) -> Tuple[bool, str]:
        from core.wallet import get_valid_sender_addresses, normalize_address, validate_address

        vid = normalize_address(validator_id)
        epk = (ecdsa_pubkey or "").strip().lower()
        pq_pk = (mldsa65_pubkey or "").strip().lower()
        kem_pk = (mlkem768_pubkey or "").strip().lower()

        if not validate_address(vid, network=network):
            return False, "invalid_validator_address"
        if vid in self.validators:
            return False, "validator_already_registered"
        if vid not in get_valid_sender_addresses(epk, network=network):
            return False, "ecdsa_pubkey_address_mismatch"
        if len(pq_pk) != MLDSA65_PUB_BYTES * 2:
            return False, "invalid_mldsa65_pubkey_length"
        if len(kem_pk) != MLKEM768_PUB_BYTES * 2:
            return False, "invalid_mlkem768_pubkey_length"

        challenge = self.registration_challenge(self.chain_id, vid, epk, pq_pk, kem_pk)
        if not QuantumShield.verify_hybrid(
            epk, pq_pk, "VALIDATOR_REGISTER", challenge, ecdsa_sig, mldsa65_sig
        ):
            return False, "invalid_dual_ownership_proof"

        now = time.time()
        self.validators[vid] = {
            "validator_id": vid,
            "moniker": (moniker or vid[:14]).strip()[:40],
            "ecdsa_pubkey": epk,
            "mldsa65_pubkey": pq_pk,
            "mlkem768_pubkey": kem_pk,
            "status": STATUS_PENDING_AUTH,
            "weight": 0,
            "missed_rounds": 0,
            "last_heartbeat": now,
            "jailed_at": 0.0,
            "registered_at": now,
            "authorized_at": 0.0,
            "proposals_committed": 0,
            "votes_cast": 0,
        }
        return True, "pending_authorization"

    def authorize_validator(
        self,
        validator_id: str,
        weight: int = 1,
        authorized_by_admin: bool = False,
    ) -> Tuple[bool, str]:
        if not authorized_by_admin:
            return False, "admin_or_governance_authorization_required"
        from core.wallet import normalize_address
        vid = normalize_address(validator_id)
        rec = self.validators.get(vid)
        if not rec:
            return False, "validator_not_found"
        if rec["status"] == STATUS_SLASHED:
            return False, "slashed_validator_cannot_be_authorized"
        w = int(weight)
        if w <= 0:
            return False, "weight_must_be_positive"

        rec["status"] = STATUS_ACTIVE
        rec["weight"] = w
        rec["missed_rounds"] = 0
        rec["last_heartbeat"] = time.time()
        rec["authorized_at"] = time.time()
        self.ant_engine.ensure_validator(vid, initial=DEFAULT_PHEROMONE)
        return True, "authorized"

    def revoke_validator(self, validator_id: str, authorized_by_admin: bool = False) -> Tuple[bool, str]:
        if not authorized_by_admin:
            return False, "admin_authorization_required"
        from core.wallet import normalize_address
        vid = normalize_address(validator_id)
        rec = self.validators.get(vid)
        if not rec:
            return False, "validator_not_found"
        rec["status"] = STATUS_REVOKED
        rec["weight"] = 0
        self.ant_engine.slash_validator(vid)
        return True, "revoked"

    def is_active(self, validator_id: str) -> bool:
        rec = self.validators.get(validator_id)
        return bool(rec and rec["status"] == STATUS_ACTIVE and rec["weight"] > 0)

    def get_active_validators(self) -> List[Dict[str, Any]]:
        return [
            dict(v, pheromone=self.ant_engine.get_pheromone(v["validator_id"]))
            for v in self.validators.values()
            if v["status"] == STATUS_ACTIVE and v["weight"] > 0
        ]

    def total_active_weight(self) -> int:
        return sum(int(v["weight"]) for v in self.validators.values() if v["status"] == STATUS_ACTIVE)

    def verify_validator_dual_sig(
        self,
        validator_id: str,
        domain: str,
        canonical_message: str,
        ecdsa_sig: str,
        mldsa65_sig: str,
        require_active: bool = True,
    ) -> bool:
        rec = self.validators.get(validator_id)
        if not rec:
            return False
        if require_active and rec["status"] != STATUS_ACTIVE:
            return False
        return QuantumShield.verify_hybrid(
            rec["ecdsa_pubkey"],
            rec["mldsa65_pubkey"],
            domain,
            canonical_message,
            ecdsa_sig,
            mldsa65_sig,
        )

    def record_heartbeat(
        self,
        validator_id: str,
        height: int,
        ecdsa_sig: str,
        mldsa65_sig: str,
        now_ts: Optional[float] = None,
    ) -> Tuple[bool, str]:
        from core.wallet import normalize_address
        vid = normalize_address(validator_id)
        rec = self.validators.get(vid)
        if not rec:
            return False, "validator_not_found"
        if rec["status"] != STATUS_ACTIVE:
            return False, f"validator_not_active:{rec['status']}"
        msg = f"UNIVA_UHQC_HB|{self.chain_id}|{vid}|{int(height)}"
        if not self.verify_validator_dual_sig(vid, "HEARTBEAT", msg, ecdsa_sig, mldsa65_sig, require_active=True):
            return False, "invalid_heartbeat_signature"
        rec["last_heartbeat"] = float(now_ts if now_ts is not None else time.time())
        rec["missed_rounds"] = 0
        self.ant_engine.reinforce_validator(vid, delta=0.5, latency_ms=20.0)
        return True, "ok"

    def mark_missed_round(self, validator_id: str, now_ts: Optional[float] = None) -> str:
        from core.wallet import normalize_address
        vid = normalize_address(validator_id)
        rec = self.validators.get(vid)
        if not rec or rec["status"] != STATUS_ACTIVE:
            return rec["status"] if rec else "UNKNOWN"
        rec["missed_rounds"] += 1
        self.ant_engine.penalize_validator(vid, multiplier=0.6)
        if rec["missed_rounds"] >= self.max_missed_rounds:
            rec["status"] = STATUS_OFFLINE_JAILED
            rec["jailed_at"] = float(now_ts if now_ts is not None else time.time())
        return rec["status"]

    def evaluate_liveness(self, now_ts: Optional[float] = None) -> List[str]:
        """Drop stale/unresponsive active validators to OFFLINE_JAILED."""
        now = float(now_ts if now_ts is not None else time.time())
        jailed: List[str] = []
        for vid, rec in self.validators.items():
            if rec["status"] == STATUS_ACTIVE and (now - rec["last_heartbeat"]) > self.heartbeat_timeout_sec:
                rec["status"] = STATUS_OFFLINE_JAILED
                rec["jailed_at"] = now
                self.ant_engine.penalize_validator(vid, multiplier=0.25)
                jailed.append(vid)
        return jailed

    def record_vote_and_check_equivocation(
        self,
        validator_id: str,
        height: int,
        round_num: int,
        block_hash: str,
        ecdsa_sig: str,
        mldsa65_sig: str,
    ) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
        """
        Verify and record vote; detect & slash double-voting (equivocation)
        for conflicting block_hashes at the same (height, round).
        """
        from core.wallet import normalize_address
        vid = normalize_address(validator_id)
        rec = self.validators.get(vid)
        if not rec or rec["status"] != STATUS_ACTIVE:
            return False, "validator_not_active", None

        vote_msg = f"UNIVA_UHQC_VOTE|{self.chain_id}|{int(height)}|{int(round_num)}|{block_hash.lower()}"
        if not self.verify_validator_dual_sig(vid, "VOTE", vote_msg, ecdsa_sig, mldsa65_sig, require_active=True):
            return False, "invalid_vote_dual_signature", None

        key = (vid, int(height), int(round_num))
        existing = self._votes.get(key)
        if existing is not None:
            if existing["block_hash"] == block_hash.lower():
                return False, "duplicate_same_vote", None
            # Equivocation! Two conflicting votes signed by same validator at same (height, round)
            evidence = {
                "validator_id": vid,
                "height": int(height),
                "round": int(round_num),
                "vote_1_hash": existing["block_hash"],
                "vote_2_hash": block_hash.lower(),
                "vote_1_ecdsa_sig": existing["ecdsa_sig"],
                "vote_2_ecdsa_sig": ecdsa_sig,
                "vote_1_mldsa65_sig": existing["mldsa65_sig"],
                "vote_2_mldsa65_sig": mldsa65_sig,
                "detected_at": time.time(),
            }
            self.double_vote_evidence.append(evidence)
            rec["status"] = STATUS_SLASHED
            rec["weight"] = 0
            self.ant_engine.slash_validator(vid)
            return False, "double_vote_slashed", evidence

        self._votes[key] = {
            "block_hash": block_hash.lower(),
            "ecdsa_sig": ecdsa_sig,
            "mldsa65_sig": mldsa65_sig,
            "timestamp": time.time(),
        }
        rec["votes_cast"] += 1
        rec["missed_rounds"] = 0
        rec["last_heartbeat"] = time.time()
        return True, "accepted", None

    def apply_double_vote_evidence(self, evidence: Dict[str, Any]) -> Tuple[bool, str]:
        """Allow any peer to submit cryptographic double-vote proof to slash a validator."""
        from core.wallet import normalize_address
        vid = normalize_address(evidence.get("validator_id", ""))
        rec = self.validators.get(vid)
        if not rec:
            return False, "validator_not_found"
        h = int(evidence.get("height", -1))
        r = int(evidence.get("round", -1))
        h1 = str(evidence.get("vote_1_hash", "")).lower()
        h2 = str(evidence.get("vote_2_hash", "")).lower()
        if not h1 or not h2 or h1 == h2:
            return False, "not_conflicting_hashes"
        msg1 = f"UNIVA_UHQC_VOTE|{self.chain_id}|{h}|{r}|{h1}"
        msg2 = f"UNIVA_UHQC_VOTE|{self.chain_id}|{h}|{r}|{h2}"
        ok1 = QuantumShield.verify_hybrid(
            rec["ecdsa_pubkey"], rec["mldsa65_pubkey"], "VOTE", msg1,
            str(evidence.get("vote_1_ecdsa_sig", "")), str(evidence.get("vote_1_mldsa65_sig", ""))
        )
        ok2 = QuantumShield.verify_hybrid(
            rec["ecdsa_pubkey"], rec["mldsa65_pubkey"], "VOTE", msg2,
            str(evidence.get("vote_2_ecdsa_sig", "")), str(evidence.get("vote_2_mldsa65_sig", ""))
        )
        if not (ok1 and ok2):
            return False, "invalid_equivocation_signatures"
        if rec["status"] != STATUS_SLASHED:
            rec["status"] = STATUS_SLASHED
            rec["weight"] = 0
            self.ant_engine.slash_validator(vid)
            self.double_vote_evidence.append(dict(evidence))
        return True, "slashed_from_evidence"

    def request_rejoin(
        self,
        validator_id: str,
        current_height: int,
        current_tip_hash: str,
        ecdsa_sig: str,
        mldsa65_sig: str,
        now_ts: Optional[float] = None,
    ) -> Tuple[bool, str]:
        from core.wallet import normalize_address
        vid = normalize_address(validator_id)
        rec = self.validators.get(vid)
        if not rec:
            return False, "validator_not_found"
        if rec["status"] == STATUS_SLASHED:
            return False, "slashed_validator_cannot_self_rejoin"
        if rec["status"] == STATUS_REVOKED:
            return False, "revoked_validator_cannot_rejoin"
        if rec["status"] != STATUS_OFFLINE_JAILED:
            return False, f"rejoin_not_applicable:{rec['status']}"

        now = float(now_ts if now_ts is not None else time.time())
        if (now - rec["jailed_at"]) < self.rejoin_cooldown_sec:
            return False, "rejoin_cooldown_active"

        challenge = self.rejoin_challenge(self.chain_id, vid, current_height, current_tip_hash)
        if not QuantumShield.verify_hybrid(
            rec["ecdsa_pubkey"], rec["mldsa65_pubkey"], "VALIDATOR_REJOIN", challenge, ecdsa_sig, mldsa65_sig
        ):
            return False, "invalid_rejoin_dual_signature"

        rec["status"] = STATUS_ACTIVE
        rec["missed_rounds"] = 0
        rec["last_heartbeat"] = now
        self.ant_engine.ensure_validator(vid, initial=2.0)
        self.ant_engine.reinforce_validator(vid, delta=1.5, latency_ms=50.0)
        return True, "rejoined_active"
