"""UNIVA v5.0 — Interactive 9-Vault Genesis & PoA Authority Setup (Zero Plaintext Keys).

Generates 9 encrypted Genesis wallets (Total Fixed Supply = 5,000,000.0 UNIVA):
  1. On Satis (%20)                   : 1,000,000.0 UNIVA
  2. Likidite Havuzu (%20)            : 1,000,000.0 UNIVA
  3. Vakif & Acil Durum Rezervi (%18) :   900,000.0 UNIVA
  4. Kurucu (%15) [6ay kilit+2ayda1]  :   750,000.0 UNIVA
  5. Borsa & Listeleme (%10)          :   500,000.0 UNIVA
  6. Ekip & Takimlar (%10) [kilitli]  :   500,000.0 UNIVA
  7. Airdrop (%3)                     :   150,000.0 UNIVA
  8. TG Mini App Oyunu (%2)           :   100,000.0 UNIVA
  9. Reklam & Pazarlama (%2)          :   100,000.0 UNIVA

Also generates an encrypted PoA Validator Authority keystore and writes the
public `univa_genesis_manifest.json` (which never contains private keys).
"""
import getpass
import json
import os
from core.wallet import UnivaWallet
from core.config import MAX_SUPPLY, DEFAULT_GENESIS_ALLOCATIONS


def main():
    print("=== UNIVA v5.0 PoA 9-Vault Genesis Setup (5,000,000 Fixed Supply) ===")
    pin = getpass.getpass("Enter a strong vault passphrase (min 8 chars): ")
    if len(pin) < 8:
        raise SystemExit("Error: Passphrase must be at least 8 characters.")
    confirm = getpass.getpass("Confirm passphrase: ")
    if pin != confirm:
        raise SystemExit("Error: Passphrases do not match.")

    os.makedirs("vaults", exist_ok=True)
    allocations = []
    for spec in DEFAULT_GENESIS_ALLOCATIONS:
        key_id = spec["id"]
        label = spec["label"]
        amount = float(spec["amount"])
        vested = bool(spec.get("vested", False))
        path = f"vaults/{key_id}.enc.json"

        w = UnivaWallet()
        w.save_encrypted(path, pin)
        entry = {
            "id": key_id,
            "label": label,
            "address": w.address,
            "evm_address": w.evm_address,
            "public_key": w.public_key,
            "amount": amount,
            "vested": vested,
        }
        if vested:
            entry["vesting"] = {"cliff_days": 180, "step_days": 60, "steps": 6}
        allocations.append(entry)
        tag = " [VESTING: 6ay kilit + 2ayda 1/6]" if vested else ""
        print(f"  [+] {label:32s} -> {w.address} ({amount:>10,.1f} UNIVA){tag}")

    auth_w = UnivaWallet()
    auth_w.save_encrypted("vaults/poa_authority.enc.json", pin)
    print(f"  [+] {'PoA Authority':32s} -> {auth_w.address} | saved vaults/poa_authority.enc.json")

    manifest = {
        "protocol_version": "5.0.0",
        "consensus": "PoA (ECDSA Authority)",
        "total_supply": MAX_SUPPLY,
        "allocations": allocations,
        "authority_pubkeys": [auth_w.public_key],
    }
    with open("univa_genesis_manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
    print("\n[OK] Public manifest written to univa_genesis_manifest.json (zero private keys).")
    print("[OK] Keep your passphrase and vaults/ directory backed up safely offline.")


if __name__ == "__main__":
    main()
