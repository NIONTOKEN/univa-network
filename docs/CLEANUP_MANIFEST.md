# UNIVA Repository Cleanup Manifest

**Date:** 2026-12-07
**Scope:** Pre-UHQC repository audit and confirmed dead-file cleanup. All active Layer-1 runtime modules, wallets, balances, DEX, offline payments, EVM RPC, PWA, smart contracts, and live chain state were preserved untouched.

## 1. Removed Files & Directories (Confirmed Unnecessary)

| Path | Category | Reason for Removal |
|---|---|---|
| `scripts/apply_mobile_fixes.py`, `fix_dom_guards.py`, `patch_cex_view.py`, `patch_trc20_ui.py`, `patch_ui_v2.py`, `verify_pwa.py` | One-off Nov UI patchers | Historical DOM patching scripts already superseded; zero runtime imports |
| `scripts/check_tx.py`, `find_trx_transfers.py`, `test_get_tx.py`, `test_tron_*.py`, `test_verify_tx_func.py` | Untracked ad-hoc debug scripts | Old TRON/TRX debugging snippets from v4; unrelated to v5/UHQC runtime |
| `test_dex.py`, `tests/run_all_tests.py`, `tests/test_consensus.py`, `tests/test_p0_security.py` .. `tests/test_p7_mainnet_readiness.py`, `tests/test_trc20.py` | Previously archived v4 tests | Archived in `legacy_backup/`; deleted state synced in Git index |
| `TEST_REPORT.md` | Stale v3 report (Oct 31) | Superseded by `docs/UHQC_*` reports |
| `desktop/` | Empty directory | Unused placeholder directory containing 0 files |
| `test_node1/`, `test_node2/` | Stale SQLite test DBs | Generated during Oct 31 manual node tests; not referenced by code |
| `backups/` | Old snapshot folders (Nov 18–22) | Pre-refactor snapshots already preserved in Git commit history |
| `UNIVA_v5_Package.zip` | Generated archive artifact | Transient zip output; covered by `*.zip` in `.gitignore` |

## 2. Preserved & Untouched Core Files

| Path | Role | Status |
|---|---|---|
| `core/*.py`, `run.py`, `setup_genesis.py`, `send_from_vault.py`, `telegram_bot.py` | UNIVA v5.0 PoA Layer-1 node, RPC, DEX, Offline Pay, Presale, TG Bot | Preserved & active |
| `pwa/` (`index.html`, `game.html`, `offline-transport.js`, `manifest.json`, `sw.js`) | Sovereign Web Wallet, Explorer, Live Tokenomics & TG Arena | Preserved & extended with UHQC dashboard |
| `contracts/WrappedUNIVA.sol`, `contracts/README.md` | ERC-20/BEP-20 bridge contract for external DEX liquidity | Preserved |
| `vaults/*.enc.json`, `univa_chain.json`, `univa_genesis_manifest.json` | Encrypted operational vaults & live local L1 chain | Preserved untouched |
| `tests/test_amm.py`, `tests/test_v5_poa_5m.py` | Active v5 & AMM automated test suites | Preserved (15/15 passing) |
| `cloudflared.exe`, `start_tunnel.py`, `tunnel_daemon.py`, `UNIVA_BASLAT.bat` | Local tunnel & Windows startup helpers | Preserved |

## 3. Git Ignore & Dependency Hygiene

- Added runtime JSON state files (`univa_dex_state.json*`, `univa_game_state.json`, `univa_uhqc_state.json*`) to `.gitignore`.
- Updated `requirements.txt` to pin `cryptography>=49.0.0` (required for standardized NIST FIPS 204 ML-DSA-65 and FIPS 203 ML-KEM-768) and `eth-account>=0.13.0`.
