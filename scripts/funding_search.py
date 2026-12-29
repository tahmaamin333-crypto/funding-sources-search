#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""البحث عن مصادر تمويل — يجمع فرص تمويل حقيقية من مصادر RSS/API ويتحقق من كل لينك.

قواعد صارمة:
- مفيش نتيجة من غير لينك حقيقي جاي من المصدر نفسه.
- اللينك بيتفحص قبل ما يتكتب (200/301 = شغال، 403/429 = الموقع بيمنع البوتات، 404/410 = يتشال).
- مفيش تواريخ ولا مواعيد تقديم مخترعة: التاريخ بيتاخد من المصدر، والموعد بيتستخرج من نص المنشور بس.
"""
import csv
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
REPORTS = os.path.join(ROOT, "reports")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/122.0 Safari/537.36")
NOW = datetime.now(timezone.utc)


class _Redirect308(urllib.request.HTTPRedirectHandler):
    """بايثون 3.10 مابيتبعش 308، ومواقع كتير بترد بيه."""

    def http_error_308(self, req, fp, code, msg, headers):
        loc = headers.get("location") or headers.get("uri")
        if not loc:
            return None
        target = urllib.parse.urljoin(req.full_url, loc)
        if target == req.full_url:
            return None
        new = urllib.request.Request(target, headers=dict(req.headers),
                                     method=req.get_method())
        return self.parent.open(new, timeout=req.timeout)


_OPENER = urllib.request.build_opener(_Redirect308)


def log(msg):
    print(msg, flush=True)


def fetch(url, timeout=25, attempts=2):
    last = None
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "application/rss+xml,application/atom+xml,application/xml,"
                          "application/json,text/html;q=0.9,*/*;q=0.8",
                "Accept-Language": "en,ar;q=0.8",
            })
            with _OPENER.open(req, timeout=timeout) as r:
                return r.status, r.headers.get("content-type", ""), r.read(3000000)
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("content-type", "") if e.headers else "", b""
        except Exception as e:  # network, TLS, timeout
            last = e
            time.sleep(1.5 * (i + 1))
    log(f"  ! فشل الاتصال: {url} ({last})")
    return 0, "", b""


TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


def clean(text, limit=600):
    if not text:
        return ""
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text)
    text = TAG_RE.sub(" ", text)
    text = html.unescape(text)
    text = WS_RE.sub(" ", text).strip()
    return text[:limit]


def parse_date(value):
    if not value:
        return None
    value = value.strip()
    fmts = ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z", "%Y-%m-%dT%H:%M:%S%z",
            "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d %b %Y", "%b %d, %Y")
    for f in fmts:
        try:
            dt = datetime.strptime(value, f)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue
    return None


MONTHS = {m.lower(): i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
MONTH_RE = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
DEADLINE_TRIGGER = (r"(?:deadline|application deadline|apply by|applications? (?:close|due|deadline)|"
                    r"closing date|closes on|last date|due date|submit by|نهاية التقديم|آخر موعد)")
DATE_PAT = (rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[/.]\d{{1,2}}[/.]\d{{2,4}}|"
            rf"\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTH_RE},?\s+\d{{4}}|{MONTH_RE}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}})")
DEADLINE_RE = re.compile(rf"{DEADLINE_TRIGGER}[^.\n]{{0,80}}?({DATE_PAT})", re.I)


def to_iso_date(raw):
    raw = raw.strip().rstrip(".,")
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})$", raw)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.match(r"(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})$", raw)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000
        if 1 <= d <= 31 and 1 <= mo <= 12:
            return f"{y:04d}-{mo:02d}-{d:02d}"
    m = re.search(rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+({MONTH_RE}),?\s+(\d{{4}})", raw, re.I)
    if m:
        return f"{int(m.group(3)):04d}-{MONTHS[m.group(2)[:3].lower()]:02d}-{int(m.group(1)):02d}"
    m = re.search(rf"({MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})", raw, re.I)
    if m:
        return f"{int(m.group(3)):04d}-{MONTHS[m.group(1)[:3].lower()]:02d}-{int(m.group(2)):02d}"
    return None


RANGE_RE = re.compile(rf"\s*(?:–|—|-|to|until|till)\s*({DATE_PAT})", re.I)


def extract_deadline(text, published_iso=None):
    """موعد التقديم لازم يكون مكتوب صريح في نص المقال.
    أي تاريخ بيساوي تاريخ النشر أو قبله بيتجاهل (ده تاريخ المقال مش موعد تقديم)."""
    if not text:
        return None
    for m in DEADLINE_RE.finditer(text):
        iso = to_iso_date(m.group(1))
        if not iso:
            continue
        # نطاق تقديم (من تاريخ لتاريخ): الموعد هو آخر تاريخ مش أوله
        tail = RANGE_RE.match(text, m.end())
        if tail:
            iso_end = to_iso_date(tail.group(1))
            if iso_end:
                iso = iso_end
        if published_iso and iso <= str(published_iso):
            continue
        try:
            d = datetime.strptime(iso, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if d < NOW - timedelta(days=120) or d > NOW + timedelta(days=900):
            continue
        return iso
    return None


# ---------- تصنيف الأهمية ----------
FUND_RE = re.compile(
    r"\b(grants?|grant funding|funding|fund|funds|fellowships?|scholarships?|bursar(?:y|ies)|"
    r"accelerator|incubator|prize|awards?|credits?|cloud credits?|sponsorship|seed (?:funding|capital)|"
    r"call for proposals|request for proposals|rfp|stipend|micro-?grant|sub-?grant|"
    r"in-kind|free (?:access|licen[cs]e|plan|tier|accounts?)|premium accounts?|waiver|"
    r"منح[ةه]?|تمويل|دعم مالي|منحة|جوائز|مسرعة)\b", re.I)
TECH_RE = re.compile(
    r"\b(developer|developers|software|engineering|programming|coding|open source|opensource|"
    r"tech(?:nology)?|startups?|innovation|digital|data science|artificial intelligence|"
    r"\bai\b|machine learning|cyber|ict|stem|computer science|app|platform|saas|"
    r"مطور(?:ين|ون)?|برمج(?:ة|يات)|تكنولوجيا|ريادة|ابتكار)\b", re.I)
REGION_RE = re.compile(
    r"\b(africa|african|sub-?saharan|egypt|egyptian|mena|middle east|north africa|arab|"
    r"developing countries|low[- ]income|emerging markets|global|worldwide|any country|"
    r"international|أفريقيا|افريقيا|مصر|الشرق الأوسط|العالم|دول نامية)\b", re.I)
EDU_RE = re.compile(r"\b(education|schools?|students?|teachers?|learning|training|curriculum|"
                    r"تعليم|طلاب|مدرسين|تدريب)\b", re.I)
NEG_RE = re.compile(
    r"\b(webinar|conference (?:registration|fees)|donate now|job vacancy|we are hiring|"
    r"tender for (?:construction|supply)|request for quotation|"
    r"sample (?:grant )?(?:proposals?|applications?)|how to (?:write|apply|find|get)|"
    r"templates?|checklist|case stud(?:y|ies)|success stor(?:y|ies)|"
    r"tips for|guide to|course|ebook|e-book)\b", re.I)
GOOD_REGIONS = ("africa", "egypt", "mena", "developing", "global")


def score_item(title, summary):
    blob = f"{title} {summary}"
    if NEG_RE.search(blob):
        return 0, []
    score, tags = 0, []
    if FUND_RE.search(blob):
        score += 3
        tags.append("تمويل")
    if TECH_RE.search(blob):
        score += 2
        tags.append("تكنولوجيا")
    if REGION_RE.search(blob):
        score += 2
        tags.append("جغرافيا")
    if EDU_RE.search(blob):
        score += 1
        tags.append("تعليم")
    if re.search(r"\b(africa|egypt|mena|developing|global)\b", blob, re.I):
        tags.append("منطقة_مناسبة")
    return score, tags


SUPPORT_TYPES = (
    (r"hackathon", "هاكاثون بجوائز"),
    (r"fellowship", "زمالة"),
    (r"scholarship|studentship|bursary", "منحة دراسية"),
    (r"accelerator|incubator", "مسرعة أعمال"),
    (r"prize|award", "جائزة"),
    (r"grant|fund|funding", "منحة تمويل"),
    (r"training|bootcamp|course|program(me)?", "برنامج تدريب"),
)


def support_type_of(title):
    t = title.lower()
    for pat, label in SUPPORT_TYPES:
        if re.search(pat, t):
            return label
    return "فرصة تمويل"


ELIG_RE = re.compile(
    r"(?:who can apply|who is eligible|eligibility|eligible applicants|open to|"
    r"applicants? (?:must|should)|requirements?)[^.]{0,240}", re.I)


def eligibility_of(text):
    m = ELIG_RE.search(text or "")
    return clean(m.group(0), 300) if m else ""


COUNTRIES = {
    "united kingdom": "بريطانيا", "uk": "بريطانيا", "england": "بريطانيا", "scotland": "بريطانيا",
    "india": "الهند", "canada": "كندا", "united states": "أمريكا", "usa": "أمريكا",
    "australia": "أستراليا", "germany": "ألمانيا", "france": "فرنسا", "netherlands": "هولندا",
    "sweden": "السويد", "norway": "النرويج", "denmark": "الدنمارك", "finland": "فنلندا",
    "japan": "اليابان", "china": "الصين", "brazil": "البرازيل", "mexico": "المكسيك",
    "pakistan": "باكستان", "bangladesh": "بنغلاديش", "indonesia": "إندونيسيا",
    "philippines": "الفلبين", "vietnam": "فيتنام", "turkey": "تركيا", "iran": "إيران",
    "kenya": "كينيا", "nigeria": "نيجيريا", "south africa": "جنوب أفريقيا", "ghana": "غانا",
    "uganda": "أوغندا", "tanzania": "تنزانيا", "rwanda": "رواندا", "ethiopia": "إثيوبيا",
    "senegal": "السنغال", "morocco": "المغرب", "tunisia": "تونس", "algeria": "الجزائر",
    "jordan": "الأردن", "lebanon": "لبنان", "iraq": "العراق", "saudi arabia": "السعودية",
    "uae": "الإمارات", "united arab emirates": "الإمارات", "qatar": "قطر", "kuwait": "الكويت",
    "switzerland": "سويسرا", "italy": "إيطاليا", "spain": "إسبانيا", "ireland": "أيرلندا",
    "new zealand": "نيوزيلندا", "singapore": "سنغافورة", "malaysia": "ماليزيا",
}
OPEN_WORLD = re.compile(
    r"\b(global|worldwide|any country|all countries|international|africa|african|"
    r"sub-?saharan|developing countries|low[- ]income|emerging markets|mena|"
    r"middle east|north africa|egypt)\b", re.I)


def region_of(text):
    t = text.lower()
    if re.search(r"\begypt", t):
        return "مصر"
    if re.search(r"\b(africa|african|sub-?saharan)", t):
        return "أفريقيا"
    if re.search(r"\b(mena|middle east|north africa|arab)", t):
        return "الشرق الأوسط"
    if re.search(r"\b(developing|low[- ]income|emerging)", t):
        return "دول نامية"
    if not OPEN_WORLD.search(t):
        for name, ar in COUNTRIES.items():
            if re.search(rf"\b{re.escape(name)}\b", t):
                return f"دولة: {ar}"
    if OPEN_WORLD.search(t):
        return "عالمي"
    return "عالمي"


RESID_RE = re.compile(
    r"(?:residents? of|reside in|nationals? of|citizens? of|open to (?:applicants? )?(?:from|in)|"
    r"designed for (?:learners|builders|students) (?:aged \d+ and over )?(?:who )?(?:reside in|from))"
    r"\s+(?:or are nationals? of\s+)?([A-Za-z ,&'\-]{3,90})", re.I)
MAX_AGE_RE = re.compile(
    r"(?:max(?:imum)?(?: age)?[:\s]*(\d{2})|no older than\s*(\d{2})|under\s*(\d{2})\s*(?:years|yrs)|"
    r"aged?\s*(\d{2})\s*(?:and below|or below|and under))", re.I)
RANGE_AGE_RE = re.compile(r"aged?\s*(\d{2})\s*[-\u2013]\s*(\d{2})", re.I)
MIN_AGE_RE = re.compile(
    r"(?:at least\s*(\d{2})\s*(?:years|yrs)|aged?\s*(\d{2})\s*(?:and over|and above|\+)|"
    r"minimum age[:\s]*(\d{2}))", re.I)
BETWEEN_AGE_RE = re.compile(
    r"between\s*(\d{2})\s*(?:and|to)\s*[-\u2013]?\s*(\d{2})\s*(?:years|yrs)", re.I)
BORN_AFTER_RE = re.compile(
    r"born\s+on\s+or\s+after\s+(?:\d{1,2}\s+[A-Za-z]+\s+)?(\d{4})", re.I)


REGION_ELIG_RE = re.compile(
    r"(?:universities|organi[sz]ations?|institutions?|applicants?|researchers?|entities|companies|"
    r"proposals|projects|teams)\s+(?:in|from|located in|based in|across)\s+(?:the\s+)?"
    r"(asia[- ]pacific|south asia|southeast asia|central asia|latin america|europe|north america|"
    r"gulf|caribbean|sub-?saharan africa)", re.I)
REGION_LABELS = {
    "asia-pacific": "آسيا والمحيط الهادئ", "asia pacific": "آسيا والمحيط الهادئ",
    "south asia": "جنوب آسيا", "southeast asia": "جنوب شرق آسيا",
    "central asia": "آسيا الوسطى", "latin america": "أمريكا اللاتينية",
    "europe": "أوروبا", "north america": "أمريكا الشمالية",
    "gulf": "الخليج", "caribbean": "الكاريبي", "sub-saharan africa": "أفريقيا جنوب الصحراء",
    "subsaharan africa": "أفريقيا جنوب الصحراء",
}
ORG_APPLICANT_RE = re.compile(
    r"(invites?\s+(?:universities|organi[sz]ations?|institutions?|ngos?|consortia|companies)"
    r"|eligible applicants?:\s*(?:universities|organi[sz]ations?|institutions?|ngos?)"
    r"|must be (?:a )?(?:registered|accredited|legally registered) "
    r"(?:organi[sz]ation|institution|ngo|company|entity)"
    r"|applications? (?:from|are open to) (?:registered )?"
    r"(?:organi[sz]ations?|institutions?|universities|ngos?))", re.I)
INDIVIDUAL_APPLICANT_RE = re.compile(
    r"(individuals?|independent (?:researchers?|developers?|applicants?|scholars?)|"
    r"anyone (?:aged )?18|open to (?:any|all) (?:individuals|applicants)|freelancers?|"
    r"awarded to individuals|not to teams)", re.I)


def region_label_of(restricted):
    """تسمية المنطقة: دولة واحدة أو منطقة كاملة."""
    if not restricted:
        return None
    if str(restricted[0]).strip().lower() in REGION_LABELS or str(restricted[0]).startswith(("آسيا", "جنوب", "أمريكا اللاتينية", "أوروبا", "الخليج", "الكاريبي")):
        return "منطقة: " + "، ".join(restricted)
    return "دولة: " + "، ".join(restricted)


def applicant_type(text):
    """'منظمة' لو الإعلان بيطلب جهة مسجلة/جامعة/منظمة، 'فرد' لو صريح أفراد، وإلا None."""
    t = text or ""
    if ORG_APPLICANT_RE.search(t):
        return "منظمة"
    if INDIVIDUAL_APPLICANT_RE.search(t):
        return "فرد"
    return None


def residency_restriction(text):
    """لو الإعلان محصور في دول أو منطقة محددة، يرجع أسماءها. غير كده None."""
    m = RESID_RE.search(text or "")
    if m:
        seg = m.group(1)
        found = [ar for name, ar in COUNTRIES.items()
                 if re.search(rf"\b{re.escape(name)}\b", seg, re.I)]
        if found:
            return sorted(set(found))[:4]
    r = REGION_ELIG_RE.search(text or "")
    if r:
        label = REGION_LABELS.get(re.sub(r"\s+", " ", r.group(1).lower()).replace("-", " ").strip())
        if label:
            return [label]
    return None


def age_limits(text):
    """يرجع (أقصى سن, أقل سن) لو الإعلان فيه شرط سن. أي واحد ممكن يكون None."""
    text = text or ""
    max_age = min_age = None
    m = MAX_AGE_RE.search(text)
    if m:
        vals = [int(g) for g in m.groups() if g]
        if vals:
            max_age = max(vals)
    r = RANGE_AGE_RE.search(text)
    if r:
        lo, hi = int(r.group(1)), int(r.group(2))
        if 10 <= lo < hi <= 99:
            min_age = lo if min_age is None else min(min_age, lo)
            max_age = hi if max_age is None else min(max_age, hi)
    n = MIN_AGE_RE.search(text)
    if n:
        vals = [int(g) for g in n.groups() if g]
        if vals:
            min_age = max(vals) if min_age is None else max(min_age, max(vals))
    b = BETWEEN_AGE_RE.search(text)
    if b:
        lo, hi = int(b.group(1)), int(b.group(2))
        if 10 <= lo < hi <= 99:
            min_age = lo if min_age is None else max(min_age, lo)
            max_age = hi if max_age is None else min(max_age, hi)
    born = BORN_AFTER_RE.search(text)
    if born:
        approx = datetime.now().year - int(born.group(1)) + 1
        if 10 <= approx <= 99:
            max_age = approx if max_age is None else min(max_age, approx)
    return max_age, min_age


def priority_of(item):
    region = item.get("region", "")
    score = item.get("score", 0)
    if item.get("restricted_to"):
        return "منخفضة"
    if item.get("age_limit") and item["age_limit"] < 40:
        return "منخفضة"
    if item.get("category") == "ai" and not region.startswith("دولة:"):
        return "عالية"
    if region in ("مصر", "أفريقيا", "الشرق الأوسط", "دول نامية"):
        return "عالية" if score >= 5 else "متوسطة"
    if region.startswith("دولة:"):
        return "منخفضة"
    return "متوسطة" if score >= 6 else "منخفضة"


# ---------- قراءة المصادر ----------
def parse_feed(body):
    out = []
    root = ET.fromstring(body)
    ns = {"a": "http://www.w3.org/2005/Atom", "dc": "http://purl.org/dc/elements/1.1/"}
    nodes = [e for e in root.iter() if e.tag.split("}")[-1].lower() in ("item", "entry")]
    for node in nodes:
        title = link = published = summary = ""
        for child in node:
            tag = child.tag.split("}")[-1].lower()
            if tag == "title":
                title = clean(child.text or "")
            elif tag == "link":
                link = (child.text or "").strip() or child.attrib.get("href", "").strip()
            elif tag in ("pubdate", "published", "updated", "date"):
                published = published or (child.text or "")
            elif tag in ("description", "summary", "content", "encoded"):
                summary = summary or clean(child.text or "", 900)
            elif tag == "guid" and not link:
                link = (child.text or "").strip()
        if title and link.startswith("http"):
            out.append({"title": title, "url": link, "published_raw": published,
                        "summary": summary})
    return out


def parse_devpost(body):
    out = []
    data = json.loads(body)
    for h in data.get("hackathons", []):
        url = h.get("url") or ""
        title = clean(h.get("title") or "")
        if not (title and url.startswith("http")):
            continue
        prizes = h.get("prize_amount") or ""
        prizes = clean(prizes)
        dates = h.get("submission_period_dates") or ""
        themes = ", ".join(t.get("name", "") for t in (h.get("themes") or []))
        out.append({
            "title": title,
            "url": url,
            "published_raw": "",
            "summary": clean(f"هاكاثون مفتوح للتقديم. فترة التقديم: {dates}. الجوائز: {prizes}. "
                             f"المجالات: {themes}.", 900),
        })
    return out


def collect(sources):
    items, report = [], []
    for src in sources.get("feeds", []):
        status, ctype, body = fetch(src["url"], timeout=src.get("timeout", 25), attempts=src.get("attempts", 2))
        n = 0
        if status == 200 and body:
            try:
                rows = parse_feed(body)
            except Exception as e:
                report.append({"source": src["name"], "url": src["url"], "status": status,
                               "error": f"parse: {e}", "items": 0})
                log(f"  ! {src['name']}: تعذر قراءة الـfeed ({e})")
                continue
            for r in rows:
                _rule = is_guide_url(r.get("url"), r.get("title"))
                if _rule:
                    ARTICLE_SKIPS.append((r["url"], src["name"], _rule))
                    continue
                r["source_name"] = src["name"]
                r["source_url"] = src["url"]
                r["region_hint"] = src.get("region", "global")
                items.append(r)
            n = len(rows)
        else:
            log(f"  ! {src['name']}: HTTP {status}")
        report.append({"source": src["name"], "url": src["url"], "status": status,
                       "items": n})
    for api in sources.get("json_apis", []):
        status, ctype, body = fetch(api["url"])
        n = 0
        if status == 200 and body and api.get("kind") == "devpost":
            try:
                rows = parse_devpost(body)
            except Exception as e:
                rows = []
                log(f"  ! {api['name']}: تعذر قراءة الـJSON ({e})")
            for r in rows:
                _rule = is_guide_url(r.get("url"), r.get("title"))
                if _rule:
                    ARTICLE_SKIPS.append((r["url"], api["name"], _rule))
                    continue
                r["source_name"] = api["name"]
                r["source_url"] = api["url"]
                r["region_hint"] = api.get("region", "global")
                items.append(r)
            n = len(rows)
        report.append({"source": api["name"], "url": api["url"], "status": status,
                       "items": n})
    return items, report


# ---------- أدوات مساعدة ----------
TRACK_RE = re.compile(r"[?&](utm_[^=&]+|fbclid|gclid|mc_cid|mc_eid)=[^&]*")

# مسار المقالات الإرشادية (مش فرص تقديم) — فلتر بنمط المسار مش العنوان
ARTICLE_PATH_RE = re.compile(r"/articles-searching-grants-and-donors/", re.I)
# مسار /cat/ فيه إعلانات حقيقية كمان، فبنمسك الأدلة بالعنوان جوّاه بس
CAT_GUIDE_TITLE_RE = re.compile(
    r"^\s*(?:\d+[\.\)]?\s+.*\b(ideas|priorities|mistakes)\b|how to\b)", re.I)
ARTICLE_SKIPS = []  # (url, source, rule)


def is_guide_url(url, title):
    """يرجع نوع الحجب: articles / cat-guide / None"""
    u = (url or "").lower()
    if ARTICLE_PATH_RE.search(u):
        return "articles"
    if "/cat/" in u and CAT_GUIDE_TITLE_RE.search(title or ""):
        return "cat-guide"
    return None


def canon_url(url):
    url = TRACK_RE.sub("", url).rstrip("?&/")
    return url.split("#")[0]


def item_id(url):
    return hashlib.sha1(canon_url(url).lower().encode("utf-8")).hexdigest()[:16]


def title_key(title):
    t = re.sub(r"[^a-z0-9\u0600-\u06FF ]+", " ", title.lower())
    return hashlib.sha1(WS_RE.sub(" ", t).strip().encode("utf-8")).hexdigest()[:16]


def page_text(raw):
    if not raw:
        return ""
    body = raw.decode("utf-8", "ignore")
    body = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", body)
    body = html.unescape(TAG_RE.sub(" ", body))
    return WS_RE.sub(" ", body)[:200000]


def verify(url):
    """يرجع (حالة, كود, نص الصفحة). حالة: ok / blocked / dead / unknown"""
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with _OPENER.open(req, timeout=20) as r:
                return "ok", r.status, page_text(r.read(600000))
        except urllib.error.HTTPError as e:
            code = e.code
            if code in (403, 429, 401, 406):
                return "blocked", code, ""
            if code in (404, 410):
                return "dead", code, ""
            if 500 <= code < 600 and attempt == 0:
                time.sleep(1.5)
                continue
            return "unknown", code, ""
        except Exception:
            if attempt == 0:
                time.sleep(1.5)
                continue
            return "unknown", 0, ""
    return "unknown", 0, ""


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


def build_item(raw, source_name, region_hint):
    title = clean(raw["title"], 200)
    summary = clean(raw.get("summary", ""), 700)
    # شيل المنشورات القديمة (فرص من سنين) — بنستبعد لو كل السنين المذكورة قديمة
    years = [int(y) for y in re.findall(r"\b(20\d{2})\b", f"{title} {raw['url']}")]
    if years and max(years) < NOW.year - 1:
        return None
    score, tags = score_item(title, summary)
    if score < 4:
        return None
    published = parse_date(raw.get("published_raw", ""))
    published_iso = published.strftime("%Y-%m-%d") if published else None
    deadline = extract_deadline(f"{title}. {summary}", published_iso)
    blob = f"{title}. {summary}"
    restricted = residency_restriction(blob)
    if restricted and "مصر" not in restricted:
        region_label = region_label_of(restricted)
    else:
        restricted = None
        region_label = None
    max_age, min_age = age_limits(blob)
    if published and (NOW - published).days > 540:
        return None
    return {
        "id": item_id(raw["url"]),
        "title": title,
        "url": canon_url(raw["url"]),
        "source": source_name,
        "org": source_name,
        "support_type": support_type_of(title),
        "eligible": eligibility_of(summary) or "التفاصيل على اللينك",
        "requirements": "",
        "how_to_apply": "خطوات التقديم على اللينك",
        "kind": "فرصة",
        "region": region_label or region_of(blob) or "عالمي",
        "applicant_type": applicant_type(f"{summary} {eligibility_of(summary)}"),
        "restricted_to": restricted,
        "age_limit": max_age,
        "min_age": min_age,
        "region_hint": region_hint,
        "published": published.strftime("%Y-%m-%d") if published else None,
        "deadline": deadline,
        "tags": tags,
        "summary": summary,
        "score": score,
        "priority": "",
    }


def build_evergreen(entry):
    return {
        "id": item_id(entry["url"]),
        "title": entry["name"],
        "url": canon_url(entry["url"]),
        "source": entry.get("source", "قائمة برامج دائمة"),
        "org": entry.get("org") or entry["name"],
        "support_type": entry.get("support_type", "برنامج دعم دائم"),
        "eligible": entry.get("eligible", "التفاصيل على اللينك"),
        "requirements": entry.get("requirements", ""),
        "how_to_apply": entry.get("how_to_apply", "التقديم من على اللينك"),
        "kind": entry.get("kind", "برنامج دائم"),
        "category": entry.get("category", "tech"),
        "region": entry.get("region_label")
        or (region_of(entry.get("what", "")) if entry.get("region") != "egypt" else "مصر"),
        "region_hint": entry.get("region", "global"),
        "published": None,
        "deadline": None,
        "tags": ["برنامج دائم", "تكنولوجيا"],
        "summary": clean(entry.get("what", ""), 400),
        "score": 10,
    }


# ---------- التشغيل ----------
def main():
    started = datetime.now(timezone.utc)
    sources = load_json(os.path.join(ROOT, "sources.json"), {})
    store = load_json(os.path.join(DATA, "funding.json"), {"items": []})
    old = {it["id"]: it for it in store.get("items", [])}
    log(f"مصادر: {len(sources.get('feeds', []))} feed + {len(sources.get('json_apis', []))} API")

    raws, source_report = collect(sources)

    # بناء العناصر + شيل التكرار
    candidates, seen_ids, seen_titles = [], set(), set()
    for raw in raws:
        item = build_item(raw, raw.get("source_name", ""), raw.get("region_hint", "global"))
        if not item:
            continue
        tk = title_key(item["title"])
        if item["id"] in seen_ids or tk in seen_titles:
            continue
        seen_ids.add(item["id"])
        seen_titles.add(tk)
        candidates.append(item)

    # البرامج الدائمة
    for entry in sources.get("programs", sources.get("evergreen", [])):
        item = build_evergreen(entry)
        if item["id"] in seen_ids:
            continue
        seen_ids.add(item["id"])
        candidates.append(item)

    # فحص اللينكات: الجديد كله + إعادة فحص قديم محدود
    to_check = [c for c in candidates if c["id"] not in old]
    soon = started.strftime("%Y-%m-%d")
    stale = [it for it in old.values()
             if ("restricted_to" not in it)
             or (it.get("deadline") and it["deadline"] >= soon
                 and (it.get("verified_at") or "") <
                 (started - timedelta(days=14)).strftime("%Y-%m-%d"))]
    stale = stale[:25]
    log(f"جديد للفحص: {len(to_check)} | إعادة فحص: {len(stale)}")

    results = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for item, res in zip(to_check, ex.map(lambda x: verify(x["url"]), to_check)):
            results[item["id"]] = res
        for item, res in zip(stale, ex.map(lambda x: verify(x["url"]), stale)):
            results[item["id"]] = res

    dropped = {"dead": 0, "unknown": 0}
    fresh = []
    for item in to_check:
        state, code, ptext = results.get(item["id"], ("unknown", 0, ""))
        if state == "dead":
            dropped["dead"] += 1
            log(f"  × لينك ميت ({code}): {item['url']}")
            continue
        if state == "unknown":
            dropped["unknown"] += 1
            log(f"  × لينك مش متأكد منه ({code}): {item['url']}")
            continue
        item["link_state"] = "شغال" if state == "ok" else "شغال (الموقع بيمنع الفحص الآلي)"
        item["link_code"] = code
        if ptext:
            # فلتر الشروط اللي بتظهر في صفحة الإعلان بس مش في ملخص الـfeed
            restricted = residency_restriction(ptext)
            if restricted and "مصر" not in restricted and len(restricted) <= 4:
                item["restricted_to"] = restricted
                item["region"] = region_label_of(restricted)
            at = applicant_type(ptext)
            if at:
                item["applicant_type"] = at
            max_age, min_age = age_limits(ptext)
            if max_age:
                item["age_limit"] = max_age
            if min_age:
                item["min_age"] = min_age
            if not item.get("deadline"):
                item["deadline"] = extract_deadline(ptext, item.get("published"))
        item["verified_at"] = started.strftime("%Y-%m-%d")
        item["first_seen"] = started.strftime("%Y-%m-%d %H:%M")
        item["is_new"] = True
        fresh.append(item)

    # دمج مع القديم
    items = []
    for item in fresh:
        items.append(item)
    for iid, prev in old.items():
        if is_guide_url(prev.get("url"), prev.get("title")):
            continue
        if iid in results:
            state, code, ptext = results[iid]
            if state == "dead":
                log(f"  × شيلت قديم لينكه بقى ميت: {prev['url']}")
                continue
            prev["link_state"] = "شغال" if state == "ok" else prev.get("link_state", "")
            prev["link_code"] = code
            prev["verified_at"] = started.strftime("%Y-%m-%d")
            if ptext:
                restricted = residency_restriction(ptext)
                if restricted and "مصر" not in restricted and len(restricted) <= 4:
                    prev["restricted_to"] = restricted
                    prev["region"] = region_label_of(restricted)
                else:
                    prev["restricted_to"] = None
                at = applicant_type(ptext)
                if at:
                    prev["applicant_type"] = at
                ma, mi = age_limits(ptext)
                if ma:
                    prev["age_limit"] = ma
                if mi:
                    prev["min_age"] = mi
                # إصلاح: AfterSchoolAfrica كان بيسجل بداية نافذة التقديم أو تاريخ النشر كموعد
                if (not prev.get("deadline")) or prev.get("source") == "AfterSchoolAfrica":
                    prev["deadline"] = extract_deadline(ptext, prev.get("published"))
            prev.setdefault("restricted_to", None)
            prev.setdefault("applicant_type", None)
            prev.setdefault("age_limit", None)
            prev.setdefault("min_age", None)
        if iid in seen_ids and any(i["id"] == iid for i in items):
            continue
        prev["is_new"] = False
        items.append(prev)

    # تنظيف: شيل القديم اللي انتهى موعده من أكتر من ٣٠ يوم ومش برنامج دائم
    today = started.strftime("%Y-%m-%d")
    keep = []
    for it in items:
        if it.get("kind") == "برنامج دائم":
            keep.append(it)
            continue
        dl = it.get("deadline")
        if dl and dl < (started - timedelta(days=30)).strftime("%Y-%m-%d"):
            continue
        keep.append(it)
    keep.sort(key=lambda x: (0 if x.get("deadline") else 1, x.get("deadline") or "",
                             "" if x.get("published") else "0"))
    keep = keep[:1200]

    for it in keep:
        it["priority"] = priority_of(it)
    new_items = [it for it in keep if it.get("is_new")]
    prank = {"عالية": 0, "متوسطة": 1, "منخفضة": 2}
    new_items.sort(key=lambda x: (prank.get(x.get("priority", ""), 3), -x.get("score", 0),
                                  0 if x.get("deadline") else 1))

    write_json(os.path.join(DATA, "funding.json"), {
        "updated_at": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(keep),
        "new_count": len(new_items),
        "note": "كل لينك هنا اتفحص وقت آخر تحديث. عمود link_state بيقول نتيجة الفحص.",
        "items": keep,
    })
    # المقالات/الأدلة المستبعدة تتسجل في blocked.json عشان نعرف لو مصدر بدأ يضخ مقالات
    if ARTICLE_SKIPS:
        bpath = os.path.join(DATA, "blocked.json")
        bdoc = load_json(bpath, {})
        bmap = bdoc.get("blocked")
        if not isinstance(bmap, dict):
            bmap = {}
        added_articles = 0
        added_guides = 0
        for sk_url, sk_src, sk_rule in ARTICLE_SKIPS:
            key = (sk_url or "").strip()
            if not key or key in bmap:
                continue
            if sk_rule == "cat-guide":
                bmap[key] = {"reason": "دليل/مقال في /cat/ — مش فرصة", "date": started.strftime("%Y-%m-%d")}
                added_guides += 1
            else:
                bmap[key] = {"reason": "مقال أو دليل — مش فرصة", "date": started.strftime("%Y-%m-%d")}
                added_articles += 1
        if added_articles or added_guides:
            bdoc["blocked"] = bmap
            bdoc.setdefault("note", "حجب التصعيد: الفرص اللي مش مناسبة لأمين نهائيًا أو مش فرصة أصلًا")
            write_json(bpath, bdoc)
            log(f"مقالات مستبعدة: {added_articles} مسار مقالات + {added_guides} أدلة /cat/ اتسجلوا في blocked.json")

    write_json(os.path.join(DATA, "new_items.json"), {
        "updated_at": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(new_items),
        "items": new_items[:80],
    })

    # CSV (بيفتح في إكسل وشيتس بالعربي)
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "funding.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["العنوان", "الجهة", "نوع الدعم", "مين مؤهل", "الشروط",
                    "خطوات التقديم", "آخر موعد", "اللينك", "المنطقة", "الأولوية",
                    "تاريخ النشر", "حالة اللينك", "تاريخ التحقق", "جديد"])
        for it in keep:
            w.writerow([it.get("title", ""), it.get("org", ""), it.get("support_type", ""),
                        it.get("eligible", ""), it.get("requirements", ""),
                        it.get("how_to_apply", ""), it.get("deadline") or "",
                        it.get("url", ""), it.get("region", ""), it.get("priority", ""),
                        it.get("published") or "", it.get("link_state", ""),
                        it.get("verified_at", ""), "نعم" if it.get("is_new") else ""])

    # سجل التشغيل
    run_log = load_json(os.path.join(DATA, "run_log.json"), {"runs": []})
    failed = [r for r in source_report if not r.get("items")]
    run_log["runs"] = ([{
        "at": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "items_total": len(keep),
        "new": len(new_items),
        "sources_ok": len(source_report) - len(failed),
        "sources_failed": [r["source"] for r in failed],
        "dropped_dead_links": dropped["dead"],
        "dropped_unverified": dropped["unknown"],
        "duration_s": round((datetime.now(timezone.utc) - started).total_seconds(), 1),
    }] + run_log.get("runs", []))[:60]
    write_json(os.path.join(DATA, "run_log.json"), run_log)

    # تقرير عربي
    os.makedirs(REPORTS, exist_ok=True)
    lines = [f"# البحث عن مصادر تمويل — آخر تشغيل",
             "",
             f"- الوقت: {started.strftime('%Y-%m-%d %H:%M')} UTC",
             f"- إجمالي الفرص المتاحة: **{len(keep)}**",
             f"- جديد في التشغيل ده: **{len(new_items)}**",
             f"- مصادر اتقرأت: {len(source_report) - len(failed)}/{len(source_report)}"
             + (f" (فشل: {', '.join(r['source'] for r in failed)})" if failed else ""),
             f"- لينكات ميتة اتشالت: {dropped['dead']} | لينكات مش متأكد منها اتشالت: {dropped['unknown']}",
             ""]
    high = [it for it in new_items if it.get("priority") == "عالية"]
    if high:
        lines.append("## جديد مناسب لك")
        lines.append("")
        for it in high[:20]:
            dl = f" — آخر موعد: {it['deadline']}" if it.get("deadline") else ""
            flags = ""
            if it.get("age_limit"):
                flags += f" — شرط سن: أقصى {it['age_limit']} سنة"
            lines.append(f"- [{it['title']}]({it['url']}) — {it.get('org','')}"
                         f" — {it.get('support_type','')} — {it['region']}{dl}{flags}")
        lines.append("")
    if new_items:
        lines.append("## كل الجديد")
        lines.append("")
        for it in new_items[:40]:
            dl = f" — آخر موعد: {it['deadline']}" if it.get("deadline") else ""
            lines.append(f"- [{it['title']}]({it['url']}) — {it.get('org','')}"
                         f" — {it.get('support_type','')} — {it['region']}"
                         f" ({it.get('priority','')}){dl}")
        lines.append("")
    lines.append("## أقرب مواعيد تقديم")
    lines.append("")
    upcoming = [it for it in keep if it.get("deadline")][:15]
    for it in upcoming:
        lines.append(f"- {it['deadline']} — [{it['title']}]({it['url']})"
                     f" — {it.get('org','')}")
    with open(os.path.join(REPORTS, "latest.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    log(f"خلصت: {len(keep)} فرصة، {len(new_items)} جديد، "
        f"{dropped['dead']} لينك ميت اتشال")
    notify_telegram(new_items)
    return 0


def notify_telegram(new_items):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat or not new_items:
        return
    pick = [it for it in new_items if it.get("priority") in ("عالية", "متوسطة")]
    if not pick:
        return
    body = [f"فرص تمويل جديدة ({len(pick)}):", ""]
    for it in pick[:10]:
        dl = f" — آخر موعد {it['deadline']}" if it.get("deadline") else ""
        body.append(f"• {it['title']}{dl}\n{it['url']}")
    text = "\n".join(body)[:3900]
    try:
        import urllib.parse
        data = urllib.parse.urlencode({"chat_id": chat, "text": text,
                                       "disable_web_page_preview": "true"}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
        with urllib.request.urlopen(req, timeout=20) as r:
            log(f"إشعار تليجرام: HTTP {r.status}")
    except Exception as e:
        log(f"! إشعار تليجرام فشل: {e}")


if __name__ == "__main__":
    sys.exit(main())
