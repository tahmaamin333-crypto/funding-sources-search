#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""إشعار تليجرام اختياري: يبعت الفرص الجديدة من data/new_items.json.

محتاج سيكرتين في الريبو: TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID.
لو مش موجودين السكربت بيخرج من غير أي مشكلة.
"""
import json
import os
import sys
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_ITEMS = 10


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        print("مفيش توكن تليجرام — تخطي")
        return 0
    try:
        with open(os.path.join(ROOT, "data", "new_items.json"), encoding="utf-8") as f:
            items = json.load(f).get("items", [])
    except FileNotFoundError:
        return 0
    pick = [i for i in items if i.get("priority") in ("عالية", "متوسطة")]
    if not pick:
        print("مفيش جديد مناسب")
        return 0
    lines = [f"فرص تمويل جديدة ({len(pick)}):", ""]
    for it in pick[:MAX_ITEMS]:
        dl = f" — آخر موعد {it['deadline']}" if it.get("deadline") else ""
        lines.append(f"• {it['title']}{dl}\n{it['url']}")
    text = "\n".join(lines)[:3900]
    data = urllib.parse.urlencode({
        "chat_id": chat, "text": text, "disable_web_page_preview": "true",
    }).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    with urllib.request.urlopen(req, timeout=20) as r:
        print("تليجرام:", r.status)
    return 0


if __name__ == "__main__":
    sys.exit(main())
