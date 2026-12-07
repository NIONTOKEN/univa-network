"""
UNIVA Hybrid Quorum Consensus (UHQC) — Consensus Message Protocol
=================================================================
Typed, canonical JSON wire protocol secured with:
  - Hybrid dual signatures (ECDSA secp256k1 + NIST FIPS 204 ML-DSA-65)
  - Chain-ID domain separation & replay nonce window
"""

import json
import secrets
import threading
import time
from collections import OrderedDict
from typing import Any, Dict, Optional, Tuple

from core.uhqc.quantum_shield import QuantumShield

UHQC_PROTOCOL_VERSION = "UHQC/1.0"
UHQC_MSG_TYPES = (
    "UHQC_PROPOSAL",
    "UHQC_VOTE",
    "UHQC_FINALITY_QC",
    "UHQC_HEARTBEAT",
    "UHQC_EVIDENCE_DOUBLE_VOTE",
    "UHQC_VALIDATOR_JOIN",
    "UHQC_VALIDATOR_REJOIN",
)


class ConsensusMessageProtocol:
    """Canonical encoder, hybrid signer, and replay-safe verifier for UHQC wire messages."""

    def __init__(self, chain_id: int = 210001, max_drift_sec: float = 120.0, max_nonces: int = 10000) -> None:
        self.chain_id = int(chain_id)
        self.max_drift_sec = float(max_drift_sec)
        self.max_nonces = int(max_nonces)
        self._seen_nonces: "OrderedDict[str, float]" = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def canonical_body(msg: Dict[str, Any]) -> str:
        body = {
            "protocol": msg.get("protocol", UHQC_PROTOCOL_VERSION),
            "chain_id": int(msg.get("chain_id", 210001)),
            "msg_type": msg.get("msg_type"),
            "height": int(msg.get("height", 0)),
            "round": int(msg.get("round", 0)),
            "sender_id": str(msg.get("sender_id", "")).strip().lower(),
            "timestamp": round(float(msg.get("timestamp", 0.0)), 3),
            "nonce": str(msg.get("nonce", "")),
            "payload": msg.get("payload", {}),
        }
        return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    def create_signed_message(
        self,
        msg_type: str,
        sender_id: str,
        height: int,
        round_num: int,
        payload: Dict[str, Any],
        ecdsa_wallet: Any,
        mldsa65_seed_hex: str,
    ) -> Dict[str, Any]:
        if msg_type not in UHQC_MSG_TYPES:
            raise ValueError(f"Unsupported UHQC message type: {msg_type}")
        msg = {
            "protocol": UHQC_PROTOCOL_VERSION,
            "chain_id": self.chain_id,
            "msg_type": msg_type,
            "height": int(height),
            "round": int(round_num),
            "sender_id": sender_id.strip().lower(),
            "timestamp": round(time.time(), 3),
            "nonce": secrets.token_hex(12),
            "payload": payload,
        }
        canon = self.canonical_body(msg)
        sigs = QuantumShield.sign_hybrid(ecdsa_wallet, mldsa65_seed_hex, msg_type, canon)
        msg["ecdsa_sig"] = sigs["ecdsa_sig"]
        msg["mldsa65_sig"] = sigs["mldsa65_sig"]
        return msg

    def verify_message(
        self,
        msg: Dict[str, Any],
        validator_manager: Any,
        require_active: bool = True,
    ) -> Tuple[bool, str]:
        if not isinstance(msg, dict):
            return False, "malformed_message"
        if msg.get("protocol") != UHQC_PROTOCOL_VERSION:
            return False, "protocol_version_mismatch"
        if int(msg.get("chain_id", -1)) != self.chain_id:
            return False, "chain_id_mismatch"
        mtype = msg.get("msg_type")
        if mtype not in UHQC_MSG_TYPES:
            return False, "unknown_msg_type"

        ts = msg.get("timestamp")
        if not isinstance(ts, (int, float)) or abs(time.time() - float(ts)) > self.max_drift_sec:
            return False, "timestamp_drift_exceeded"
        nonce = str(msg.get("nonce") or "")
        if len(nonce) < 12:
            return False, "invalid_nonce"

        sender_id = str(msg.get("sender_id") or "").strip().lower()
        canon = self.canonical_body(msg)
        if not validator_manager.verify_validator_dual_sig(
            sender_id,
            mtype,
            canon,
            str(msg.get("ecdsa_sig") or ""),
            str(msg.get("mldsa65_sig") or ""),
            require_active=require_active,
        ):
            return False, "invalid_dual_validator_signature"

        rkey = f"{self.chain_id}:{sender_id}:{nonce}"
        with self._lock:
            if rkey in self._seen_nonces:
                return False, "replay_detected"
            self._seen_nonces[rkey] = float(ts)
            while len(self._seen_nonces) > self.max_nonces:
                self._seen_nonces.popitem(last=False)

        return True, "ok"
