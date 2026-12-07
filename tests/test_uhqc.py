"""
UNIVA Hybrid Quorum Consensus (UHQC) — Comprehensive End-to-End Automated Test Suite
Proves:
  1. Standardized NIST FIPS 204 (ML-DSA-65) & FIPS 203 (ML-KEM-768) + ECDSA Hybrid Shield
  2. Full Validator Lifecycle: Registration, Authorization, Identity Verification, Proposal,
     Independent Bee Validation, Vote Collection, >=2/3 Quorum, Finality & Fork Immutability
  3. Double-Vote Equivocation Blocking & Instant Slashing + Evidence Verification
  4. Validator Drop (Offline Jailing), Fault Bypass by Ant Colony, and Signed Rejoin
  5. Consensus Message Protocol Replay Protection & P2P Dispatch
  6. UHQC Live HTTP API, SVG Endpoints & Authorization Guards
  7. Full Legacy 5M PoA Genesis & Existing Chain Compatibility
"""

import asyncio
import hashlib
import os
import time
from fastapi.testclient import TestClient

from core.blockchain import Block, Blockchain, calculate_merkle_root
from core.config import MAX_SUPPLY
from core.wallet import UnivaWallet
from core.uhqc import (
    AntColonyEngine,
    BeeIntelligenceEngine,
    ConsensusMessageProtocol,
    FinalityEngine,
    QuantumShield,
    STATUS_ACTIVE,
    STATUS_OFFLINE_JAILED,
    STATUS_PENDING_AUTH,
    STATUS_SLASHED,
    ValidatorManager,
)
import core.network as net


def _make_validator_actor(chain_id: int = 210001):
    w = UnivaWallet()
    pq = QuantumShield.generate_pq_identity()
    challenge = ValidatorManager.registration_challenge(
        chain_id, w.address, w.public_key, pq["mldsa65_public_key"], pq["mlkem768_public_key"]
    )
    sigs = QuantumShield.sign_hybrid(w, pq["mldsa65_private_seed"], "VALIDATOR_REGISTER", challenge)
    return {
        "wallet": w,
        "id": w.address,
        "ecdsa_pubkey": w.public_key,
        "mldsa65_pubkey": pq["mldsa65_public_key"],
        "mldsa65_seed": pq["mldsa65_private_seed"],
        "mlkem768_pubkey": pq["mlkem768_public_key"],
        "mlkem768_seed": pq["mlkem768_private_seed"],
        "reg_ecdsa_sig": sigs["ecdsa_sig"],
        "reg_mldsa65_sig": sigs["mldsa65_sig"],
    }


def _setup_fund_chain(initial_holders: list):
    bc = Blockchain(auto_load_path=None, network="mainnet")
    bc.authority_pubkeys = set()
    bc.chain[0].transactions = [
        {"type": "genesis", "to": addr, "amount": amt, "timestamp": bc.chain[0].timestamp}
        for addr, amt in initial_holders
    ]
    bc.chain[0].merkle_root = calculate_merkle_root(bc.chain[0].transactions)
    bc.chain[0].hash = bc.chain[0].calculate_hash()
    return bc


def _register_and_authorize_4_validators(engine: FinalityEngine):
    actors = [_make_validator_actor(engine.chain_id) for _ in range(4)]
    for idx, a in enumerate(actors):
        ok, st = engine.validators.register_validator(
            a["id"], a["ecdsa_pubkey"], a["mldsa65_pubkey"], a["mlkem768_pubkey"],
            a["reg_ecdsa_sig"], a["reg_mldsa65_sig"], moniker=f"Val-{idx+1}"
        )
        assert ok and st == "pending_authorization"
        # Self-promotion / unauthenticated authorization MUST fail
        ok_unauth, _ = engine.validators.authorize_validator(a["id"], weight=1, authorized_by_admin=False)
        assert not ok_unauth
        ok_auth, st_auth = engine.validators.authorize_validator(a["id"], weight=1, authorized_by_admin=True)
        assert ok_auth and st_auth == "authorized"
    return actors


def test_quantum_shield_fips203_and_fips204():
    inv = QuantumShield.get_algorithm_inventory()
    assert "ML-DSA-65" in inv["signature_standard"]
    assert "ML-KEM-768" in inv["kem_standard"]
    assert inv["custom_crypto_used"] is False

    w = UnivaWallet()
    pq = QuantumShield.generate_pq_identity()
    msg = "UNIVA_UHQC_DOMAIN_BOUND_TEST_MSG"
    sigs = QuantumShield.sign_hybrid(w, pq["mldsa65_private_seed"], "CONSENSUS_TEST", msg)

    assert QuantumShield.verify_hybrid(
        w.public_key, pq["mldsa65_public_key"], "CONSENSUS_TEST", msg, sigs["ecdsa_sig"], sigs["mldsa65_sig"]
    )
    # Domain mismatch MUST fail
    assert not QuantumShield.verify_hybrid(
        w.public_key, pq["mldsa65_public_key"], "OTHER_DOMAIN", msg, sigs["ecdsa_sig"], sigs["mldsa65_sig"]
    )
    # Valid ECDSA + tampered ML-DSA-65 MUST fail (no classical-only bypass)
    bad_pq = "00" * 64 + sigs["mldsa65_sig"][128:]
    assert not QuantumShield.verify_hybrid(
        w.public_key, pq["mldsa65_public_key"], "CONSENSUS_TEST", msg, sigs["ecdsa_sig"], bad_pq
    )
    # Valid ML-DSA-65 + tampered ECDSA MUST fail
    bad_ecdsa = "ff" * 64
    assert not QuantumShield.verify_hybrid(
        w.public_key, pq["mldsa65_public_key"], "CONSENSUS_TEST", msg, bad_ecdsa, sigs["mldsa65_sig"]
    )

    # FIPS 203 ML-KEM-768 + AES-256-GCM P2P session test
    ct_hex, k_sender = QuantumShield.kem_encapsulate_session(pq["mlkem768_public_key"])
    k_recv = QuantumShield.kem_decapsulate_session(pq["mlkem768_private_seed"], ct_hex)
    assert k_sender == k_recv and len(k_sender) == 32

    env = QuantumShield.encrypt_p2p_envelope(k_sender, b"UHQC_PROPOSAL_PAYLOAD")
    assert QuantumShield.decrypt_p2p_envelope(k_recv, env["nonce"], env["ciphertext"]) == b"UHQC_PROPOSAL_PAYLOAD"


def test_uhqc_full_validator_lifecycle_and_finality():
    sender = UnivaWallet()
    recv = UnivaWallet()
    bc = _setup_fund_chain([(sender.address, 1000.0)])
    engine = FinalityEngine(chain_id=bc.chain_id)
    bc.uhqc_engine = engine

    # Registration spoofing guard
    fake = _make_validator_actor(bc.chain_id)
    other = _make_validator_actor(bc.chain_id)
    ok_spoof, reason_spoof = engine.validators.register_validator(
        other["id"], fake["ecdsa_pubkey"], fake["mldsa65_pubkey"], fake["mlkem768_pubkey"],
        fake["reg_ecdsa_sig"], fake["reg_mldsa65_sig"]
    )
    assert not ok_spoof and reason_spoof == "ecdsa_pubkey_address_mismatch"

    actors = _register_and_authorize_4_validators(engine)
    assert engine.validators.total_active_weight() == 4

    # Add valid signed user transaction
    from core.transaction import canonical_tx_message
    tx = {
        "type": "transfer", "from": sender.address, "to": recv.address,
        "amount": 42.5, "fee": 0.001, "nonce": 0, "public_key": sender.public_key,
    }
    canon = canonical_tx_message(tx)
    tx["tx_id"] = hashlib.sha256(canon.encode()).hexdigest()
    tx["signature"] = sender.sign(canon)
    assert bc.add_transaction(tx)

    # Identify Ant Colony deterministic proposer for height=1, round=0
    proposer_id = engine.get_expected_proposer(bc, 1, round_num=0)
    proposer = next(a for a in actors if a["id"] == proposer_id)
    non_proposer = next(a for a in actors if a["id"] != proposer_id)

    # Wrong proposer MUST be rejected
    ok_wrong, reason_wrong, _ = engine.propose_block(
        bc, non_proposer["id"], non_proposer["wallet"], non_proposer["mldsa65_seed"], round_num=0
    )
    assert not ok_wrong and "unexpected_proposer" in reason_wrong

    # Right proposer creates proposal
    ok_prop, _, prop = engine.propose_block(
        bc, proposer["id"], proposer["wallet"], proposer["mldsa65_seed"], round_num=0
    )
    assert ok_prop and prop is not None
    bhash = prop["block"].hash

    # Independent Bee Scouting & Voting: 2 of 4 votes (< 2/3) MUST NOT reach quorum
    for v in actors[:2]:
        ok_v, st_v, _ = engine.validate_and_vote(bc, 1, 0, bhash, v["id"], v["wallet"], v["mldsa65_seed"])
        assert ok_v and st_v == "voted"
    ok_fin_low, reason_low, _ = engine.try_finalize(bc, 1, 0, bhash)
    assert not ok_fin_low and "quorum_not_reached" in reason_low

    # 3rd vote reaches 3/4 (75% >= 66.7%) -> Finality QC created & block committed
    v3 = actors[2]
    ok_v3, _, _ = engine.validate_and_vote(bc, 1, 0, bhash, v3["id"], v3["wallet"], v3["mldsa65_seed"])
    assert ok_v3
    ok_fin, st_fin, qc = engine.try_finalize(bc, 1, 0, bhash)
    assert ok_fin and st_fin == "finalized" and qc is not None
    assert engine.finalized_height == 1
    assert bc.height == 1
    assert bc.get_balance(recv.address) == 42.5
    assert engine.verify_quorum_certificate(qc) == (True, "valid_qc")

    # Fork attempting to revert finalized height=1 MUST be rejected by replace_chain
    alt_blk = Block(
        index=1, transactions=[bc.chain[1].transactions[0]], previous_hash=bc.chain[0].hash,
        timestamp=bc.chain[1].timestamp + 1, miner_address=actors[0]["id"], reward=0.0
    )
    alt_blk.mine(1)
    assert not bc.replace_chain([bc.chain[0].to_dict(), alt_blk.to_dict()])


def test_uhqc_bee_scout_blocks_invalid_proposal():
    sender = UnivaWallet()
    recv = UnivaWallet()
    bc = _setup_fund_chain([(sender.address, 50.0)])
    engine = FinalityEngine(chain_id=bc.chain_id)
    bc.uhqc_engine = engine
    actors = _register_and_authorize_4_validators(engine)

    # Craft forged/overdraft block (tries to spend 999 UNIVA when balance is 50)
    bad_tx = {
        "type": "transfer", "from": sender.address, "to": recv.address,
        "amount": 999.0, "fee": 0.001, "nonce": 0, "public_key": sender.public_key,
        "tx_id": "aa" * 32, "signature": "bb" * 64,
    }
    bad_blk = Block(
        index=1,
        transactions=[{"type": "coinbase", "from": "network_mint", "to": actors[0]["id"], "amount": 0.001, "subsidy": 0.0}, bad_tx],
        previous_hash=bc.chain[0].hash,
        timestamp=time.time(),
        miner_address=actors[0]["id"],
        reward=0.0,
    )
    bad_blk.mine(1)
    key = (1, 0, bad_blk.hash.lower())
    engine.proposals[key] = {"block": bad_blk, "block_dict": bad_blk.to_dict(), "proposer_id": actors[0]["id"], "created_at": time.time()}

    ok_v, reason_v, _ = engine.validate_and_vote(bc, 1, 0, bad_blk.hash, actors[1]["id"], actors[1]["wallet"], actors[1]["mldsa65_seed"])
    assert not ok_v and "proposal_rejected_by_bee_scout" in reason_v


def test_uhqc_double_vote_slashing_and_evidence():
    engine = FinalityEngine(chain_id=210001)
    actors = _register_and_authorize_4_validators(engine)
    v = actors[1]

    hash_a = "11" * 32
    hash_b = "22" * 32

    msg_a = f"UNIVA_UHQC_VOTE|210001|5|0|{hash_a}"
    sig_a = QuantumShield.sign_hybrid(v["wallet"], v["mldsa65_seed"], "VOTE", msg_a)
    ok1, r1, ev1 = engine.validators.record_vote_and_check_equivocation(
        v["id"], 5, 0, hash_a, sig_a["ecdsa_sig"], sig_a["mldsa65_sig"]
    )
    assert ok1 and r1 == "accepted" and ev1 is None

    # Idempotent repeat of exact same vote does NOT slash and does NOT double-count
    ok_dup, r_dup, _ = engine.validators.record_vote_and_check_equivocation(
        v["id"], 5, 0, hash_a, sig_a["ecdsa_sig"], sig_a["mldsa65_sig"]
    )
    assert not ok_dup and r_dup == "duplicate_same_vote"
    assert engine.validators.is_active(v["id"])

    # Conflicting vote at same (height=5, round=0) -> Instant SLASHED + DoubleVoteEvidence
    msg_b = f"UNIVA_UHQC_VOTE|210001|5|0|{hash_b}"
    sig_b = QuantumShield.sign_hybrid(v["wallet"], v["mldsa65_seed"], "VOTE", msg_b)
    ok2, r2, ev2 = engine.validators.record_vote_and_check_equivocation(
        v["id"], 5, 0, hash_b, sig_b["ecdsa_sig"], sig_b["mldsa65_sig"]
    )
    assert not ok2 and r2 == "double_vote_slashed" and ev2 is not None
    assert engine.validators.validators[v["id"]]["status"] == STATUS_SLASHED
    assert engine.validators.validators[v["id"]]["weight"] == 0
    assert engine.ant.get_pheromone(v["id"]) == 0.0

    # Slashed validator CANNOT self-rejoin
    rc = ValidatorManager.rejoin_challenge(210001, v["id"], 5, hash_a)
    rsig = QuantumShield.sign_hybrid(v["wallet"], v["mldsa65_seed"], "VALIDATOR_REJOIN", rc)
    ok_rejoin, r_rejoin = engine.validators.request_rejoin(v["id"], 5, hash_a, rsig["ecdsa_sig"], rsig["mldsa65_sig"])
    assert not ok_rejoin and r_rejoin == "slashed_validator_cannot_self_rejoin"


def test_uhqc_validator_drop_bypass_and_rejoin():
    sender = UnivaWallet()
    recv = UnivaWallet()
    bc = _setup_fund_chain([(sender.address, 500.0)])
    vm = ValidatorManager(chain_id=bc.chain_id, max_missed_rounds=3, heartbeat_timeout_sec=5.0, rejoin_cooldown_sec=0.1)
    engine = FinalityEngine(chain_id=bc.chain_id, ant_engine=vm.ant_engine, validator_manager=vm)
    bc.uhqc_engine = engine
    actors = _register_and_authorize_4_validators(engine)

    # Drop actor[3] via 3 missed rounds -> OFFLINE_JAILED
    dropped = actors[3]
    for _ in range(3):
        st = engine.validators.mark_missed_round(dropped["id"], now_ts=100.0)
    assert st == STATUS_OFFLINE_JAILED
    assert engine.validators.total_active_weight() == 3

    # Add tx and finalize with remaining 3 active validators (fault bypass!)
    from core.transaction import canonical_tx_message
    tx = {"type": "transfer", "from": sender.address, "to": recv.address, "amount": 10.0, "fee": 0.001, "nonce": 0, "public_key": sender.public_key}
    canon = canonical_tx_message(tx)
    tx["tx_id"] = hashlib.sha256(canon.encode()).hexdigest()
    tx["signature"] = sender.sign(canon)
    assert bc.add_transaction(tx)

    pid = engine.get_expected_proposer(bc, 1, 0)
    assert pid != dropped["id"]
    prop_actor = next(a for a in actors if a["id"] == pid)
    ok_p, _, prop = engine.propose_block(bc, prop_actor["id"], prop_actor["wallet"], prop_actor["mldsa65_seed"], 0)
    assert ok_p
    for v in actors[:3]:
        assert engine.validate_and_vote(bc, 1, 0, prop["block"].hash, v["id"], v["wallet"], v["mldsa65_seed"])[0]
    ok_f, _, _ = engine.try_finalize(bc, 1, 0, prop["block"].hash)
    assert ok_f and bc.height == 1

    # Rejoin cooldown enforcement + signed rejoin success
    rc = ValidatorManager.rejoin_challenge(bc.chain_id, dropped["id"], bc.height, bc.last_block.hash)
    rsig = QuantumShield.sign_hybrid(dropped["wallet"], dropped["mldsa65_seed"], "VALIDATOR_REJOIN", rc)
    ok_early, reason_early = engine.validators.request_rejoin(
        dropped["id"], bc.height, bc.last_block.hash, rsig["ecdsa_sig"], rsig["mldsa65_sig"], now_ts=100.02
    )
    assert not ok_early and reason_early == "rejoin_cooldown_active"

    ok_rj, reason_rj = engine.validators.request_rejoin(
        dropped["id"], bc.height, bc.last_block.hash, rsig["ecdsa_sig"], rsig["mldsa65_sig"], now_ts=100.5
    )
    assert ok_rj and reason_rj == "rejoined_active"
    assert engine.validators.validators[dropped["id"]]["status"] == STATUS_ACTIVE
    assert engine.validators.total_active_weight() == 4


def test_uhqc_consensus_protocol_replay_and_p2p_dispatch():
    from core import p2p
    bc = _setup_fund_chain([])
    engine = FinalityEngine(chain_id=bc.chain_id)
    bc.uhqc_engine = engine
    actors = _register_and_authorize_4_validators(engine)
    v = actors[0]

    msg = engine.protocol.create_signed_message(
        "UHQC_HEARTBEAT", v["id"], 10, 0, {"tip": "00" * 32}, v["wallet"], v["mldsa65_seed"]
    )
    assert engine.protocol.verify_message(msg, engine.validators) == (True, "ok")
    # Replay of exact same message MUST fail
    assert engine.protocol.verify_message(msg, engine.validators) == (False, "replay_detected")

    # Forward through P2P handler
    msg2 = engine.protocol.create_signed_message(
        "UHQC_HEARTBEAT", v["id"], 11, 0, {"tip": "00" * 32}, v["wallet"], v["mldsa65_seed"]
    )
    orig_ref = p2p._blockchain_ref
    p2p._blockchain_ref = bc
    try:
        asyncio.run(p2p.handle_uhqc_message(None, "127.0.0.1:5051", {"uhqc_msg": msg2}))
    finally:
        p2p._blockchain_ref = orig_ref


def test_uhqc_api_and_svg_endpoints():
    orig_uhqc = net.uhqc_engine
    orig_bc = net.blockchain
    try:
        bc = _setup_fund_chain([])
        engine = FinalityEngine(chain_id=bc.chain_id)
        bc.uhqc_engine = engine
        net.blockchain = bc
        net.uhqc_engine = engine
        client = TestClient(net.app)

        a = _make_validator_actor(bc.chain_id)
        r_reg = client.post("/api/v1/uhqc/validators/register", json={
            "validator_id": a["id"],
            "ecdsa_pubkey": a["ecdsa_pubkey"],
            "mldsa65_pubkey": a["mldsa65_pubkey"],
            "mlkem768_pubkey": a["mlkem768_pubkey"],
            "ecdsa_sig": a["reg_ecdsa_sig"],
            "mldsa65_sig": a["reg_mldsa65_sig"],
            "moniker": "TestNode-1",
        })
        assert r_reg.status_code == 200 and r_reg.json()["state"] == "pending_authorization"

        # Unauthenticated proxied authorization MUST return 403
        r_unauth = client.post(
            "/api/v1/uhqc/validators/authorize",
            json={"validator_id": a["id"], "weight": 2},
            headers={"x-forwarded-for": "1.2.3.4"},
        )
        assert r_unauth.status_code == 403

        # Unauthenticated non-loopback testclient call MUST also return 403
        r_no_tok = client.post("/api/v1/uhqc/validators/authorize", json={"validator_id": a["id"], "weight": 2})
        assert r_no_tok.status_code == 403

        # Valid HMAC Master Admin session token succeeds
        admin_tok = net._sign_master_session(net._resolve_default_miner_address(), time.time())
        r_auth = client.post(
            "/api/v1/uhqc/validators/authorize",
            json={"validator_id": a["id"], "weight": 2},
            headers={"X-Univa-Session": admin_tok},
        )
        assert r_auth.status_code == 200 and r_auth.json()["state"] == "authorized"

        r_st = client.get("/api/v1/uhqc/status")
        assert r_st.status_code == 200 and r_st.json()["validator_counts"]["active"] == 1
        assert client.get("/api/v1/uhqc/validators").status_code == 200
        assert client.get("/api/v1/uhqc/finality").status_code == 200

        for diag in ("bee", "ant", "quantum", "architecture"):
            rs = client.get(f"/api/v1/uhqc/svg/{diag}")
            assert rs.status_code == 200 and "<svg" in rs.text
    finally:
        net.uhqc_engine = orig_uhqc
        net.blockchain = orig_bc


def test_uhqc_preserves_5m_genesis_and_existing_chain():
    chain_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "univa_chain.json")
    bc = Blockchain(auto_load_path=chain_path if os.path.exists(chain_path) else None, network="mainnet")
    bc.uhqc_engine = FinalityEngine(chain_id=bc.chain_id)
    assert abs(bc.total_mined - MAX_SUPPLY) < 1e-6
    assert bc.is_chain_valid() is True
