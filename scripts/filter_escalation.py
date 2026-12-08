# -*- coding: utf-8 -*-
"""فلتر التصعيد: الفرص المقصورة على دولة مش مصر تفضل في الكتالوج بس متتصعدش في التقارير.
وكمان تصحيح الأولوية: كلمة أفريقيا لوحدها مش تخلي الفرصة عالية."""
import json
import os
import re

COUNTRIES = [
    "united kingdom", "uk", "england", "scotland", "india", "canada", "united states",
    "usa", "australia", "germany", "france", "netherlands", "sweden", "norway",
    "denmark", "finland", "japan", "china", "brazil", "mexico", "pakistan",
    "bangladesh", "indonesia", "philippines", "vietnam", "turkey", "iran", "kenya",
    "nigeria", "south africa", "ghana", "uganda", "tanzania", "rwanda", "ethiopia",
    "senegal", "morocco", "tunisia", "algeria", "jordan", "lebanon", "iraq",
    "saudi arabia", "uae", "united arab emirates", "qatar", "kuwait", "switzerland",
    "italy", "spain", "ireland", "new zealand", "singapore", "malaysia",
]
BROAD = re.compile(r"(international|worldwide|global|developing|africa|any country|students from)", re.I)


def blocked(item):
    region = str(item.get("region") or "")
    if region.startswith("دولة:") and "مصر" not in region:
        return True
    restricted = item.get("restricted_to") or []
    if restricted and not any("مصر" in str(c) for c in restricted):
        return True
    title = str(item.get("title") or "").lower()
    if "egypt" not in title and not BROAD.search(title):
        for name in COUNTRIES:
            if re.search(r"\b(?:in|of|for)\s+" + re.escape(name) + r"\b", title):
                return True
    paren = re.search(r"\(([^)]{2,60})\)", title)
    if paren and "egypt" not in paren.group(1):
        for name in COUNTRIES:
            if re.search(r"\b" + re.escape(name) + r"\b", paren.group(1)):
                return True
    return False


def priority(item):
    region = str(item.get("region") or "")
    score = item.get("score", 0) or 0
    if item.get("restricted_to") or blocked(item):
        return "منخفضة"
    if item.get("age_limit") and item["age_limit"] < 40:
        return "منخفضة"
    if item.get("category") == "ai" and not region.startswith("دولة:"):
        return "عالية"
    if region == "مصر":
        return "عالية" if score >= 4 else "متوسطة"
    if region in ("الشرق الأوسط", "دول نامية"):
        return "عالية" if score >= 7 else "متوسطة"
    if region == "أفريقيا":
        return "متوسطة" if score >= 6 else "منخفضة"
    if region.startswith("دولة:"):
        return "منخفضة"
    return "متوسطة" if score >= 6 else "منخفضة"


def main():
    data_dir = os.environ.get("DATA_DIR", "data")
    for name in ("funding.json", "new_items.json"):
        path = os.path.join(data_dir, name)
        if not os.path.exists(path):
            print(name, "مش موجود")
            continue
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        items = doc.get("items", [])
        for it in items:
            it["priority"] = priority(it)
        if name == "new_items.json":
            items = [it for it in items if not blocked(it)]
            doc["items"] = items
            doc["count"] = len(items)
        else:
            doc["new_count"] = sum(1 for it in items if it.get("is_new") and not blocked(it))
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print(name, "تم:", len(items))


if __name__ == "__main__":
    main()
