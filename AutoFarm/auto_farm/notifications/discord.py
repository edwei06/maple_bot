"""Discord Webhook 通知 — 使用 urllib（不需額外安裝套件）。

使用方式：
    from auto_farm.notifications.discord import send_discord_notification
    send_discord_notification("https://discord.com/api/webhooks/...", "Bot 已回城")

Webhook 建立方式：
    Discord 頻道設定 → 整合 → Webhook → 新增 Webhook → 複製 Webhook URL
"""

import json
import urllib.request
import urllib.error


def send_discord_notification(webhook_url: str, message: str) -> bool:
    """發送訊息到 Discord Webhook。

    Args:
        webhook_url: Discord Webhook URL
        message: 要發送的文字訊息

    Returns:
        True 表示發送成功，False 表示失敗
    """
    if not webhook_url:
        return False

    try:
        payload = json.dumps({"content": message}).encode("utf-8")
        req = urllib.request.Request(
            webhook_url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return 200 <= resp.status < 300
    except urllib.error.HTTPError as e:
        print(f"[Discord] HTTP 錯誤 {e.code}: {e.reason}")
        return False
    except urllib.error.URLError as e:
        print(f"[Discord] 連線錯誤: {e.reason}")
        return False
    except Exception as e:
        print(f"[Discord] 通知發送失敗: {e}")
        return False
