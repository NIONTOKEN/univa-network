# UNIVA v5.0 + UHQC Installation & Execution Guide

## 1. Prerequisites
- Python **3.11+** (tested on Python **3.14.6**, Windows x64)
- Node.js (optional, for syntax checking `pwa/*.html` JS blocks)

## 2. Install Dependencies
```powershell
python -m pip install -r requirements.txt
```
Critical dependencies in `requirements.txt`:
- `cryptography>=49.0.0` (provides native OpenSSL 3.5+ NIST FIPS 204 `ML-DSA-65` and NIST FIPS 203 `ML-KEM-768`)
- `eth-account>=0.13.0` (Ethereum RLP transaction recovery for EVM wallets)
- `fastapi`, `uvicorn[standard]`, `websockets`, `ecdsa`, `pytest`

## 3. Run the UNIVA Node (HTTP + P2P + UHQC Engine)
```powershell
python run.py --node
```
- HTTP API & PWA Wallet: `http://127.0.0.1:5050`
- WebSocket P2P Port: `ws://0.0.0.0:5051`
- UHQC API Endpoints:
  - `GET /api/v1/uhqc/status`
  - `GET /api/v1/uhqc/validators`
  - `GET /api/v1/uhqc/finality`
  - `GET /api/v1/uhqc/svg/{bee|ant|quantum|architecture}`
  - `POST /api/v1/uhqc/validators/register`
  - `POST /api/v1/uhqc/validators/authorize` (requires localhost direct or `X-Univa-Session` HMAC header)
  - `POST /api/v1/uhqc/validators/heartbeat`
  - `POST /api/v1/uhqc/validators/rejoin`

## 4. Run Automated Tests & Performance Benchmark
```powershell
python -m pytest -v
python -m core.uhqc.benchmark
```
