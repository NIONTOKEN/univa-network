"""UNIVA v5.0 — 5,000,000 Fixed Supply PoA & Security Test Suite."""
import os
import sys
from pathlib import Path
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import MAX_SUPPLY, INITIAL_REWARD, CONSENSUS_MODE, load_genesis_manifest
from core.blockchain import Blockchain, Block
from core.wallet import UnivaWallet, encrypt_wallet_dict, decrypt_wallet_dict
from core.trc20 import TRC20Gateway, MultiChainAddress
import core.network as net


def test_v5_fixed_5m_genesis_allocations():
    bc = Blockchain(auto_load_path=None, network="mainnet")
    assert bc.height == 0
    assert MAX_SUPPLY == 5_000_000.0
    assert INITIAL_REWARD == 0.0
    assert "PoA" in CONSENSUS_MODE
    assert bc.get_current_reward(1) == 0.0

    allocs = load_genesis_manifest()["allocations"]
    total = sum(bc.get_balance(a["address"]) for a in allocs)
    assert total == 5_000_000.0
    assert bc.is_chain_valid()


def test_v5_vesting_6m_cliff_and_2m_steps():
    from core.config import VESTING_CLIFF_SECONDS, VESTING_STEP_SECONDS
    from core.blockchain import calculate_merkle_root
    bc = Blockchain(auto_load_path=None, network="mainnet")
    founder = UnivaWallet()
    recv = UnivaWallet()
    g_ts = 1_700_000_000.0
    bc.chain[0].timestamp = g_ts
    bc.chain[0].transactions = [{
        "type": "genesis",
        "id": "founder",
        "label": "Kurucu (%15)",
        "to": founder.address,
        "amount": 750_000.0,
        "vested": True,
        "timestamp": g_ts,
    }]
    bc.chain[0].merkle_root = calculate_merkle_root(bc.chain[0].transactions)
    bc.chain[0].hash = bc.chain[0].calculate_hash()

    # Day 0..179: 100% locked
    v0 = bc.get_vesting_info(founder.address, at_timestamp=g_ts + 100)
    assert v0["locked_amount"] == 750_000.0
    tx = bc.create_transaction(founder, recv.address, 1000.0, fee=0.0)
    assert bc.verify_transaction(tx, block_timestamp=g_ts + 100) is False

    # Day 180 (6 months): 1/6 unlocked (125,000 UNIVA)
    t_cliff = g_ts + VESTING_CLIFF_SECONDS
    v1 = bc.get_vesting_info(founder.address, at_timestamp=t_cliff)
    assert v1["tranches_unlocked"] == 1
    assert v1["unlocked_amount"] == 125_000.0
    assert bc.verify_transaction(tx, block_timestamp=t_cliff) is True

    # Trying to spend > 125,000 at month 6 fails
    tx_too_much = bc.create_transaction(founder, recv.address, 200_000.0, fee=0.0)
    assert bc.verify_transaction(tx_too_much, block_timestamp=t_cliff) is False

    # After 5 more 2-month steps (180 + 5*60 = 480 days): 6/6 (750,000) unlocked
    v6 = bc.get_vesting_info(founder.address, at_timestamp=t_cliff + 5 * VESTING_STEP_SECONDS)
    assert v6["tranches_unlocked"] == 6
    assert v6["locked_amount"] == 0.0


def test_v5_poa_sealing_and_zero_inflation(tmp_path):
    bc = Blockchain(auto_load_path=None, network="mainnet")
    auth = UnivaWallet()
    fatih = UnivaWallet()
    recipient = UnivaWallet()

    # Inject controlled test genesis for Fatih -> recipient transfer + PoA authority
    bc.authority_wallet = auth
    bc.authority_pubkeys = {auth.public_key}
    bc.chain[0].transactions = [{
        "type": "genesis",
        "label": "Fatih Kaya",
        "to": fatih.address,
        "amount": 1_500_000.0,
        "timestamp": bc.chain[0].timestamp,
    }]
    bc.chain[0].merkle_root = bc.chain[0].calculate_hash()  # recompute merkle+hash cleanly
    from core.blockchain import calculate_merkle_root
    bc.chain[0].merkle_root = calculate_merkle_root(bc.chain[0].transactions)
    bc.chain[0].hash = bc.chain[0].calculate_hash()

    tx = bc.create_transaction(fatih, recipient.address, 250_000.0, fee=0.0)
    assert bc.add_transaction(tx)
    blk = bc.mine_pending_transactions(auth.address)
    assert blk is not None
    assert blk.index == 1
    assert blk.reward == 0.0
    assert blk.authority_pubkey == auth.public_key
    assert bc.get_balance(fatih.address) == 1_250_000.0
    assert bc.get_balance(recipient.address) == 250_000.0
    assert bc.is_chain_valid()

    # Reject any block that tries to mint coins (reward > 0)
    bad_blk = Block(
        index=2,
        transactions=[{"type": "coinbase", "from": "network_mint", "to": auth.address, "amount": 100.0, "subsidy": 100.0, "fees": 0.0}],
        previous_hash=bc.last_block.hash,
        timestamp=bc.last_block.timestamp + 10,
        difficulty=1,
        miner_address=auth.address,
        reward=100.0,
    )
    bad_blk.mine(1)
    bad_blk.sign_authority(auth)
    assert bc.accept_block(bad_blk.to_dict()) is False


def test_v5_p0_security_hardening(tmp_path):
    # 1. Encrypted wallet round-trip (no plaintext key needed)
    w = UnivaWallet()
    enc_path = tmp_path / "fatih.enc.json"
    w.save_encrypted(str(enc_path), "StrongPassphrase123!")
    raw = enc_path.read_text(encoding="utf-8")
    assert w.private_key not in raw
    restored = UnivaWallet.load_encrypted(str(enc_path), "StrongPassphrase123!")
    assert restored.address == w.address

    # 2. Disabled unverified cross-chain crediting & withdrawals
    gw = TRC20Gateway(state_path=str(tmp_path / "trc20.json"))
    assert gw.verify_and_credit_tx("0" * 64, w.address)["success"] is False
    assert gw.verify_multichain_tx("0x" + "1" * 64, "ETH", w.address)["success"] is False
    assert gw.request_withdrawal(w.address, "T9yD14Nj9j7xAB4dbGeiX9h8unkKHxuWwb", 10.0)["success"] is False
    assert MultiChainAddress.sol_address_from_seed(w.evm_address) == ""

    # 3. API rejects server-side wallet creation & private keys on /tx
    client = TestClient(net.app)
    assert client.post("/api/v1/wallet/create", json={}).status_code == 403
    assert client.post("/tx", json={"private_key": w.private_key, "to": w.address, "amount": 1.0}).status_code == 400


def test_v5_evm_rpc_metamask_compatible():
    client = TestClient(net.app)
    r_chain = client.post("/rpc", json={"jsonrpc": "2.0", "id": 1, "method": "eth_chainId", "params": []})
    assert r_chain.status_code == 200
    assert r_chain.json()["result"] == hex(210001)

    r_block = client.post("/rpc", json={"jsonrpc": "2.0", "id": 2, "method": "eth_blockNumber", "params": []})
    assert r_block.status_code == 200
    assert r_block.json()["result"].startswith("0x")

    r_stats = client.get("/stats")
    assert r_stats.status_code == 200
    assert r_stats.json()["max_supply"] == 5_000_000.0


def test_v5_eth_presale_strict_verification(tmp_path, monkeypatch):
    from core.presale import EthPresaleManager
    mgr = EthPresaleManager(state_path=str(tmp_path / "presale.json"))
    recv = UnivaWallet()
    tx_hash = "0x" + "a" * 64

    # 1. Wrong recipient address -> rejected
    monkeypatch.setattr(
        EthPresaleManager,
        "_rpc_call",
        staticmethod(lambda m, p: {"to": "0x" + "9" * 40, "value": hex(int(1e18))} if m == "eth_getTransactionByHash" else None),
    )
    assert mgr.verify_and_claim(tx_hash, recv.address)["success"] is False

    # 2. Failed receipt (status != 0x1) -> rejected
    def fake_rpc_failed(m, p):
        if m == "eth_getTransactionByHash":
            return {"from": "0x" + "1" * 40, "to": mgr.eth_address, "value": hex(int(1e18))}
        if m == "eth_getTransactionReceipt":
            return {"status": "0x0", "blockNumber": hex(100)}
        return hex(110)

    monkeypatch.setattr(EthPresaleManager, "_rpc_call", staticmethod(fake_rpc_failed))
    assert mgr.verify_and_claim(tx_hash, recv.address)["success"] is False

    # 3. Valid tx, status 0x1, >= 3 confirmations -> accepted, replay rejected
    def fake_rpc_ok(m, p):
        if m == "eth_getTransactionByHash":
            return {"from": "0x" + "1" * 40, "to": mgr.eth_address, "value": hex(int(0.5e18))}
        if m == "eth_getTransactionReceipt":
            return {"status": "0x1", "blockNumber": hex(100)}
        if m == "eth_blockNumber":
            return hex(105)
        return None

    monkeypatch.setattr(EthPresaleManager, "_rpc_call", staticmethod(fake_rpc_ok))
    res = mgr.verify_and_claim(tx_hash, recv.address)
    assert res["success"] is True
    assert res["claim"]["univa_amount"] == 5000.0
    assert mgr.verify_and_claim(tx_hash, recv.address)["success"] is False


def test_v5_tg_game_engine_and_hmac(tmp_path):
    import hashlib
    import hmac
    import json
    import urllib.parse
    from core.game import UnivaGameEngine, verify_telegram_init_data

    bot_token = "123456:TEST_TOKEN"
    user_json = json.dumps({"id": 998877, "first_name": "Fatih"})
    data_check = f"auth_date=1764720000\nuser={user_json}"
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    sig = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    init_data = urllib.parse.urlencode({"auth_date": "1764720000", "user": user_json, "hash": sig})

    parsed = verify_telegram_init_data(init_data, bot_token)
    assert parsed is not None and parsed["id"] == 998877
    assert verify_telegram_init_data(init_data + "tamper", bot_token) is None

    eng = UnivaGameEngine(state_path=str(tmp_path / "game.json"))
    t_res = eng.complete_task("998877", "join_telegram", "Fatih")
    assert t_res["success"] is True and t_res["earned_points"] == 250
    for _ in range(3):
        eng.state["players"]["998877"]["last_play_ts"] = 0
        p_res = eng.play_round("998877", 100, "Fatih")
        assert p_res["success"] is True

    # 250 + 300 = 550 points -> 1.1 UNIVA claimable
    recv = UnivaWallet()
    c_res = eng.claim_univa("998877", recv.address)
    assert c_res["success"] is True
    assert c_res["payout_univa"] == 1.1


def test_v5_evm_rlp_send_raw_transaction():
    from eth_account import Account
    from core.blockchain import calculate_merkle_root

    orig_bc = net.blockchain
    try:
        bc = Blockchain(auto_load_path=None, network="mainnet")
        bc.authority_pubkeys = set()
        sender = Account.create()
        recv = Account.create()
        bc.chain[0].transactions = [{
            "type": "genesis",
            "to": sender.address.lower(),
            "amount": 500.0,
            "timestamp": bc.chain[0].timestamp,
        }]
        bc.chain[0].merkle_root = calculate_merkle_root(bc.chain[0].transactions)
        bc.chain[0].hash = bc.chain[0].calculate_hash()
        net.blockchain = bc

        signed = sender.sign_transaction({
            "to": recv.address,
            "value": int(25 * 10**18),
            "gas": 21000,
            "maxFeePerGas": 10**9,
            "maxPriorityFeePerGas": 10**9,
            "nonce": 0,
            "chainId": 210001,
        })
        client = TestClient(net.app)
        raw_hex = signed.raw_transaction.hex()
        if not raw_hex.startswith("0x"):
            raw_hex = "0x" + raw_hex
        resp = client.post("/rpc", json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "eth_sendRawTransaction",
            "params": [raw_hex],
        })
        assert resp.status_code == 200
        body = resp.json()
        assert body.get("result", "").startswith("0x")
        assert len(bc.pending_transactions) == 1

        blk = bc.mine_pending_transactions(bc.chain[0].miner_address)
        assert blk is not None
        assert bc.get_balance(recv.address) == 25.0
        assert bc.is_chain_valid()

        r_tok = client.get("/api/v1/tokenomics/live")
        assert r_tok.status_code == 200
        tok_data = r_tok.json()
        assert tok_data["node_online"] is True
        assert tok_data["total_supply"] == 5_000_000.0
        assert len(tok_data["categories"]) in (3, 9)
    finally:
        net.blockchain = orig_bc


def test_v5_pure_sha256_signing_and_legacy_compat():
    import hashlib
    import ecdsa
    w = UnivaWallet()
    msg = "UNIVA_PURE_SHA256_TEST"
    sig_sha256 = w.sign(msg)
    assert UnivaWallet.verify_signature(w.public_key, msg, sig_sha256)

    # Ensure pure SHA-256 digest verifies directly without SHA-1
    sk = ecdsa.SigningKey.from_string(bytes.fromhex(w.private_key), curve=ecdsa.SECP256k1)
    vk = sk.get_verifying_key()
    assert vk.verify_digest(bytes.fromhex(sig_sha256), hashlib.sha256(msg.encode()).digest())

    # Legacy SHA-1(SHA-256) signature still verifies for historical blocks
    legacy_sig = sk.sign_deterministic(hashlib.sha256(msg.encode()).digest()).hex()
    assert UnivaWallet.verify_signature(w.public_key, msg, legacy_sig)


def test_v5_post_quantum_wots_hybrid_shield():
    import hashlib
    from core.wallet import UnivaPQShield
    from core.transaction import canonical_tx_message, verify_transaction

    sender = UnivaWallet()
    recv = UnivaWallet()
    tx = {
        "type": "transfer",
        "from": sender.address,
        "to": recv.address,
        "amount": 10.0,
        "fee": 0.001,
        "nonce": 0,
        "public_key": sender.public_key,
    }
    canon = canonical_tx_message(tx)
    tx["tx_id"] = hashlib.sha256(canon.encode("utf-8")).hexdigest()
    tx["signature"] = sender.sign(canon)

    pq_sig_bundle = UnivaPQShield.sign(sender.private_key, canon, index=0)
    tx["pq_public_key"] = pq_sig_bundle["pq_public_key"]
    tx["pq_signature"] = pq_sig_bundle["pq_signature"]
    assert verify_transaction(tx) is True

    # Tampered PQ signature MUST be rejected
    tampered = dict(tx)
    tampered["pq_signature"] = ("00" * 64) + tx["pq_signature"][128:]
    assert verify_transaction(tampered) is False

    # Wrong PQ public key MUST be rejected
    other = UnivaWallet()
    wrong_pk = dict(tx)
    wrong_pk["pq_public_key"] = UnivaPQShield.derive_keypair(other.private_key, index=0)["pq_public_key"]
    assert verify_transaction(wrong_pk) is False


def test_v5_security_headers_and_admin_auth():
    client = TestClient(net.app)
    r = client.get("/stats")
    assert r.status_code == 200
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert "default-src" in (r.headers.get("content-security-policy") or "")
    assert r.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

    # Proxied unauthenticated admin call must be rejected with 403
    r_unauth = client.post(
        "/api/v1/miner/daemon",
        json={"enabled": False},
        headers={"x-forwarded-for": "8.8.8.8"},
    )
    assert r_unauth.status_code == 403


def test_v5_stats_after_new_block_cache_hit():
    import hashlib
    from core.transaction import canonical_tx_message
    from core.blockchain import calculate_merkle_root
    orig_bc = net.blockchain
    try:
        bc = Blockchain(auto_load_path=None, network="mainnet")
        bc.authority_pubkeys = set()
        sender = UnivaWallet()
        recv = UnivaWallet()
        bc.chain[0].transactions = [{
            "type": "genesis", "to": sender.address, "amount": 100.0, "timestamp": bc.chain[0].timestamp
        }]
        bc.chain[0].merkle_root = calculate_merkle_root(bc.chain[0].transactions)
        bc.chain[0].hash = bc.chain[0].calculate_hash()
        net.blockchain = bc
        client = TestClient(net.app)
        assert client.get("/stats").status_code == 200
        tx = {"type": "transfer", "from": sender.address, "to": recv.address, "amount": 5.0, "fee": 0.001, "nonce": 0, "public_key": sender.public_key}
        canon = canonical_tx_message(tx)
        tx["tx_id"] = hashlib.sha256(canon.encode("utf-8")).hexdigest()
        tx["signature"] = sender.sign(canon)
        assert bc.add_transaction(tx)
        # Seal a new block and verify cached tip validation calls calculate_hash() cleanly
        blk = bc.mine_pending_transactions(bc.chain[0].miner_address)
        assert blk is not None
        r2 = client.get("/stats")
        assert r2.status_code == 200
        assert r2.json()["height"] == 1
        assert r2.json()["chain_valid"] is True
    finally:
        net.blockchain = orig_bc
