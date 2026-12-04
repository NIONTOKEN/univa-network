"""
UNIVA Network - Telegram Mini App Bot (Universal Lightweight Runner)
===================================================================
Python 3.14+ tam uyumlu, sifir harici kutuphane bagimliligi.
Telegram WebApp Mini App + /start komutu ve buton yonetimi.
"""

import urllib.request
import json
import time
import sys

BOT_TOKEN = "9078631819:AAFc2foI-f1EP4t3Gov07qmrVwEbOUpy0zA"
WEBAPP_URL = "https://univa-network-l1.vercel.app"
API_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"

def api_call(method, payload=None):
    url = f"{API_BASE}/{method}"
    headers = {"Content-Type": "application/json"}
    data = json.dumps(payload).encode("utf-8") if payload else None
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"[BOT API ERROR] {method}: {e}", file=sys.stderr)
        return None

def get_webapp_url():
    base = WEBAPP_URL
    try:
        with open("public_url.txt", "r", encoding="utf-8") as f:
            pub = f.read().strip()
            if pub.startswith("https://"):
                return f"{base}?node={pub}"
    except Exception:
        pass
    return base

def send_welcome(chat_id, first_name, lang="en", ref_code=""):
    app_url = get_webapp_url()
    is_tr = str(lang or "").lower().startswith("tr")
    if is_tr:
        welcome_text = (
            f"👋 **Merhaba {first_name}!**\n\n"
            "🌐 **UNIVA Network v5.0 Resmi Cüzdan & Topluluk Botuna Hoş Geldiniz.**\n\n"
            "⚡ **Egemen Layer 1 Blokzincir (PoA)**\n"
            "💎 **5.000.000 UNIVA Sabit Arz (Sıfır Enflasyon)**\n"
            "🔒 **Kurucu & Ekip Payları Zincir İçi Zaman Kilitli (6 Ay + 2 Ayda 1)**\n"
            "🔗 **Ethereum / EVM Uyumlu RPC (Chain ID: 210001)**\n\n"
            "Cüzdanınızı açmak, QR ile transfer yapmak veya token dağılımını incelemek için aşağıdaki butona dokunun! 👇"
        )
        btn_app = "🚀 UNIVA Cüzdanını Aç"
        btn_about = "ℹ️ Biz Kimiz & Vizyon"
    else:
        welcome_text = (
            f"👋 **Hello {first_name}!**\n\n"
            "🌐 **Welcome to the Official UNIVA Network v5.0 Wallet & Community Bot.**\n\n"
            "⚡ **Sovereign Layer 1 Blockchain (PoA)**\n"
            "💎 **5,000,000 UNIVA Fixed Supply (Zero Inflation)**\n"
            "🔒 **Founder & Team Vesting Enforced On-Chain (6m Cliff + 2m Steps)**\n"
            "🔗 **Ethereum / EVM Compatible RPC (Chain ID: 210001)**\n\n"
            "Tap below to open your wallet, send/receive via QR, or explore the network! 👇"
        )
        btn_app = "🚀 Open UNIVA Wallet"
        btn_about = "ℹ️ About UNIVA"

    game_url = app_url.replace("?node=", "/game.html?node=") if "?node=" in app_url else f"{app_url}/game.html"
    if ref_code:
        sep = "&" if "?" in game_url else "?"
        game_url = f"{game_url}{sep}ref={ref_code}"
    reply_markup = {
        "inline_keyboard": [
            [{"text": btn_app, "web_app": {"url": app_url}}],
            [{"text": "🎮 UNIVA Arena (100K Ödül)" if is_tr else "🎮 UNIVA Arena (100K Pool)", "web_app": {"url": game_url}}],
            [{"text": btn_about, "callback_data": f"about:{'tr' if is_tr else 'en'}"}],
        ]
    }
    return api_call("sendMessage", {
        "chat_id": chat_id,
        "text": welcome_text,
        "parse_mode": "Markdown",
        "reply_markup": reply_markup,
    })


def send_about(chat_id, lang="en"):
    is_tr = str(lang or "").lower().startswith("tr")
    if is_tr:
        about_text = (
            "🏛️ **UNIVA Network — Biz Kimiz & Amacımız**\n\n"
            "UNIVA, karmaşık madencilik ve enflasyon yükü olmadan **5.000.000 sabit arzla** "
            "tasarlanmış bağımsız bir Layer 1 blokzinciridir.\n\n"
            "• **Şeffaf Dağılım (9 Genesis Kasası):** Ön Satış %20, Likidite %20, Vakıf %18, "
            "Kurucu %15, Borsa %10, Ekip %10, Airdrop %3, TG Oyunu %2, Pazarlama %2.\n"
            "• **Kilitli Güvenlik:** Kurucu ve Ekip payları ilk 6 ay tamamen kilitlidir; ardından her 2 ayda 1/6 açılır.\n"
            "• **Web3 Uyumlu:** Yerel `univa...` adresi + MetaMask/Trust Wallet için `0x...` EVM RPC (Chain ID: 210001)."
        )
    else:
        about_text = (
            "🏛️ **UNIVA Network — Who We Are & Mission**\n\n"
            "UNIVA is an independent Layer 1 blockchain built with a **5,000,000 fixed supply** "
            "and zero inflation — no mining, no staking complexity.\n\n"
            "• **Transparent 9-Vault Genesis:** Presale 20%, Liquidity 20%, Foundation 18%, "
            "Founder 15%, Exchange 10%, Team 10%, Airdrop 3%, TG Game 2%, Marketing 2%.\n"
            "• **On-Chain Vesting:** Founder & Team allocations are locked for 6 months, then unlock 1/6 every 2 months.\n"
            "• **Web3 Ready:** Native `univa...` addresses + EVM JSON-RPC (`Chain ID: 210001`) for MetaMask & Trust Wallet."
        )
    return api_call("sendMessage", {"chat_id": chat_id, "text": about_text, "parse_mode": "Markdown"})

def main():
    print(f"[UNIVA TELEGRAM BOT] Baslatiliyor... Token: {BOT_TOKEN[:10]}...")
    me = None
    while not me or not me.get("ok"):
        me = api_call("getMe")
        if not me or not me.get("ok"):
            print("[UYARI] Telegram API baglantisi bekleniyor, 5 sn sonra tekrar denenecek...")
            time.sleep(5)

    bot_info = me["result"]
    print(f"[UNIVA TELEGRAM BOT] Aktif: @{bot_info.get('username')} ({bot_info.get('first_name')})")

    # Set Menu Button
    api_call("setChatMenuButton", {
        "menu_button": {
            "type": "web_app",
            "text": "🚀 UNIVA Cüzdan",
            "web_app": {"url": get_webapp_url()}
        }
    })

    offset = 0
    print("[UNIVA TELEGRAM BOT] Mesaj dinleme moduna gecildi...")
    while True:
        try:
            updates = api_call("getUpdates", {"offset": offset, "timeout": 20})
            if updates and updates.get("ok"):
                for u in updates.get("result", []):
                    offset = u["update_id"] + 1
                    cb = u.get("callback_query")
                    if cb:
                        cb_data = cb.get("data", "")
                        cb_chat = cb.get("message", {}).get("chat", {}).get("id")
                        api_call("answerCallbackQuery", {"callback_query_id": cb.get("id")})
                        if cb_data.startswith("about:") and cb_chat:
                            send_about(cb_chat, cb_data.split(":", 1)[1])
                        continue
                    msg = u.get("message")
                    if not msg:
                        continue
                    text = msg.get("text", "")
                    chat = msg.get("chat", {})
                    chat_id = chat.get("id")
                    user_obj = msg.get("from", {})
                    first_name = user_obj.get("first_name", "User")
                    lang = user_obj.get("language_code", "en")

                    if text.startswith("/start"):
                        parts = text.split(maxsplit=1)
                        ref_code = ""
                        if len(parts) > 1 and parts[1].startswith("ref_"):
                            ref_code = parts[1][4:].strip()
                        send_welcome(chat_id, first_name, lang=lang, ref_code=ref_code)
                    elif text.startswith("/about") or text.startswith("/bizkimiz"):
                        send_about(chat_id, lang=lang)
            time.sleep(1)
        except KeyboardInterrupt:
            print("Bot durduruldu.")
            break
        except Exception as e:
            print(f"[HATA] Döngü hatası: {e}")
            time.sleep(3)

if __name__ == "__main__":
    main()
