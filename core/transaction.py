"""
UNIVA Network - Transaction Module
Unified canonical signing and verification format aligned with Blockchain consensus.
Supports:
  - `transfer`: standard L1 UNIVA transfer
  - `offline_reserve` / `offline_spend` / `offline_release`: P5-A on-chain offline escrow
  - `dex_swap` / `dex_add_liquidity` / `dex_remove_liquidity`: P7 on-chain consensus AMM
"""

import hashlib
import json
import time
from typing import Optional
from core.wallet import UnivaWallet

DEX_TX_TYPES = ("dex_swap", "dex_add_liquidity", "dex_remove_liquidity")
NONCE_TX_TYPES = (
    "transfer",
    "offline_reserve",
    "offline_release",
    "dex_swap",
    "dex_add_liquidity",
    "dex_remove_liquidity",
)
SUPPORTED_TX_TYPES = (
    "transfer",
    "offline_reserve",
    "offline_spend",
    "offline_release",
    "dex_swap",
    "dex_add_liquidity",
    "dex_remove_liquidity",
)


def canonical_tx_message(tx: dict) -> str:
    """Single canonical JSON representation signed by wallets and verified by consensus."""
    tx_type = tx.get("type", "transfer")
    if tx_type == "offline_reserve":
        keys = ("type", "from", "amount", "fee", "nonce", "expires_at", "public_key")
    elif tx_type == "offline_spend":
        keys = (
            "type",
            "reservation_id",
            "from",
            "to",
            "amount",
            "fee",
            "voucher_nonce",
            "expires_at",
            "public_key",
        )
    elif tx_type == "offline_release":
        keys = ("type", "reservation_id", "from", "fee", "nonce", "public_key")
    elif tx_type == "dex_swap":
        keys = (
            "type",
            "from",
            "asset_in",
            "asset_out",
            "amount_in",
            "min_out",
            "fee",
            "nonce",
            "public_key",
        )
    elif tx_type == "dex_add_liquidity":
        keys = (
            "type",
            "from",
            "asset_a",
            "asset_b",
            "amount_a",
            "amount_b",
            "fee",
            "nonce",
            "public_key",
        )
    elif tx_type == "dex_remove_liquidity":
        keys = (
            "type",
            "from",
            "asset_a",
            "asset_b",
            "lp_amount",
            "fee",
            "nonce",
            "public_key",
        )
    else:
        keys = ("type", "from", "to", "amount", "fee", "nonce", "public_key")
    fields = {k: tx.get(k) for k in keys}
    return json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def derive_reservation_id(tx_id: str) -> str:
    return "res_" + str(tx_id)[:20]


def _norm_asset(asset: str) -> str:
    s = str(asset or "").strip().upper()
    return "uUSD" if s == "UUSD" else s


def build_transaction(
    sender_wallet: UnivaWallet,
    to_address: str,
    amount: float,
    fee: float = 0.001,
    memo: str = "",
    nonce: Optional[int] = None,
    blockchain=None,
    from_address: Optional[str] = None,
) -> dict:
    from core.wallet import validate_address

    net = getattr(blockchain, "network", getattr(sender_wallet, "network", "mainnet"))
    if not validate_address(to_address, network=net):
        raise ValueError(f"Invalid recipient address: {to_address}")
    sender = from_address if (from_address and validate_address(from_address, network=net)) else sender_wallet.address
    amt = round(float(amount), 8)
    tx_fee = round(float(fee), 8)
    if amt <= 0 or tx_fee < 0:
        raise ValueError("Amount must be positive and fee non-negative")

    resolved_nonce = (
        blockchain._pending_nonce(sender)
        if (nonce is None and blockchain is not None)
        else int(nonce or 0)
    )
    tx = {
        "type": "transfer",
        "from": sender,
        "to": to_address,
        "amount": amt,
        "fee": tx_fee,
        "nonce": resolved_nonce,
        "public_key": sender_wallet.public_key,
    }
    msg = canonical_tx_message(tx)
    tx["signature"] = sender_wallet.sign(msg)
    tx["tx_id"] = hashlib.sha256(msg.encode("utf-8")).hexdigest()
    tx["timestamp"] = time.time()
    if memo:
        tx["memo"] = memo
    return tx


def build_offline_reserve_tx(
    sender_wallet: UnivaWallet,
    amount: float,
    expires_at: int,
    fee: float = 0.001,
    nonce: Optional[int] = None,
    blockchain=None,
    from_address: Optional[str] = None,
) -> dict:
    from core.wallet import validate_address

    net = getattr(blockchain, "network", getattr(sender_wallet, "network", "mainnet"))
    sender = from_address if (from_address and validate_address(from_address, network=net)) else sender_wallet.address
    amt = round(float(amount), 8)
    tx_fee = round(float(fee), 8)
    exp = int(expires_at)
    if amt <= 0 or tx_fee < 0 or exp <= 0:
        raise ValueError("Invalid offline_reserve amount, fee, or expires_at")

    resolved_nonce = (
        blockchain._pending_nonce(sender)
        if (nonce is None and blockchain is not None)
        else int(nonce or 0)
    )
    tx = {
        "type": "offline_reserve",
        "from": sender,
        "amount": amt,
        "fee": tx_fee,
        "nonce": resolved_nonce,
        "expires_at": exp,
        "public_key": sender_wallet.public_key,
    }
    msg = canonical_tx_message(tx)
    tx_id = hashlib.sha256(msg.encode("utf-8")).hexdigest()
    tx["tx_id"] = tx_id
    tx["reservation_id"] = derive_reservation_id(tx_id)
    tx["signature"] = sender_wallet.sign(msg)
    tx["timestamp"] = time.time()
    return tx


def build_offline_spend_tx(
    sender_wallet: UnivaWallet,
    reservation_id: str,
    to_address: str,
    amount: float,
    voucher_nonce: int,
    expires_at: int,
    fee: float = 0.001,
    from_address: Optional[str] = None,
) -> dict:
    from core.wallet import validate_address

    net = getattr(sender_wallet, "network", "mainnet")
    if not validate_address(to_address, network=net):
        raise ValueError(f"Invalid recipient address: {to_address}")
    res_id = str(reservation_id or "").strip()
    if not res_id:
        raise ValueError("reservation_id is required for offline_spend")
    sender = from_address if (from_address and validate_address(from_address, network=net)) else sender_wallet.address
    amt = round(float(amount), 8)
    tx_fee = round(float(fee), 8)
    v_nonce = int(voucher_nonce)
    exp = int(expires_at)
    if amt <= 0 or tx_fee < 0 or v_nonce < 0 or exp <= 0:
        raise ValueError("Invalid offline_spend parameters")

    tx = {
        "type": "offline_spend",
        "reservation_id": res_id,
        "from": sender,
        "to": to_address,
        "amount": amt,
        "fee": tx_fee,
        "voucher_nonce": v_nonce,
        "expires_at": exp,
        "public_key": sender_wallet.public_key,
    }
    msg = canonical_tx_message(tx)
    tx["tx_id"] = hashlib.sha256(msg.encode("utf-8")).hexdigest()
    tx["signature"] = sender_wallet.sign(msg)
    tx["timestamp"] = time.time()
    return tx


def build_offline_release_tx(
    sender_wallet: UnivaWallet,
    reservation_id: str,
    fee: float = 0.001,
    nonce: Optional[int] = None,
    blockchain=None,
    from_address: Optional[str] = None,
) -> dict:
    from core.wallet import validate_address

    net = getattr(blockchain, "network", getattr(sender_wallet, "network", "mainnet"))
    res_id = str(reservation_id or "").strip()
    if not res_id:
        raise ValueError("reservation_id is required for offline_release")
    sender = from_address if (from_address and validate_address(from_address, network=net)) else sender_wallet.address
    tx_fee = round(float(fee), 8)
    if tx_fee < 0:
        raise ValueError("Fee must be non-negative")

    resolved_nonce = (
        blockchain._pending_nonce(sender)
        if (nonce is None and blockchain is not None)
        else int(nonce or 0)
    )
    tx = {
        "type": "offline_release",
        "reservation_id": res_id,
        "from": sender,
        "fee": tx_fee,
        "nonce": resolved_nonce,
        "public_key": sender_wallet.public_key,
    }
    msg = canonical_tx_message(tx)
    tx["tx_id"] = hashlib.sha256(msg.encode("utf-8")).hexdigest()
    tx["signature"] = sender_wallet.sign(msg)
    tx["timestamp"] = time.time()
    return tx


def build_dex_swap_tx(
    sender_wallet: UnivaWallet,
    asset_in: str,
    asset_out: str,
    amount_in: float,
    min_out: float = 0.0,
    fee: float = 0.001,
    nonce: Optional[int] = None,
    blockchain=None,
    from_address: Optional[str] = None,
) -> dict:
    from core.wallet import validate_address

    net = getattr(blockchain, "network", getattr(sender_wallet, "network", "mainnet"))
    sender = from_address if (from_address and validate_address(from_address, network=net)) else sender_wallet.address
    a_in, a_out = _norm_asset(asset_in), _norm_asset(asset_out)
    amt_in = round(float(amount_in), 8)
    m_out = round(float(min_out), 8)
    tx_fee = round(float(fee), 8)
    if not a_in or not a_out or a_in == a_out or amt_in <= 0 or m_out < 0 or tx_fee < 0:
        raise ValueError("Invalid dex_swap parameters")

    resolved_nonce = (
        blockchain._pending_nonce(sender)
        if (nonce is None and blockchain is not None)
        else int(nonce or 0)
    )
    tx = {
        "type": "dex_swap",
        "from": sender,
        "asset_in": a_in,
        "asset_out": a_out,
        "amount_in": amt_in,
        "min_out": m_out,
        "fee": tx_fee,
        "nonce": resolved_nonce,
        "public_key": sender_wallet.public_key,
    }
    msg = canonical_tx_message(tx)
    tx["tx_id"] = hashlib.sha256(msg.encode("utf-8")).hexdigest()
    tx["signature"] = sender_wallet.sign(msg)
    tx["timestamp"] = time.time()
    return tx


def build_dex_add_liquidity_tx(
    sender_wallet: UnivaWallet,
    asset_a: str,
    asset_b: str,
    amount_a: float,
    amount_b: float,
    fee: float = 0.001,
    nonce: Optional[int] = None,
    blockchain=None,
    from_address: Optional[str] = None,
) -> dict:
    from core.wallet import validate_address

    net = getattr(blockchain, "network", getattr(sender_wallet, "network", "mainnet"))
    sender = from_address if (from_address and validate_address(from_address, network=net)) else sender_wallet.address
    aa, ab = _norm_asset(asset_a), _norm_asset(asset_b)
    amt_a, amt_b, tx_fee = round(float(amount_a), 8), round(float(amount_b), 8), round(float(fee), 8)
    if not aa or not ab or aa == ab or amt_a <= 0 or amt_b <= 0 or tx_fee < 0:
        raise ValueError("Invalid dex_add_liquidity parameters")

    resolved_nonce = (
        blockchain._pending_nonce(sender)
        if (nonce is None and blockchain is not None)
        else int(nonce or 0)
    )
    tx = {
        "type": "dex_add_liquidity",
        "from": sender,
        "asset_a": aa,
        "asset_b": ab,
        "amount_a": amt_a,
        "amount_b": amt_b,
        "fee": tx_fee,
        "nonce": resolved_nonce,
        "public_key": sender_wallet.public_key,
    }
    msg = canonical_tx_message(tx)
    tx["tx_id"] = hashlib.sha256(msg.encode("utf-8")).hexdigest()
    tx["signature"] = sender_wallet.sign(msg)
    tx["timestamp"] = time.time()
    return tx


def build_dex_remove_liquidity_tx(
    sender_wallet: UnivaWallet,
    asset_a: str,
    asset_b: str,
    lp_amount: float,
    fee: float = 0.001,
    nonce: Optional[int] = None,
    blockchain=None,
    from_address: Optional[str] = None,
) -> dict:
    from core.wallet import validate_address

    net = getattr(blockchain, "network", getattr(sender_wallet, "network", "mainnet"))
    sender = from_address if (from_address and validate_address(from_address, network=net)) else sender_wallet.address
    aa, ab = _norm_asset(asset_a), _norm_asset(asset_b)
    lp_amt, tx_fee = round(float(lp_amount), 8), round(float(fee), 8)
    if not aa or not ab or aa == ab or lp_amt <= 0 or tx_fee < 0:
        raise ValueError("Invalid dex_remove_liquidity parameters")

    resolved_nonce = (
        blockchain._pending_nonce(sender)
        if (nonce is None and blockchain is not None)
        else int(nonce or 0)
    )
    tx = {
        "type": "dex_remove_liquidity",
        "from": sender,
        "asset_a": aa,
        "asset_b": ab,
        "lp_amount": lp_amt,
        "fee": tx_fee,
        "nonce": resolved_nonce,
        "public_key": sender_wallet.public_key,
    }
    msg = canonical_tx_message(tx)
    tx["tx_id"] = hashlib.sha256(msg.encode("utf-8")).hexdigest()
    tx["signature"] = sender_wallet.sign(msg)
    tx["timestamp"] = time.time()
    return tx


def _valid_pos(val) -> bool:
    f = float(val)
    return f > 0 and f < float("inf") and round(f, 8) == f


def _valid_nonneg(val) -> bool:
    f = float(val)
    return f >= 0 and f < float("inf") and round(f, 8) == f


def _valid_int_nonneg(val) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val >= 0


def decode_evm_raw_tx(raw_hex: str, expected_chain_id: Optional[int] = 210001) -> Optional[dict]:
    """Decode & recover sender for a signed Ethereum RLP tx (Legacy/EIP-155/EIP-2930/EIP-1559)."""
    try:
        from eth_account import Account
        from eth_account.typed_transactions import TypedTransaction
        from eth_utils import keccak
        from hexbytes import HexBytes
        import rlp

        s = str(raw_hex or "").strip()
        if not s.startswith(("0x", "0X")):
            return None
        raw = bytes.fromhex(s[2:])
        if not raw:
            return None

        sender = Account.recover_transaction(raw).lower()
        tx_hash = keccak(raw).hex()

        if raw[0] < 0x80:
            d = TypedTransaction.from_bytes(HexBytes(raw)).as_dict()
            chain_id = int(d.get("chainId", 0))
            nonce = int(d.get("nonce", 0))
            to_val = d.get("to")
            raw_to = to_val.hex() if hasattr(to_val, "hex") else str(to_val or "")
            to_hex = (raw_to if raw_to.startswith("0x") else ("0x" + raw_to)).lower()
            value_wei = int(d.get("value", 0))
            gas = int(d.get("gas", 21000))
            gas_price = int(d.get("maxFeePerGas") or d.get("gasPrice") or 0)
        else:
            fields = rlp.decode(raw)
            if len(fields) != 9:
                return None
            nonce = int.from_bytes(fields[0], "big")
            gas_price = int.from_bytes(fields[1], "big")
            gas = int.from_bytes(fields[2], "big")
            to_bytes = fields[3]
            if len(to_bytes) != 20:
                return None
            to_hex = "0x" + to_bytes.hex().lower()
            value_wei = int.from_bytes(fields[4], "big")
            v = int.from_bytes(fields[6], "big")
            chain_id = (v - 35) // 2 if v >= 35 else 0

        if expected_chain_id is not None and chain_id not in (0, int(expected_chain_id)):
            return None
        if not (to_hex.startswith("0x") and len(to_hex) == 42):
            return None

        amount = round(value_wei / 1e18, 8)
        fee = round((gas * gas_price) / 1e18, 8)
        if amount <= 0 or fee < 0:
            return None

        return {
            "type": "transfer",
            "from": sender,
            "to": to_hex,
            "amount": amount,
            "fee": fee,
            "nonce": nonce,
            "tx_id": tx_hash,
            "evm_raw_tx": "0x" + raw.hex(),
            "public_key": "",
            "signature": "evm_rlp",
        }
    except Exception:
        return None


def verify_transaction(tx: dict, network: str = "mainnet") -> bool:
    """Stateless cryptographic verification using the exact consensus canonical message."""
    if not isinstance(tx, dict):
        return False
    tx_type = tx.get("type", "transfer")
    if tx_type not in SUPPORTED_TX_TYPES:
        return False
    try:
        from core.wallet import get_valid_sender_addresses, normalize_address, validate_address

        if tx_type == "transfer":
            if tx.get("evm_raw_tx"):
                decoded = decode_evm_raw_tx(tx["evm_raw_tx"], expected_chain_id=None)
                if not decoded:
                    return False
                return (
                    normalize_address(tx.get("from", "")) == normalize_address(decoded["from"])
                    and normalize_address(tx.get("to", "")) == normalize_address(decoded["to"])
                    and abs(float(tx.get("amount", -1)) - float(decoded["amount"])) <= 1e-8
                    and abs(float(tx.get("fee", -1)) - float(decoded["fee"])) <= 1e-8
                    and int(tx.get("nonce", -1)) == int(decoded["nonce"])
                    and str(tx.get("tx_id", "")).lower() == str(decoded["tx_id"]).lower()
                    and validate_address(tx["from"], network=network)
                    and validate_address(tx["to"], network=network)
                )
            required = ("from", "to", "amount", "fee", "nonce", "public_key", "signature", "tx_id")
            if any(k not in tx for k in required):
                return False
            if not (_valid_pos(tx["amount"]) and _valid_nonneg(tx["fee"]) and _valid_int_nonneg(tx["nonce"])):
                return False
            if not validate_address(tx["from"], network=network) or not validate_address(tx["to"], network=network):
                return False
        elif tx_type == "offline_reserve":
            required = ("from", "amount", "fee", "nonce", "expires_at", "public_key", "signature", "tx_id")
            if any(k not in tx for k in required):
                return False
            if not (_valid_pos(tx["amount"]) and _valid_nonneg(tx["fee"]) and _valid_int_nonneg(tx["nonce"])):
                return False
            if not (_valid_int_nonneg(tx["expires_at"]) and tx["expires_at"] > 0):
                return False
            if not validate_address(tx["from"], network=network):
                return False
            expected_rid = derive_reservation_id(tx["tx_id"])
            if tx.get("reservation_id") and tx.get("reservation_id") != expected_rid:
                return False
        elif tx_type == "offline_spend":
            required = (
                "reservation_id", "from", "to", "amount", "fee",
                "voucher_nonce", "expires_at", "public_key", "signature", "tx_id",
            )
            if any(k not in tx for k in required):
                return False
            if not (_valid_pos(tx["amount"]) and _valid_nonneg(tx["fee"]) and _valid_int_nonneg(tx["voucher_nonce"])):
                return False
            if not (_valid_int_nonneg(tx["expires_at"]) and tx["expires_at"] > 0):
                return False
            if not str(tx.get("reservation_id") or "").strip():
                return False
            if not validate_address(tx["from"], network=network) or not validate_address(tx["to"], network=network):
                return False
        elif tx_type == "offline_release":
            required = ("reservation_id", "from", "fee", "nonce", "public_key", "signature", "tx_id")
            if any(k not in tx for k in required):
                return False
            if not (_valid_nonneg(tx["fee"]) and _valid_int_nonneg(tx["nonce"])):
                return False
            if not str(tx.get("reservation_id") or "").strip():
                return False
            if not validate_address(tx["from"], network=network):
                return False
        elif tx_type == "dex_swap":
            required = (
                "from", "asset_in", "asset_out", "amount_in", "min_out",
                "fee", "nonce", "public_key", "signature", "tx_id",
            )
            if any(k not in tx for k in required):
                return False
            if not (_valid_pos(tx["amount_in"]) and _valid_nonneg(tx["min_out"]) and _valid_nonneg(tx["fee"]) and _valid_int_nonneg(tx["nonce"])):
                return False
            a_in, a_out = _norm_asset(tx["asset_in"]), _norm_asset(tx["asset_out"])
            if not a_in or not a_out or a_in == a_out:
                return False
            if not validate_address(tx["from"], network=network):
                return False
        elif tx_type == "dex_add_liquidity":
            required = (
                "from", "asset_a", "asset_b", "amount_a", "amount_b",
                "fee", "nonce", "public_key", "signature", "tx_id",
            )
            if any(k not in tx for k in required):
                return False
            if not (_valid_pos(tx["amount_a"]) and _valid_pos(tx["amount_b"]) and _valid_nonneg(tx["fee"]) and _valid_int_nonneg(tx["nonce"])):
                return False
            aa, ab = _norm_asset(tx["asset_a"]), _norm_asset(tx["asset_b"])
            if not aa or not ab or aa == ab:
                return False
            if not validate_address(tx["from"], network=network):
                return False
        elif tx_type == "dex_remove_liquidity":
            required = (
                "from", "asset_a", "asset_b", "lp_amount",
                "fee", "nonce", "public_key", "signature", "tx_id",
            )
            if any(k not in tx for k in required):
                return False
            if not (_valid_pos(tx["lp_amount"]) and _valid_nonneg(tx["fee"]) and _valid_int_nonneg(tx["nonce"])):
                return False
            aa, ab = _norm_asset(tx["asset_a"]), _norm_asset(tx["asset_b"])
            if not aa or not ab or aa == ab:
                return False
            if not validate_address(tx["from"], network=network):
                return False

        if normalize_address(tx["from"]) not in get_valid_sender_addresses(tx["public_key"], network=network):
            return False

        canon_tx = {**tx, "type": tx_type}
        msg = canonical_tx_message(canon_tx)
        tx_digest = hashlib.sha256(msg.encode("utf-8")).hexdigest()
        if tx["tx_id"] != tx_digest:
            return False
        if not UnivaWallet.verify_signature(tx["public_key"], msg, tx["signature"]):
            return False
        # Post-Quantum Hybrid Verification (when PQ fields are attached)
        if tx.get("pq_public_key") or tx.get("pq_signature"):
            from core.wallet import UnivaPQShield
            if not UnivaPQShield.verify(
                str(tx.get("pq_public_key") or ""),
                msg,
                str(tx.get("pq_signature") or ""),
            ):
                return False
        return True
    except Exception:
        return False
