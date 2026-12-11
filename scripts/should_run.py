#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""حارس الجدولة: يسمح بالتشغيل بس لو البيانات أقدم من المدة المسموحة.

بيرفع run=true/false في GITHUB_OUTPUT، وباقي الخطوات بتشتغل على الشرط ده.
الهدف: محاولات متكررة كل ربع ساعة، والبحث الفعلي بيحصل مرة كل ~٣ ساعات.
"""
import datetime
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STALE_MINUTES = int(os.environ.get("STALE_MINUTES", "165"))
FORCE = os.environ.get("FORCE", "").strip().lower() in ("1", "true", "yes")


def last_update():
    path = os.path.join(ROOT, "data", "funding.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:  # ملف ناقص أو مش موجود
        print("مش قادر أقرا funding.json: %s" % exc)
        return None
    value = data.get("updated_at")
    if not value:
        return None
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        print("updated_at مش بصيغة معروفة: %s" % value)
        return None


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    lu = last_update()
    age = None if lu is None else (now - lu).total_seconds() / 60.0
    if FORCE:
        run = True
        reason = "تشغيل إجباري (force)"
    elif lu is None:
        run = True
        reason = "مفيش updated_at"
    elif age >= STALE_MINUTES:
        run = True
        reason = "البيانات قديمة"
    else:
        run = False
        reason = "البيانات حديثة"
    print(
        "آخر تحديث: %s | العمر: %s دقيقة | الحد: %s دقيقة | %s | run=%s"
        % (lu, "?" if age is None else round(age, 1), STALE_MINUTES, reason, run)
    )
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write("run=%s\n" % ("true" if run else "false"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
