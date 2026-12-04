# UNIVA Network — Teknik Whitepaper (v5.0)

## 1. Özet
**UNIVA Network**, sadeleştirilmiş, yüksek güvenlikli ve **sıfır enflasyonlu** bir **Layer 1 (L1)** blokzincir ağıdır.  
Madencilik (PoW) ve staking (PoS) karmaşasını ortadan kaldırarak, **5.000.000 UNIVA** sabit arzın tamamını **Genesis Blok (#0)** içinde tek seferde üretir ve işlemleri **Yetkili Doğrulayıcı İmzası (Proof of Authority — PoA)** ile mühürler.

---

## 2. Temel Protokol Parametreleri

| Parametre | Değer |
|---|---|
| **Ağ Adı / Sembol** | UNIVA Network (`UNIVA`) |
| **Konsensüs** | Proof of Authority (ECDSA-İmzalı Bloklar + BIP-113 MTP) |
| **Toplam Sabit Arz** | **5.000.000,0 UNIVA** (Genesis #0’da %100 üretilir) |
| **Blok Ödülü / Enflasyon** | **0 UNIVA** (Madencilik yok, Staking yok) |
| **Yerel L1 Adres Standardı** | `univa` + 25 Base31 karakter = **30 karakter** |
| **EVM Hibrit Uyumluluk** | JSON-RPC (`Chain ID: 210001` / `0x33451`) — `0x...` ayna adresi |
| **Kriptografi** | secp256k1 ECDSA (Düşük-S / RFC-6979 deterministik imza) + SHA-256 |

---

## 3. Genesis Arz Dağılımı (Blok #0 — Toplam 5.000.000 UNIVA)

Blok #0 mühürlendiği anda sabit arz aşağıdaki 3 Genesis tahsisine bölünür ve bir daha asla yeni coin basılmaz:

| Tahsis Sahibi | Miktar (UNIVA) | Oran |
|---|---|---|
| **Fatih Kaya** | 1.500.000,0 UNIVA | %30 |
| **Abdullah Kaya** | 1.500.000,0 UNIVA | %30 |
| **İnci Kaya** | 2.000.000,0 UNIVA | %40 |
| **Toplam Sabit Arz** | **5.000.000,0 UNIVA** | **%100** |

---

## 4. Ağ Nasıl Çalışır?

1. **İstemci-Taraflı Cüzdan ve İmza:**
   - Özel anahtarlar yalnızca kullanıcının cihazında veya şifreli yerel kasada (`PBKDF2-HMAC-SHA256`, 200.000 iterasyon + `SHA256-CTR-HMAC`) saklanır.
   - Sunucu/düğüm asla düz metin özel anahtar üretmez veya imzalama yapmaz.
2. **İşlem Doğrulama (Mempool):**
   - Her transfer işlemi secp256k1 ECDSA imzası, hesap `nonce` sırası, bakiye yeterliliği ve adres geçerliliği ile doğrulanır.
3. **Blok Mühürleme (PoA):**
   - Bekleyen işlemler olduğunda yetkili doğrulayıcı düğüm bloğu oluşturur, blok özetini (`hash`) kendi ECDSA özel anahtarıyla imzalar ve P2P ağına yayınlar.
   - Diğer düğümler hem işlemlerin kullanıcı imzasını hem de bloğun yetkili doğrulayıcı imzasını kontrol ederek zincire ekler.
4. **Dış Cüzdan Entegrasyonu (MetaMask / Trust Wallet):**
   - MetaMask ve Trust Wallet yalnızca `0x...` EVM adreslerini okuyabildiği için, UNIVA düğümü standart **EVM JSON-RPC (`/rpc`, Chain ID: `210001`)** sunar.
   - Aynı secp256k1 anahtar çiftinden türetilen `0x...` ayna adresi ile dış cüzdanlar doğrudan UNIVA L1 bakiyesini okuyabilir ve işlem yapabilir; UNIVA kendi arayüzünde ise **`univa...` (30 karakter)** yerel formatı kullanılır.

---

## 5. Güvenlik İlkeleri

- **Sıfır Düz Metin Anahtar:** `univa_wallet.json` gibi şifresiz anahtar dosyaları kullanılmaz; kurulum `setup_genesis.py` ile şifreli kasalar (`vaults/*.enc.json`) üretir.
- **Sahte Köprü Koruması:** Harici ağlardan doğrulamasız işlem hash’i ile bakiye yazdırma ve karşılıksız çekim uç noktaları kapalıdır.
- **P2P Replay & Sybil Koruması:** Tüm P2P mesajları ECDSA imzalıdır, `±120s` zaman penceresi, nonce tekilliği ve eş/alt-ağ limitleri ile korunur.
- **Atomik Kalıcılık:** Zincir durumu `.tmp` + `os.replace` ve `.bak` yedeği ile yazılır; SQLite WAL yalnızca hızlı okuma indeksi olarak kullanılır.
