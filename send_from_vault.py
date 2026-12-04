"""UNIVA v5.0 — Secure Encrypted Vault Transfer CLI.

Allows the founder/operator to unlock any of the 9 encrypted Genesis vaults
(`vaults/<name>.enc.json`) locally with their passphrase and broadcast a
client-signed L1 transaction to the running UNIVA node.
"""
import argparse
import getpass
import json
import os
import urllib.request
from core.wallet import UnivaWallet, validate_address
from core.blockchain import Blockchain


def post_json(url: str, payload: dict) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description="Send UNIVA from an encrypted vault (.enc.json)")
    parser.add_argument("--vault", required=True, help="Vault name or path (e.g. tg_game, airdrop, vaults/presale.enc.json)")
    parser.add_argument("--to", required=True, help="Recipient UNIVA (univa...) or EVM (0x...) address")
    parser.add_argument("--amount", required=True, type=float, help="Amount of UNIVA to send")
    parser.add_argument("--fee", default=0.0, type=float, help="Optional transaction fee (default 0.0)")
    parser.add_argument("--node", default="http://127.0.0.1:5050", help="UNIVA node URL")
    args = parser.parse_args()

    vault_path = args.vault if args.vault.endswith(".json") else os.path.join("vaults", f"{args.vault}.enc.json")
    if not os.path.exists(vault_path):
        raise SystemExit(f"Error: Vault file not found: {vault_path}")
    if not validate_address(args.to):
        raise SystemExit(f"Error: Invalid recipient address: {args.to}")
    if args.amount <= 0 or args.fee < 0:
        raise SystemExit("Error: Amount must be positive and fee non-negative.")

    pin = getpass.getpass(f"Passphrase for {vault_path}: ")
    try:
        wallet = UnivaWallet.load_encrypted(vault_path, pin)
    except Exception as e:
        raise SystemExit(f"Error unlocking vault: {e}")

    node = args.node.rstrip("/")
    bal_info = get_json(f"{node}/balance/{wallet.address}")
    nonce = int(bal_info.get("nonce", 0))
    print(f"Sender  : {wallet.address}")
    print(f"Balance : {bal_info.get('balance', 0.0):,.4f} UNIVA | Nonce: {nonce}")

    bc = Blockchain(auto_load_path=None)
    tx = {
        "type": "transfer",
        "from": wallet.address,
        "to": args.to.strip(),
        "amount": round(float(args.amount), 8),
        "fee": round(float(args.fee), 8),
        "nonce": nonce,
        "public_key": wallet.public_key,
    }
    msg = bc._canonical_tx_message(tx)
    tx["signature"] = wallet.sign(msg)
    import hashlib
    tx["tx_id"] = hashlib.sha256(msg.encode("utf-8")).hexdigest()

    res = post_json(f"{node}/tx", {"tx": tx})
    print(f"[OK] Broadcasted tx_id={tx['tx_id']} -> {res}")


if __name__ == "__main__":
    main()
