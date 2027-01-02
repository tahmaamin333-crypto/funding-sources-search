# -*- coding: utf-8 -*-
"""فلتر التصعيد: الفرص المقصورة على دولة مش مصر تفضل في الكتالوج بس متتصعدش في التقارير.
وكمان تصحيح الأولوية: كلمة أفريقيا لوحدها مش تخلي الفرصة عالية."""
import json
import os
import re

COUNTRIES = [
    "united kingdom", "uk", "england", "scotland", "ukraine", "india", "canada", "united states",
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
    if (region.startswith("دولة:") or region.startswith("منطقة:")) and "مصر" not in region:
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


FIELD = re.compile(
    r"(software|developer|developers|programming|coding|code|hackathon|tech|technology|"
    r"digital|data|ai\b|artificial intelligence|machine learning|cloud|api\b|open source|"
    r"startup|start-up|entrepreneur|small business|incubator|accelerator|"
    r"education|edtech|student|students|school|teacher|teaching|learning|scholarship|"
    r"fellowship|curriculum|stem\b|"
    r"energy|solar|renewable|climate|cleantech|electricity|power|grid|"
    r"تكنولوجيا|برمجة|تعليم|طاقة|شمسي|شمسية|ريادة|شركات ناشئة|مسرعة|حاضنة|"
    r"مدارس|جامعات|اشتراكات|أرصدة|ذكاء اصطناعي)", re.I)
MONEY = re.compile(
    r"(grant|funding|credits|award|prize|stipend|cash|usd|\\$|أرصدة|تمويل|منحة|جائزة)", re.I)
OFF_FIELD = re.compile(
    r"(artistic|arts?\b|art\b|artists?|culture|cultural|theatre|theater|music|"
    r"poetry|poets?|literary|writers?|film|filmmakers?|"
    r"journalis|journalists?|media\b|media studies|leukemia|leukaemia|cancer|medical|clinical|nurs|"
    r"judicial|justice|"
    r"\bphoto\w*|\blaw\b|\blaws\b|\blegal\b|\bjuris\w*|"
    r"sport|athlet|biodiversity|conservation|wildlife|heritage|archaeolog|theolog|"
    r"agricultur|farming|livestock|sanitation|water supply)", re.I)
LISTICLE = re.compile(
    r"(\bnew\s+(scholarships?|grants?|fellowships?|opportunit\w*)\b|"
    r"(scholarships?|grants?|fellowships?)\s+in\s+[^.]{0,60}(?:,\s*[^,.]{2,25}){1,}|"
    r"\btop\s*\d+\+?|\bbest\s+\d+|\b\d+\+\s*(scholarships?|grants?|fellowships?|opportunit)|"
    r"(scholarships?|grants?|fellowships?)\s+in\s+[a-z ]{2,25}\s+for\s+international\s+students|"
    r"\b(list of|roundup|directory of|guide to|how to apply)\b|"
    r"\b\d+\s+(international|global|best|top)\b|"
    r"قائمة|أفضل\s*\d+|دليل\s+(المنح|الفرص)|لستة)", re.I)

ARTICLE_URL = re.compile(
    r"(/how-to-apply/|/how-to-write/|/category/|/cat/|/tag/|/author/|/page/\d+|"
    r"/articles?-|\?s=)", re.I)

ORG_ONLY = re.compile(
    r"(applications?\s+(?:from|are\s+open\s+to|must\s+come\s+from)\s+(?:registered\s+)?"
    r"(?:organi[sz]ations?|institutions?|universities|ngos?|consorti(?:um|a)))"
    r"|((?:organi[sz]ations?|institutions?|universities|ngos?)\s+(?:only|are\s+eligible|can\s+apply|are\s+invited))"
    r"|(consortium\s+of|partnership\s+of\s+(?:organi[sz]ations?|institutions?))"
    r"|(must\s+be\s+(?:a\s+)?(?:registered|accredited)\s+(?:organi[sz]ation|institution|ngo|university))"
    r"|\bfor\s+research\s+institutions?\b|\bresearch\s+institutions?\s+only\b"
    r"|(مقدمة\s+من\s+(?:مؤسسة|منظمة|جامعة))|(للمؤسسات\s+فقط)|(للمنظمات\s+فقط)", re.I)

INDIVIDUAL = re.compile(
    r"(individuals?|fellows?|fellowship|researchers?|scholars?|students?|candidates?|"
    r"entrepreneurs?|founders?|startups?|start-ups?|smes?|small businesses?|developers?|"
    r"young professionals?|applicants?|writers?|journalists?|artists?|أفراد)", re.I)


STUDENT_REQ = re.compile(
    r"\b(ph\.?d|doctoral|doctorate|post-?doc(?:toral)?)\b"
    r"|\b(undergraduates?|bachelor['\u2019]?s?|master['\u2019]?s|msc|mba|postgraduates?|graduates?)\b"
    r"|\b(MSc|MBA|MS\s+in|MA\s+in|MPhil)\b|\bmaster\s+of\b"
    r"|\b(teenagers?|high\s+school|secondary\s+school)\b"
    r"|\b(?:currently|current)\s+enrol+ed\b|\benrol+ed\s+(?:in|at)\b"
    r"|\b(students?\s+only|for\s+(?:[a-z-]+\s+){0,3}students?|open\s+to\s+students|university\s+students?|college\s+students?)\b"
    r"|\bpost-?secondary\b|\bstudent\s+(?:builder|group|leaders?)\b"
    r"|\b(graduation\s+year|class\s+of\s+\d{4}|final[- ]year\s+students?)\b"
    r"|\bmust\s+(?:be|hold|have)\s+(?:a\s+)?(?:bachelor|master|phd|degree)\b"
    r"|(قيد جامعي|سنة التخرج|طالب جامعي|طلبة جامعات)", re.I)

UNI_SCHOLARSHIP = re.compile(
    r"\b(universit(?:y|ies)|college|school\s+of|business\s+school)\b[^.]{0,80}"
    r"\b(scholarships?|tuition|studentships?)\b"
    r"|\b(scholarships?|tuition\s+fees?|studentships?)\b[^.]{0,80}"
    r"\b(universit(?:y|ies)|college)\b", re.I)

NETWORK_REQ = re.compile(
    r"\b(network\s+partner|partner\s+organi[sz]ation|members?\s+only|open\s+to\s+members"
    r"|must\s+be\s+a\s+member|alumni\s+of|affiliated\s+(?:with|to)\s+(?:a\s+)?(?:partner|network))\b"
    r"|(شبكة الشركاء|أعضاء فقط)", re.I)


def actionable(item):
    """باب تقديم حقيقي ولا مقال/صفحة تجميع؟ (قاعدة أمين: لينك تقديم بموعد = تفضل، مقال = تتشال)"""
    title = str(item.get("title") or "")
    url = str(item.get("url") or "")
    if LISTICLE.search(title) or ARTICLE_URL.search(url):
        return False
    text = " ".join([title, str(item.get("eligible") or ""), str(item.get("requirements") or "")])
    if ORG_ONLY.search(text) and not INDIVIDUAL.search(text):
        return False
    return True


CATS = ("ai", "tech", "education", "energy", "edtech")


ENTRE = re.compile(
    r"(entrepreneur|startup|start-up|enterprise|small business|"
    r"ريادة|شركة ناشئة|شركات ناشئة|مشروع صغير|مشاريع صغيرة)", re.I)


def relevant(item):
    """هل الفرصة في مجال يهم أمين؟ تكنولوجيا/تعليم/طاقة/ريادة أعمال ومشاريع صغيرة رقمية.
    استثناء: مجال عام بس فيها فلوس أو أرصدة حقيقية ومصر مؤهلة — تفضل تتصعد.
    فلتر «خارج المجال» بيبص على العنوان والتصنيف بس — الملخص بيذكر قطاعات تانية كأمثلة
    (زي «قطاعات منها الزراعة») فكان بيضيّع فرص كبيرة. لو العنوان فيه ريادة/startup بيعدي."""
    title = str(item.get("title") or "")
    category = str(item.get("category") or "") + " " + str(item.get("support_type") or "")
    if OFF_FIELD.search(title + " " + category) and not ENTRE.search(title):
        return False
    if str(item.get("category") or "") in CATS:
        return True
    if str(item.get("region") or "") == "مصر":
        return True
    if FIELD.search(title):
        return True
    tags = " ".join(str(t) for t in (item.get("tags") or []))
    if FIELD.search(tags) and not OFF_FIELD.search(tags):
        return True
    if MONEY.search(title) and not blocked(item):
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


def norm_title(title):
    """تطبيع العنوان عشان نعرف الفرص المكررة: حروف صغيرة، مسافات واحدة، ونفس الكلمات الزيادة في الأول والآخر."""
    s = str(title or "").lower()
    s = re.sub(r"[^0-9a-z\u0600-\u06FF]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(apply now|apply for|apply to|call for applications?|applications invited for)\b[:\s]*", "", s)
    s = re.sub(r"\b(apply|program|programme|funded)\s*$", "", s).strip()
    return s


DUPES_FILE = os.path.join(os.environ.get("DATA_DIR", "data"), "duplicate_of.json")


def manual_dupes():
    """خريطة تكرار يدوية: لينك الفرصة المكررة -> لينك الفرصة الأصلية اللي تفضل في التصعيد."""
    try:
        with open(DUPES_FILE, encoding="utf-8") as f:
            return (json.load(f) or {}).get("duplicate_of") or {}
    except (OSError, ValueError):
        return {}


def mark_manual_dupes(items):
    """تطبيق خريطة التكرار اليدوية: المكرر يتعلّم duplicate_of ومش بيتصعد، وأصله بيفضل."""
    dupes = manual_dupes()
    if not dupes:
        return
    by_url = {str(it.get("url") or "").strip(): it for it in items}
    for drop_url, keep_url in dupes.items():
        drop = by_url.get(str(drop_url).strip())
        keep = by_url.get(str(keep_url).strip())
        if drop is None or keep is None:
            continue
        drop["duplicate_of"] = keep.get("id")
        drop["escalatable"] = False


def dedupe(items):
    """نفس الفرصة بعنوان متطابق بعد التطبيع تتحسب مرة واحدة: الأقوى سكور يفضل والباقي يتعلّم duplicate_of."""
    seen = {}
    for it in items:
        key = norm_title(it.get("title"))
        if not key:
            continue
        first = seen.get(key)
        if first is None:
            seen[key] = it
            continue
        keep, drop = (it, first) if (it.get("score") or 0) > (first.get("score") or 0) else (first, it)
        if keep is not drop:
            seen[key] = keep
            drop["duplicate_of"] = keep.get("id")
            drop["escalatable"] = False


AMIN_AGE = 43
BLOCKED_FILE = os.path.join(os.environ.get("DATA_DIR", "data"), "blocked.json")


def blocked_map():
    """حجب يدوي للتصعيد: لينك الفرصة -> السبب والتاريخ."""
    try:
        with open(BLOCKED_FILE, encoding="utf-8") as f:
            return (json.load(f) or {}).get("blocked") or {}
    except (OSError, ValueError):
        return {}


def block_missing_deadline(items):
    """أي فرصة من غير موعد تقديم صريح في المقال تتسجل في blocked.json بسبب «بدون موعد».
    البرامج الدائمة (kind مش «فرصة») مستثناة لأنها مش بتفتح وتقفل بموعد."""
    try:
        with open(BLOCKED_FILE, encoding="utf-8") as f:
            doc = json.load(f) or {}
    except (OSError, ValueError):
        doc = {}
    blocked = doc.get("blocked")
    if not isinstance(blocked, dict):
        blocked = {}
    added = 0
    for it in items:
        if str(it.get("kind") or "") != "فرصة":
            continue
        if str(it.get("deadline") or "").strip():
            continue
        url = str(it.get("url") or "").strip()
        if not url or url in blocked:
            continue
        blocked[url] = {"reason": "بدون موعد: مفيش موعد تقديم مكتوب صريح في المقال", "date": TODAY}
        it["blocked_reason"] = blocked[url]["reason"]
        added += 1
    if added:
        doc["blocked"] = blocked
        doc["note"] = ("حجب التصعيد: الفرص اللي مش مناسبة لأمين نهائيًا "
                       "(مش فردية، أو مقصورة على منطقة تانية، أو بدون موعد صريح) مع السبب والتاريخ.")
        with open(BLOCKED_FILE, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
    return added


MANUAL_BLOCKS = {
    "https://www.afterschoolafrica.com/124522/teach-for-all-inclusive-education-fellowship":
        "مقيّد بشبكة Teach For All (مشارك/خريج برنامج شريك) — أمين مش عضو",
    "https://opportunitydesk.org/2026/12/29/commonwealth-young-leaders-fellowship-2027":
        "سقف السن تحت 35 سنة + المتقدم بيتحمل تكاليف السفر — أمين 43 ومخالف شرط التكلفة صفر",
    "https://www2.fundsforngos.org/fellowships/apply-for-flight-funding-to-strengthen-foundational-learning-cote-divoire":
        "عقد استشارات لفريق في كوت ديفوار — محتاج كيان وفريق ومكان، مش فرد",
    "https://www2.fundsforngos.org/fellowships/open-call-global-north-fellowships-2027":
        "لطلبة بكالوريوس/دراسات عليا من دول الشمال العالمي — أمين مش طالب ومش من هناك",
    "https://www2.fundsforngos.org/community-development-2/call-for-projects-kbf-africa-prize-2027-2028":
        "للمنظمات الأفريقية بس (اتنقلت لتاب «محتاجة كيان») — أمين معندوش كيان",
}


def block_student_network(items):
    """قاعدة أمين: أي برنامج بيطلب قيد جامعي حالي أو دكتوراه أو سنة تخرج معينة،
    أو مقيّد بشبكة أو عضوية (زي Teach For All)، يتحسب مش مؤهل من الأول وميتعدّاش.
    بيتسجل في blocked.json بالسبب عشان ميتعادش مراجعته كل دورة."""
    try:
        with open(BLOCKED_FILE, encoding="utf-8") as f:
            doc = json.load(f) or {}
    except (OSError, ValueError):
        doc = {}
    blocked = doc.get("blocked")
    if not isinstance(blocked, dict):
        blocked = {}
    added = 0
    for it in items:
        url = str(it.get("url") or "").strip()
        if not url or url in blocked:
            continue
        text = " ".join([str(it.get("title") or ""), str(it.get("eligible") or ""),
                         str(it.get("requirements") or "")])
        reason = MANUAL_BLOCKS.get(url)
        if reason:
            blocked[url] = {"reason": reason, "date": TODAY}
            it["blocked_reason"] = reason
            added += 1
            continue
        title = str(it.get("title") or "")
        if STUDENT_REQ.search(text) or UNI_SCHOLARSHIP.search(title):
            reason = "قيد جامعي/دكتوراه أو سنة تخرج — أمين مش طالب"
        elif NETWORK_REQ.search(text):
            reason = "مقيّد بشبكة أو عضوية — أمين مش عضو"
        if not reason:
            continue
        blocked[url] = {"reason": reason, "date": TODAY}
        it["blocked_reason"] = reason
        added += 1
    if added:
        doc["blocked"] = blocked
        with open(BLOCKED_FILE, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
    return added


def escalatable(item):
    """اللي يستاهل يوصل لأمين: مش مقصور على دولة تانية، في مجاله، عنده موعد جاي، ولينكه باب تقديم مش مقال."""
    if str(item.get("url") or "").strip() in blocked_map():
        return False
    age = item.get("age_limit")
    if age and int(age) < AMIN_AGE:
        return False
    if item.get("min_age") and int(item["min_age"]) > AMIN_AGE:
        return False
    if str(item.get("applicant_type") or "") == "منظمة":
        return False
    return (not blocked(item) and relevant(item)
            and str(item.get("deadline") or "") >= TODAY
            and actionable(item))


TODAY = __import__("datetime").date.today().isoformat()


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
        added_sn = block_student_network(items)
        if added_sn:
            print("blocked.json: اتضاف", added_sn, "فرصة بقيد جامعي أو عضوية")
        for it in items:
            it["escalatable"] = escalatable(it)
            reason = blocked_map().get(str(it.get("url") or "").strip())
            if reason:
                it["blocked_reason"] = reason.get("reason") if isinstance(reason, dict) else str(reason)
        added = block_missing_deadline(items)
        if added:
            print("blocked.json: اتضاف", added, "فرصة بدون موعد صريح")
        mark_manual_dupes(items)
        dedupe(items)
        if name == "new_items.json":
            items = [it for it in items if it["escalatable"]]
            doc["items"] = items
            doc["count"] = len(items)
        else:
            doc["new_count"] = sum(1 for it in items if it.get("is_new") and it["escalatable"])
            doc["escalatable_count"] = sum(1 for it in items if it["escalatable"])
        with open(path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print(name, "تم:", len(items))


if __name__ == "__main__":
    main()
