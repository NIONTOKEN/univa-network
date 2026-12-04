"""UNIVA v5.0 — Telegram Mini App Community Game Engine (PoA Seal Arena).

Backed by the dedicated `tg_game` Genesis Vault (2% = 100,000.0 UNIVA).
Features:
  - Official Telegram WebApp `initData` HMAC-SHA256 verification.
  - Timing-based PoA Seal Arena rounds with daily energy cap & anti-spam cooldown.
  - One-time social/streak tasks and referral bonus.
  - Rate-limited, pool-capped automatic UNIVA claim from `tg_game` vault.
"""
import hashlib
import hmac
import json
import os
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

POINTS_PER_UNIVA = 500          # 500 points = 1.0 UNIVA
MIN_CLAIM_UNIVA = 1.0
MAX_DAILY_CLAIM_UNIVA = 25.0
DAILY_ENERGY_MAX = 10
ROUND_COOLDOWN_SEC = 2.0
MAX_TG_GAME_POOL = 100_000.0


def verify_telegram_init_data(init_data: str, bot_token: str) -> Optional[Dict[str, Any]]:
    """Verify Telegram WebApp initData signature using HMAC-SHA256."""
    if not init_data or not bot_token:
        return None
    try:
        parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        recv_hash = parsed.pop("hash", "")
        if not recv_hash:
            return None
        data_check = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        calc_hash = hmac.new(secret_key, data_check.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc_hash, recv_hash):
            return None
        user_raw = parsed.get("user")
        if user_raw:
            return json.loads(user_raw)
        return {"id": "tg_verified"}
    except Exception:
        return None


class UnivaGameEngine:
    def __init__(self, state_path: Optional[str] = None):
        root = Path(__file__).resolve().parent.parent
        self.state_file = Path(state_path) if state_path else (root / "univa_game_state.json")
        self.tg_game_wallet = None
        self.bot_token = os.environ.get("UNIVA_TG_BOT_TOKEN", "").strip()
        if not self.bot_token:
            try:
                import telegram_bot
                self.bot_token = getattr(telegram_bot, "BOT_TOKEN", "")
            except Exception:
                self.bot_token = ""
        self.state = self._load_state()

    def _load_state(self) -> Dict[str, Any]:
        if self.state_file.exists():
            try:
                with open(self.state_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"players": {}, "total_univa_claimed": 0.0}

    def _save_state(self) -> None:
        tmp = str(self.state_file) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=2)
        os.replace(tmp, self.state_file)

    @staticmethod
    def _today_key() -> str:
        return time.strftime("%Y-%m-%d", time.gmtime())

    def _get_player(self, player_id: str, username: str = "Player") -> Dict[str, Any]:
        today = self._today_key()
        p = self.state["players"].setdefault(
            str(player_id),
            {
                "id": str(player_id),
                "username": username or f"User-{str(player_id)[-4:]}",
                "points": 0,
                "total_points": 0,
                "energy": DAILY_ENERGY_MAX,
                "last_day": today,
                "last_play_ts": 0.0,
                "claimed_univa": 0.0,
                "claimed_today": 0.0,
                "tasks_done": [],
                "referred_by": "",
                "referrals": 0,
            },
        )
        if p.get("last_day") != today:
            p["last_day"] = today
            p["energy"] = DAILY_ENERGY_MAX
            p["claimed_today"] = 0.0
        if username:
            p["username"] = username
        return p

    def get_player_state(self, player_id: str, username: str = "Player") -> Dict[str, Any]:
        p = self._get_player(player_id, username)
        top = sorted(
            self.state["players"].values(),
            key=lambda x: int(x.get("total_points", 0)),
            reverse=True,
        )[:10]
        leaderboard = [
            {
                "username": row.get("username", "User"),
                "total_points": int(row.get("total_points", 0)),
                "claimed_univa": float(row.get("claimed_univa", 0.0)),
            }
            for row in top
        ]
        return {
            "player": p,
            "points_per_univa": POINTS_PER_UNIVA,
            "min_claim_univa": MIN_CLAIM_UNIVA,
            "max_daily_claim_univa": MAX_DAILY_CLAIM_UNIVA,
            "pool_remaining_univa": round(max(0.0, MAX_TG_GAME_POOL - float(self.state.get("total_univa_claimed", 0.0))), 4),
            "auto_claim_active": self.tg_game_wallet is not None,
            "leaderboard": leaderboard,
        }

    def play_round(self, player_id: str, precision_score: int, username: str = "Player", ref_by: str = "") -> Dict[str, Any]:
        p = self._get_player(player_id, username)
        now = time.time()
        if now - float(p.get("last_play_ts", 0.0)) < ROUND_COOLDOWN_SEC:
            return {"success": False, "error": "Cok hizli! Lutfen 2 saniye bekleyin."}
        if int(p.get("energy", 0)) <= 0:
            return {"success": False, "error": "Gunluk enerjin bitti! Yarin tekrar yenilenir."}

        score = max(10, min(100, int(precision_score)))
        p["energy"] = int(p["energy"]) - 1
        p["points"] = int(p["points"]) + score
        p["total_points"] = int(p["total_points"]) + score
        p["last_play_ts"] = now

        # First-play referral reward
        if ref_by and not p.get("referred_by") and str(ref_by) != str(player_id) and str(ref_by) in self.state["players"]:
            p["referred_by"] = str(ref_by)
            rp = self.state["players"][str(ref_by)]
            rp["points"] = int(rp.get("points", 0)) + 150
            rp["total_points"] = int(rp.get("total_points", 0)) + 150
            rp["referrals"] = int(rp.get("referrals", 0)) + 1

        self._save_state()
        return {"success": True, "earned_points": score, "player": p}

    def complete_task(self, player_id: str, task_id: str, username: str = "Player") -> Dict[str, Any]:
        rewards = {"daily_checkin": 100, "join_telegram": 250}
        if task_id not in rewards:
            return {"success": False, "error": "Gecersiz gorev."}
        p = self._get_player(player_id, username)
        key = f"{task_id}:{self._today_key()}" if task_id == "daily_checkin" else task_id
        if key in p.get("tasks_done", []):
            return {"success": False, "error": "Bu gorev zaten tamamlandi."}
        pts = rewards[task_id]
        p.setdefault("tasks_done", []).append(key)
        p["points"] = int(p["points"]) + pts
        p["total_points"] = int(p["total_points"]) + pts
        self._save_state()
        return {"success": True, "earned_points": pts, "player": p}

    def claim_univa(self, player_id: str, univa_address: str, blockchain=None) -> Dict[str, Any]:
        from core.wallet import validate_address
        dest = (univa_address or "").strip()
        if not validate_address(dest):
            return {"success": False, "error": "Gecersiz UNIVA cuzdan adresi."}

        p = self._get_player(player_id)
        avail_univa = round(int(p.get("points", 0)) / POINTS_PER_UNIVA, 4)
        if avail_univa < MIN_CLAIM_UNIVA:
            return {"success": False, "error": f"Minimum cekim {MIN_CLAIM_UNIVA} UNIVA ({POINTS_PER_UNIVA} puan)."}

        daily_left = MAX_DAILY_CLAIM_UNIVA - float(p.get("claimed_today", 0.0))
        if daily_left <= 0:
            return {"success": False, "error": f"Gunluk maksimum cekim limitine ({MAX_DAILY_CLAIM_UNIVA} UNIVA) ulastiniz."}

        pool_left = MAX_TG_GAME_POOL - float(self.state.get("total_univa_claimed", 0.0))
        payout = round(min(avail_univa, daily_left, pool_left), 4)
        if payout < MIN_CLAIM_UNIVA:
            return {"success": False, "error": "Oyun odul havuzu yetersiz."}

        points_used = int(round(payout * POINTS_PER_UNIVA))
        l1_tx_id = None
        status = "QUEUED_MANUAL_PAYOUT"

        if blockchain is not None and self.tg_game_wallet is not None:
            if blockchain.get_balance(self.tg_game_wallet.address) + 1e-8 >= payout:
                tx = blockchain.create_transaction(self.tg_game_wallet, dest, payout, fee=0.0)
                if blockchain.add_transaction(tx):
                    l1_tx_id = tx["tx_id"]
                    status = "DISPATCHED_TO_MEMPOOL"

        p["points"] = max(0, int(p["points"]) - points_used)
        p["claimed_univa"] = round(float(p.get("claimed_univa", 0.0)) + payout, 4)
        p["claimed_today"] = round(float(p.get("claimed_today", 0.0)) + payout, 4)
        self.state["total_univa_claimed"] = round(float(self.state.get("total_univa_claimed", 0.0)) + payout, 4)
        self._save_state()
        return {
            "success": True,
            "payout_univa": payout,
            "univa_address": dest,
            "status": status,
            "l1_tx_id": l1_tx_id,
            "player": p,
        }
