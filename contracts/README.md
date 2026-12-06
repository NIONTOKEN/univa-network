# UNIVA Wrapped Token (`wUNIVA`) & Uniswap / PancakeSwap Likidite Rehberi

## 1. Kontrat Özeti
- **Dosya:** `contracts/WrappedUNIVA.sol`
- **Standart:** ERC-20 / BEP-20 (Sıfır dış import, Remix IDE'de doğrudan derlenir)
- **Maksimum Arz (`MAX_SUPPLY`):** `5,000,000 wUNIVA` (UNIVA L1 sabit arzıyla birebir sınırlı)
- **Güvenlik:** `Ownable2Step` (iki adımlı sahiplik devri), `mintByBridge` (1:1 L1 kasa karşılığı), `burnForL1`

## 2. Base / Ethereum / BSC Üzerine Deploy (Remix IDE)
1. [remix.ethereum.org](https://remix.ethereum.org/) adresini açın ve `WrappedUNIVA.sol` dosyasını oluşturup yapıştırın.
2. **Solidity Compiler** sekmesinden `0.8.20` (veya üzeri) ile **Compile** edin.
3. **Deploy & Run Transactions** sekmesinde:
   - **Environment:** `Injected Provider - MetaMask` (veya OKX Wallet) seçin ve cüzdanınızda **Base**, **Arbitrum**, **Ethereum** veya **BNB Smart Chain** ağını seçin.
   - `initialOwner` kutusuna kendi `0x...` yönetici adresinizi yazıp **Deploy** butonuna basın.
4. Deploy edilen kontratta `mintByBridge(yourAddress, amountWei)` çağırarak UNIVA L1 `liquidity` kasasında kilitlediğiniz miktar kadar `wUNIVA` basın (ör. `100000000000000000000000` = `100,000 wUNIVA`).

## 3. Uniswap V3 (Base / Arbitrum / Ethereum) Havuz Açma
1. [app.uniswap.org/pools](https://app.uniswap.org/pools) → **New Position**.
2. İlk token olarak deploy ettiğiniz `wUNIVA` kontrat adresini yapıştırın, ikinci token olarak **USDT** veya **USDC** seçin.
3. Fee Tier olarak **0.3%** (veya **1%**) seçip başlangıç fiyatını belirleyin (ör. `100,000 wUNIVA` + `10,000 USDT` → `1 wUNIVA = 0.10 USDT`).
4. **Approve** ve **Add Liquidity** işlemlerini onaylayın.
