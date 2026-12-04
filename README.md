# UNIVA Network (v5.0 — 5M Sabit Arz PoA)

**Egemen Layer 1 Blokzincir · 5.000.000 Sabit Genesis Arzı · Hibrit EVM RPC (`Chain ID: 210001`)**

---

## Temel Özellikler

- **Konsensüs:** Proof of Authority (ECDSA-İmzalı Bloklar + BIP-113 MTP) — **Madencilik yok, Staking yok**
- **Sabit Arz:** **5.000.000 UNIVA** (Genesis #0’da tek seferde üretilir; sıfır enflasyon)
  - Fatih Kaya: `1,500,000 UNIVA`
  - Abdullah Kaya: `1,500,000 UNIVA`
  - İnci Kaya: `2,000,000 UNIVA`
- **Yerel Adres Standardı:** `univa` + 25 Base31 karakter = **30 karakter**
- **Dış Cüzdan Desteği:** MetaMask / Trust Wallet için **EVM JSON-RPC (`Chain ID: 210001`)** (`0x...` ayna adresi)
- **Güvenlik:** Şifreli yerel kasalar (`setup_genesis.py`), istemci-taraflı imzalama, sıkı CORS, P2P ECDSA gossip doğrulaması

---

## Kurulum ve Başlatma

Python 3.10+ gereklidir.

```bash
pip install -r requirements.txt
# İlk kurulumda şifreli 3 Genesis cüzdanı ve PoA yetki anahtarı oluşturmak için:
python setup_genesis.py
# Düğümü başlatmak için:
python run.py --node
```

Düğüm `http://127.0.0.1:5050` adresinde başlar.

---

## MetaMask / Trust Wallet ile Bağlanma

| Alan | Değer |
|---|---|
| Ağ Adı | UNIVA Network |
| RPC URL | `http://127.0.0.1:5050/rpc` |
| Chain ID | `210001` |
| Sembol | `UNIVA` |

---

## Testleri Çalıştırma

```bash
python -m pytest -q
```
