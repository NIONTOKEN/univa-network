"""
UNIVA Network - Ana Başlatıcı v5.0 (PoA Unified Launcher)
=========================================================
- P2P WebSocket (ws://0.0.0.0:5051)
- FastAPI HTTP / PWA Web Gateway (http://127.0.0.1:5050)
- Proof of Authority (ECDSA-Signed Blocks + BIP-113 MTP)
- 5,000,000 UNIVA Sabit Genesis Arzi (Sifir Enflasyon)
"""

import sys
import os
import argparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

CHAIN_FILE = os.path.join(BASE_DIR, "univa_chain.json")
DB_FILE    = os.path.join(BASE_DIR, "univa_chain.db")


def print_banner():
    print("=" * 65)
    print("   UNIVA NETWORK v5.0.0 (PoA)")
    print("   Sovereign Layer 1 Blockchain — Zero Inflation")
    print("   Adres Formati : univa + 25 Base31 (30 Karakter)")
    print("   Sabit Arz     : 5,000,000 UNIVA (Genesis #0)")
    print("   Blok Odulu    : 0 UNIVA (Madencilik Yok)")
    print("   PWA & Web     : http://127.0.0.1:5050")
    print("   P2P WebSocket : ws://0.0.0.0:5051")
    print("=" * 65)


def main():
    print_banner()
    parser = argparse.ArgumentParser(description="UNIVA Network v5.0 PoA Node")
    parser.add_argument("--node", action="store_true", help="Node modu")
    parser.add_argument("--host", default="0.0.0.0", help="Dinleme adresi")
    parser.add_argument("--api-port", type=int, default=5050, help="HTTP API portu")
    parser.add_argument("--p2p-port", type=int, default=5051, help="P2P portu")
    parser.add_argument("--peer", action="append", default=[], help="Seed peer adresi")
    args = parser.parse_args()

    os.chdir(BASE_DIR)

    # 1. Blockchain & DB Index (no plaintext univa_wallet.json created)
    from core.network import blockchain, app
    from core.database import rebuild_index
    from core.wallet import UnivaWallet
    import getpass

    auth_vault = os.path.join(BASE_DIR, "vaults", "poa_authority.enc.json")
    if os.path.exists(auth_vault):
        auth_pin = os.environ.get("UNIVA_AUTHORITY_PASSPHRASE", "").strip()
        if not auth_pin and sys.stdin.isatty():
            try:
                auth_pin = getpass.getpass("[PoA] Authority vault passphrase (Enter to skip read-only): ")
            except Exception:
                auth_pin = ""
        if auth_pin:
            try:
                blockchain.authority_wallet = UnivaWallet.load_encrypted(auth_vault, auth_pin)
                print(f"[PoA] Authority unlocked -> {blockchain.authority_wallet.address}")
                presale_vault = os.path.join(BASE_DIR, "vaults", "presale.enc.json")
                if os.path.exists(presale_vault):
                    try:
                        from core.network import presale_mgr
                        presale_mgr.presale_wallet = UnivaWallet.load_encrypted(presale_vault, auth_pin)
                        print(f"[PRESALE] Auto-dispatch unlocked -> {presale_mgr.presale_wallet.address}")
                    except Exception:
                        pass
                tg_vault = os.path.join(BASE_DIR, "vaults", "tg_game.enc.json")
                if os.path.exists(tg_vault):
                    try:
                        from core.network import game_engine
                        game_engine.tg_game_wallet = UnivaWallet.load_encrypted(tg_vault, auth_pin)
                        print(f"[TG-GAME] Auto-claim unlocked -> {game_engine.tg_game_wallet.address}")
                    except Exception:
                        pass
            except Exception as exc:
                print(f"[PoA] Warning: could not unlock authority vault ({exc}); running in read-only/observer mode.")
        else:
            print("[PoA] Authority vault locked; node running in read-only/observer mode.")

    print(f"[UNIVA] Zincir yuksekligi: {blockchain.height} | Toplam sabit arz: {blockchain.total_mined:,.1f} UNIVA")
    try:
        rebuild_index(blockchain.chain, db_path=DB_FILE)
    except Exception as e:
        print(f"[UNIVA] DB index notu: {e}")

    # 3. P2P WebSocket Baslat (Thread)
    from core.p2p import run_p2p_in_thread
    run_p2p_in_thread(blockchain, seed_peers=args.peer, host=args.host, port=args.p2p_port, db_path=DB_FILE)

    # 4. FastAPI Web Server & PWA Gateway
    import uvicorn
    print(f"[UNIVA] Sunucu baslatildi -> http://{args.host}:{args.api_port}")
    uvicorn.run(app, host=args.host, port=args.api_port, log_level="info")


if __name__ == "__main__":
    main()
