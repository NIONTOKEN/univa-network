"""UNIVA v5.0 — Strict Ethereum Mainnet Presale Verifier & Auto-Distributor.

Security guarantees:
  1. Verifies tx['to'] strictly matches the official UNIVA presale ETH address.
  2. Verifies eth_getTransactionReceipt(tx_hash)['status'] == '0x1'.
  3. Enforces minimum block confirmations (>= 3) via eth_blockNumber.
  4. Enforces strict replay protection via atomic JSON persistence.
  5. Dispatches UNIVA from the in-memory unlocked `presale` vault (if unlocked)
     or records a verified claim for manual dispatch when vault is locked.
"""
import hashlib
import json
import os
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

DEFAULT_PRESALE_ETH_ADDRESS = "0xd781177ca73ca1fd86abfd438ec9105b8531718a"
DEFAULT_RATE_UNIVA_PER_ETH = 10_000.0
MIN_ETH_CONTRIBUTION = 0.001
MIN_ETH_CONFIRMATIONS = 3

ETH_RPC_ENDPOINTS = [
    "https://eth.llamarpc.com",
    "https://ethereum-rpc.publicnode.com",
]


class EthPresaleManager:
    def __init__(self, state_path: Optional[str] = None):
        root = Path(__file__).resolve().parent.parent
        self.state_file = Path(state_path) if state_path else (root / "univa_presale_state.json")
        self.eth_address = os.environ.get("UNIVA_PRESALE_ETH_ADDRESS", DEFAULT_PRESALE_ETH_ADDRESS).strip().lower()
        self.rate_per_eth = float(os.environ.get("UNIVA_PRESALE_RATE", str(DEFAULT_RATE_UNIVA_PER_ETH)))
        self.min_confirmations = int(os.environ.get("UNIVA_PRESALE_MIN_CONF", str(MIN_ETH_CONFIRMATIONS)))
        self.presale_wallet = None  # Optionally unlocked in memory at startup
        self.state = self._load_state()

    def _load_state(self) -> Dict[str, Any]:
        if self.state_file.exists():
            try:
                with open(self.state_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"processed_txs": {}, "total_eth_received": 0.0, "total_univa_allocated": 0.0}

    def _save_state(self) -> None:
        tmp = str(self.state_file) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=2)
        os.replace(tmp, self.state_file)

    @staticmethod
    def _rpc_call(method: str, params: list, timeout: int = 8) -> Optional[Any]:
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode("utf-8")
        for url in ETH_RPC_ENDPOINTS:
            try:
                req = urllib.request.Request(
                    url,
                    data=body,
                    headers={"Content-Type": "application/json", "User-Agent": "UNIVA-Presale/5.0"},
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                if isinstance(res, dict) and "result" in res and res["result"] is not None:
                    return res["result"]
            except Exception:
                continue
        return None

    def get_info(self, blockchain=None) -> Dict[str, Any]:
        from core.config import load_genesis_manifest
        manifest = load_genesis_manifest()
        presale_addr = ""
        for a in manifest.get("allocations", []):
            if a.get("id") == "presale":
                presale_addr = a.get("address", "")
                break
        remaining = blockchain.get_balance(presale_addr) if (blockchain and presale_addr) else 1_000_000.0
        return {
            "presale_eth_address": self.eth_address,
            "rate_univa_per_eth": self.rate_per_eth,
            "price_eth_per_univa": round(1.0 / self.rate_per_eth, 8),
            "min_eth": MIN_ETH_CONTRIBUTION,
            "min_confirmations": self.min_confirmations,
            "presale_vault_address": presale_addr,
            "remaining_presale_univa": remaining,
            "auto_dispatch_active": self.presale_wallet is not None,
            "total_eth_received": self.state.get("total_eth_received", 0.0),
            "total_univa_allocated": self.state.get("total_univa_allocated", 0.0),
            "claims_count": len(self.state.get("processed_txs", {})),
        }

    def verify_and_claim(self, eth_tx_hash: str, univa_address: str, blockchain=None) -> Dict[str, Any]:
        from core.wallet import validate_address
        tx_hash = (eth_tx_hash or "").strip().lower()
        dest = (univa_address or "").strip()

        if not (tx_hash.startswith("0x") and len(tx_hash) == 66 and all(c in "0123456789abcdef" for c in tx_hash[2:])):
            return {"success": False, "error": "Gecersiz Ethereum TX hash formati (0x + 64 hex karakter)."}
        if not validate_address(dest):
            return {"success": False, "error": f"Gecersiz alici UNIVA adresi: {dest}"}
        if tx_hash in self.state["processed_txs"]:
            return {
                "success": False,
                "error": "Bu Ethereum islem hash'i daha once kullanildi (tekrar korumali).",
                "claim": self.state["processed_txs"][tx_hash],
            }

        tx_obj = self._rpc_call("eth_getTransactionByHash", [tx_hash])
        if not isinstance(tx_obj, dict):
            return {"success": False, "error": "Islem Ethereum Mainnet uzerinde bulunamadi."}

        to_addr = (tx_obj.get("to") or "").strip().lower()
        if to_addr != self.eth_address:
            return {
                "success": False,
                "error": f"Bu islem resmi UNIVA on satis adresine ({self.eth_address}) gonderilmemis.",
            }

        wei_val = int(tx_obj.get("value", "0x0"), 16)
        eth_amount = wei_val / 1e18
        if eth_amount < MIN_ETH_CONTRIBUTION:
            return {"success": False, "error": f"Minimum on satis katilimi {MIN_ETH_CONTRIBUTION} ETH olmalidir."}

        receipt = self._rpc_call("eth_getTransactionReceipt", [tx_hash])
        if not isinstance(receipt, dict) or receipt.get("status") != "0x1":
            return {"success": False, "error": "Islem Ethereum aginda henuz basariyla onaylanmamis (status != 0x1)."}

        tx_block_hex = receipt.get("blockNumber")
        tip_block_hex = self._rpc_call("eth_blockNumber", [])
        if not tx_block_hex or not tip_block_hex:
            return {"success": False, "error": "Blok onay sayisi alinamadi."}
        confs = int(tip_block_hex, 16) - int(tx_block_hex, 16) + 1
        if confs < self.min_confirmations:
            return {
                "success": False,
                "error": f"Yetersiz blok onayi ({confs}/{self.min_confirmations}). Lutfen biraz bekleyip tekrar deneyin.",
            }

        univa_amount = round(eth_amount * self.rate_per_eth, 8)
        dispatched_tx_id = None
        dispatch_status = "VERIFIED_PENDING_DISPATCH"

        if blockchain is not None and self.presale_wallet is not None:
            avail = blockchain.get_balance(self.presale_wallet.address)
            if avail + 1e-8 >= univa_amount:
                l1_tx = blockchain.create_transaction(self.presale_wallet, dest, univa_amount, fee=0.0)
                if blockchain.add_transaction(l1_tx):
                    dispatched_tx_id = l1_tx["tx_id"]
                    dispatch_status = "DISPATCHED_TO_MEMPOOL"

        record = {
            "eth_tx_hash": tx_hash,
            "from_eth": (tx_obj.get("from") or "").lower(),
            "to_eth": to_addr,
            "eth_amount": round(eth_amount, 8),
            "univa_amount": univa_amount,
            "univa_address": dest,
            "confirmations": confs,
            "status": dispatch_status,
            "l1_tx_id": dispatched_tx_id,
            "claimed_at": time.time(),
        }
        self.state["processed_txs"][tx_hash] = record
        self.state["total_eth_received"] = round(float(self.state.get("total_eth_received", 0.0)) + eth_amount, 8)
        self.state["total_univa_allocated"] = round(float(self.state.get("total_univa_allocated", 0.0)) + univa_amount, 8)
        self._save_state()
        return {"success": True, "claim": record}
