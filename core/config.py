"""UNIVA Sovereign Layer-1 Protocol Configuration & Mainnet/Testnet Separation (v5.0 PoA).

Immutable Protocol Parameters:
  - Project Name       : UNIVA
  - Consensus          : Proof of Authority (ECDSA-Signed Blocks + BIP-113 MTP)
  - Target Block Time  : 60 seconds
  - Max Supply         : 5,000,000 UNIVA (100% minted at Genesis #0, zero inflation)
  - Block Reward       : 0 UNIVA (no mining, no staking)
  - Native Address Len : 30 characters (Base31)
"""
import json
import os
from typing import Dict, Any, List, Optional

# ─── IMMUTABLE PROTOCOL CONSTANTS ────────────────────────────────────────────
PROJECT_NAME = "UNIVA"
TICKER = "UNIVA"
PROTOCOL_VERSION = "5.0.0"
MIN_PEER_PROTOCOL_VERSION = "5.0.0"
CONSENSUS_MODE = "PoA (ECDSA Authority)"

MAX_SUPPLY = 5_000_000.0
INITIAL_REWARD = 0.0
TARGET_BLOCK_TIME = 60          # seconds
HALVING_INTERVAL = 0            # no halving / zero inflation
DIFFICULTY_ADJUST = 60          # legacy compatibility
INITIAL_DIFF = 1
NATIVE_ADDRESS_LENGTH = 30

# Canonical Mainnet Genesis (5,000,000 UNIVA fixed supply split into 9 transparent allocations)
MAINNET_GENESIS_MESSAGE = "UNIVA Network v5.0 — 5,000,000 Fixed Supply Genesis (9 Transparent Ecosystem Vaults)"
MAINNET_GENESIS_TIME = 1764720000.0
MAINNET_GENESIS_MINER = "univa0000000000univa"

# On-chain Vesting Schedule for Founder & Team:
# 6 months (180 days) full cliff lock, then 6 equal tranches every 2 months (60 days)
VESTING_CLIFF_SECONDS = 180 * 86400
VESTING_STEP_SECONDS = 60 * 86400
VESTING_TOTAL_STEPS = 6

DEFAULT_GENESIS_ALLOCATIONS: List[Dict[str, Any]] = [
    {"id": "presale",    "label": "On Satis (%20)",                  "address": "univapresale000000000000000002", "amount": 1_000_000.0, "vested": False},
    {"id": "liquidity",  "label": "Likidite Havuzu (%20)",           "address": "univaliquidity0000000000000003", "amount": 1_000_000.0, "vested": False},
    {"id": "foundation", "label": "Vakif & Acil Durum Rezervi (%18)","address": "univafoundation000000000000004", "amount":   900_000.0, "vested": False},
    {"id": "founder",    "label": "Kurucu (%15)",                    "address": "univafounder000000000000000005", "amount":   750_000.0, "vested": True},
    {"id": "exchange",   "label": "Borsa & Listeleme (%10)",         "address": "univaexchange00000000000000006", "amount":   500_000.0, "vested": False},
    {"id": "team",       "label": "Ekip & Takimlar (%10)",           "address": "univateam000000000000000000007", "amount":   500_000.0, "vested": True},
    {"id": "airdrop",    "label": "Airdrop (%3)",                    "address": "univaairdrop000000000000000008", "amount":   150_000.0, "vested": False},
    {"id": "tg_game",    "label": "TG Mini App Oyunu (%2)",          "address": "univatggame0000000000000000009", "amount":   100_000.0, "vested": False},
    {"id": "marketing",  "label": "Reklam & Pazarlama (%2)",         "address": "univamarketing000000000000000a", "amount":   100_000.0, "vested": False},
]

# Isolated Testnet Genesis (distinct hash guarantees zero cross-network P2P contamination)
TESTNET_GENESIS_MESSAGE = "UNIVA Testnet Genesis: Isolated Sandbox Network (5,000,000 Test Supply)."
TESTNET_GENESIS_TIME = 1764720001.0
TESTNET_GENESIS_MINER = "tuniva222222222222222222tuniva"


def load_genesis_manifest(base_dir: Optional[str] = None) -> Dict[str, Any]:
    """Load public genesis addresses & authority public keys (never contains private keys)."""
    root = base_dir or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    manifest_path = os.path.join(root, "univa_genesis_manifest.json")
    if os.path.exists(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            allocs = data.get("allocations", [])
            if len(allocs) in (3, 9) and abs(sum(float(a.get("amount", 0.0)) for a in allocs) - MAX_SUPPLY) < 1e-6:
                return data
        except Exception:
            pass
    return {
        "total_supply": MAX_SUPPLY,
        "allocations": list(DEFAULT_GENESIS_ALLOCATIONS),
        "authority_pubkeys": [],
    }

NETWORK_PROFILES: Dict[str, Dict[str, Any]] = {
    "mainnet": {
        "network_id": "mainnet",
        "network_name": "UNIVA Network",
        "chain_id_dec": 210001,
        "chain_id_hex": hex(210001),  # 0x33451
        "address_prefix": "univa",
        "genesis_message": MAINNET_GENESIS_MESSAGE,
        "genesis_time": MAINNET_GENESIS_TIME,
        "genesis_miner": MAINNET_GENESIS_MINER,
        "default_chain_file": "univa_chain.json",
        "default_dex_file": "univa_dex_state.json",
        "default_offline_file": "univa_offline_state.json",
        "default_http_port": 5050,
        "default_p2p_port": 5051,
        "is_testnet": False,
    },
    "testnet": {
        "network_id": "testnet",
        "network_name": "UNIVA Testnet",
        "chain_id_dec": 210002,
        "chain_id_hex": hex(210002),  # 0x33452
        "address_prefix": "tuniva",
        "genesis_message": TESTNET_GENESIS_MESSAGE,
        "genesis_time": TESTNET_GENESIS_TIME,
        "genesis_miner": TESTNET_GENESIS_MINER,
        "default_chain_file": "univa_testnet_chain.json",
        "default_dex_file": "univa_testnet_dex_state.json",
        "default_offline_file": "univa_testnet_offline_state.json",
        "default_http_port": 15050,
        "default_p2p_port": 15051,
        "is_testnet": True,
    },
}


def get_active_network() -> str:
    raw = os.environ.get("UNIVA_NETWORK", "mainnet").strip().lower()
    return "testnet" if raw == "testnet" else "mainnet"


def get_network_config(network: Optional[str] = None) -> Dict[str, Any]:
    net_key = (network or get_active_network()).strip().lower()
    if net_key not in NETWORK_PROFILES:
        raise ValueError(f"Unsupported UNIVA network profile: {net_key}")
    return dict(NETWORK_PROFILES[net_key])


def get_locked_protocol_manifest(network: Optional[str] = None) -> Dict[str, Any]:
    cfg = get_network_config(network)
    return {
        "project": PROJECT_NAME,
        "ticker": TICKER,
        "protocol_version": PROTOCOL_VERSION,
        "min_peer_protocol_version": MIN_PEER_PROTOCOL_VERSION,
        "consensus": CONSENSUS_MODE,
        "max_supply": MAX_SUPPLY,
        "initial_reward": INITIAL_REWARD,
        "target_block_time_sec": TARGET_BLOCK_TIME,
        "halving_interval_blocks": HALVING_INTERVAL,
        "difficulty_adjust_blocks": DIFFICULTY_ADJUST,
        "initial_difficulty": INITIAL_DIFF,
        "native_address_length": NATIVE_ADDRESS_LENGTH,
        "network": cfg["network_id"],
        "network_name": cfg["network_name"],
        "chain_id_dec": cfg["chain_id_dec"],
        "chain_id_hex": cfg["chain_id_hex"],
        "address_prefix": cfg["address_prefix"],
        "is_testnet": cfg["is_testnet"],
    }
