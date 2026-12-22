#!/usr/bin/env python3
"""Fully autonomous deals updater for Forchheim (E center Sorge + Lidl).

Sources (100% public, stdlib-only, zero API keys):
  1. E center Sorge (Bamberger Str. 51, Forchheim, market 022757)
     -> https://www.edeka.de/maerkte/022757/angebote/
  2. Lidl weekly offers
     -> Latest Lidl Prospekt article discovered on https://www.kaufda.de/insights/
        (structured embedded JSON "offers" + food price sentences)
     -> Active Lidl leaflet URL from https://www.lidl.de/c/online-prospekte/s10005610

Drops all expired deals (validTo < today in Europe/Berlin), translates German
product titles to Russian hints, excludes non-food/alcohol noise, writes deals.json.
"""

from __future__ import annotations

import datetime as dt
import html as H
import json
import os
import re
import urllib.request
from zoneinfo import ZoneInfo

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEALS_PATH = os.path.join(REPO_ROOT, "deals.json")
EDEKA_URL = "https://www.edeka.de/maerkte/022757/angebote/"
LIDL_PROSPEKT_URL = "https://www.lidl.de/c/online-prospekte/s10005610"
KAUFDA_INSIGHTS_URL = "https://www.kaufda.de/insights/"
KAUFDA_SEARCH_LIDL = "https://www.kaufda.de/insights/?s=lidl+prospekt"
UA = "Python-urllib/3.12"

RU_DICT: list[tuple[str, str]] = [
    # Sausages, ham & deli
    ("wiener würstchen", "Венские сосиски"),
    ("weißwürstchen", "Белые сосиски"),
    ("weißwurst", "Белая колбаса"),
    ("bockwurst", "Сосиски боквурст"),
    ("bratwurst", "Колбаски для жарки"),
    ("curry-?wurst", "Колбаски карривурст"),
    ("fleischwurst", "Варёная колбаса"),
    ("frischwurstaufschnitt", "Колбасная нарезка ассорти"),
    ("aufschnitt", "Колбасная нарезка"),
    ("gutsleberwurst", "Печёночная колбаса"),
    ("leberwurst", "Печёночная колбаса"),
    ("teewurst", "Чайная колбаса (паштетная)"),
    ("mettwurst", "Сырокопчёная мягкая колбаса"),
    ("cervelat", "Сервелат"),
    ("mortadella", "Мортаделла (варёная колбаса)"),
    ("lyoner", "Варёная колбаса лионер"),
    ("bierschinken", "Ветчинная колбаса"),
    ("gelbwurst", "Жёлтая варёная колбаса"),
    ("wurstkonserve", "Консервированная колбаса"),
    ("wurst", "Колбаса"),
    ("würstchen", "Сосиски"),
    ("salami", "Салями"),
    ("hähnchenschinken", "Куриная ветчина"),
    ("schinken", "Ветчина"),
    ("kasseler", "Копчёная свинина"),
    ("bacon|bauchspeck|frühstücksspeck", "Бекон"),
    ("speck", "Шпик / бекон"),
    ("leberkäse|fleischkäse", "Мясной хлебец (леберкезе)"),
    ("frikadelle", "Котлеты"),
    # Meat & poultry
    ("hähnchenoberkeule", "Куриные бёдра"),
    ("hähnchenunterkeule", "Куриные голени"),
    ("hähnchenschenkel", "Куриные окорочка"),
    ("hähnchenbrust", "Куриное филе (грудка)"),
    ("hähnchen-?innenfilet", "Куриное филе внутреннее"),
    ("hähnchensteaks", "Куриные стейки"),
    ("hähnchen", "Курица"),
    ("putenbrust", "Филе индейки"),
    ("pute", "Индейка"),
    ("hackfleisch", "Фарш"),
    ("kalbs-?fonduefleisch", "Телятина кусочками"),
    ("rinder-?fonduefleisch", "Говядина кусочками"),
    ("schweine-?fonduefleisch", "Свинина кусочками"),
    ("fonduefleisch", "Мясо кусочками"),
    ("rinderfilet|roastbeef", "Говядина (вырезка / ростбиф)"),
    ("rinder", "Говядина"),
    ("schweinefilet", "Свиная вырезка"),
    ("schweine", "Свинина"),
    ("lammlachs", "Баранина (филе)"),
    ("schnitzel", "Шницель"),
    ("gulasch", "Гуляш"),
    ("gyros", "Гирос"),
    ("ente", "Утка"),
    ("gans", "Гусь"),
    ("cordon bleu", "Кордон блю"),
    ("fleisch", "Мясо"),
    # Fish
    ("lachsforelle", "Форель (лососёвая)"),
    ("räucherlachs", "Копчёный лосось"),
    ("lachs", "Лосось / сёмга"),
    ("thunfisch", "Тунец"),
    ("hering", "Селёдка"),
    ("garnele", "Креветки"),
    ("forelle", "Форель"),
    ("fischstäbchen", "Рыбные палочки"),
    ("fisch", "Рыба"),
    # Dairy & eggs
    ("frischkäse", "Творожный сыр"),
    ("raclette-?variation", "Набор сыров для раклета"),
    ("raclette", "Сыр для раклета"),
    ("mozzarella", "Моцарелла"),
    ("camembert", "Камамбер"),
    ("parmesan", "Пармезан"),
    ("emmentaler", "Сыр эмменталь"),
    ("gouda", "Сыр гауда"),
    ("edamer", "Сыр эдам"),
    ("feta|hirtenkäse", "Фета / брынза"),
    ("käse", "Сыр"),
    ("buttergemüse", "Овощная смесь в масле"),
    ("kräuterbutter", "Масло с зеленью"),
    ("butter", "Сливочное масло"),
    ("margarine", "Маргарин"),
    ("schlagsahne|kochsahne|sahne", "Сливки"),
    ("schmand|crème fraîche", "Жирная сметана"),
    ("magerquark", "Обезжиренный творог"),
    ("quark", "Творог"),
    ("skyr", "Скир (густой йогурт)"),
    ("joghurt", "Йогурт"),
    ("milch", "Молоко"),
    ("kefir", "Кефир"),
    ("pudding", "Пудинг"),
    ("eier|freilandeier|bodenhaltung", "Яйца"),
    # Produce
    ("mini-?pflaumentomaten|cherrytomaten|dattelcherry", "Мини-помидоры"),
    ("tomaten", "Помидоры"),
    ("gurke", "Огурец"),
    ("paprika", "Перец сладкий"),
    ("lauchzwiebel", "Зелёный лук"),
    ("zwiebel", "Лук репчатый"),
    ("knoblauch", "Чеснок"),
    ("kartoffel", "Картофель"),
    ("kroketten", "Картофельные крокеты"),
    ("pommes", "Картофель фри"),
    ("möhren|karotten", "Морковь"),
    ("rotkohl", "Красная капуста"),
    ("weißkohl", "Белокочанная капуста"),
    ("blumenkohl", "Цветная капуста"),
    ("brokkoli", "Брокколи"),
    ("radieschen", "Редис"),
    ("rucola", "Руккола"),
    ("feldsalat", "Салат корн"),
    ("salat", "Салат"),
    ("suppengrün", "Суповой набор овощей"),
    ("pilze|champignons|austernpilze", "Грибы"),
    ("gemüse", "Овощи"),
    ("spinat", "Шпинат"),
    ("avocado", "Авокадо"),
    ("zucchini", "Кабачок"),
    ("aubergine", "Баклажан"),
    ("apfel|äpfel", "Яблоки"),
    ("banane", "Бананы"),
    ("birne", "Груши"),
    ("orange", "Апельсины"),
    ("mandarine|clementine", "Мандарины"),
    ("zitrone", "Лимоны"),
    ("trauben|weintrauben", "Виноград"),
    ("erdbeer", "Клубника"),
    ("himbeer", "Малина"),
    ("heidelbeer|blaubeer", "Голубика"),
    ("nektarine", "Нектарины"),
    ("mango", "Манго"),
    ("kiwi", "Киви"),
    ("ananas", "Ананас"),
    ("melone", "Арбуз / дыня"),
    ("granatapfel", "Гранат"),
    ("datteln", "Финики"),
    ("obst", "Фрукты"),
    # Bakery & pantry
    ("walnussbaguette", "Ореховый багет"),
    ("bauernbaguette", "Фермерский багет"),
    ("baguette", "Багет"),
    ("ciabatta", "Чиабатта"),
    ("partykranz", "Хлебный венок / булочки"),
    ("croissant", "Круассан"),
    ("berliner", "Пончики с начинкой"),
    ("brötchen", "Булочки"),
    ("toast", "Тостовый хлеб"),
    ("brot", "Хлеб"),
    ("gebäck", "Выпечка / печенье"),
    ("spaghetti", "Спагетти"),
    ("nudeln|pasta|penne|fusilli", "Макароны / паста"),
    ("reis", "Рис"),
    ("haferflocken", "Овсянка"),
    ("müsli", "Мюсли"),
    ("mehl", "Мука"),
    ("zucker", "Сахар"),
    ("sonnenmais|mais", "Кукуруза"),
    ("bohnen", "Фасоль"),
    ("erbsen", "Горошек"),
    ("olivenöl", "Оливковое масло"),
    ("öl", "Масло растительное"),
    ("pesto", "Песто"),
    ("ketchup", "Кетчуп"),
    ("mayonnaise", "Майонез"),
    ("senf", "Горчица"),
    ("pizza", "Пицца"),
    ("lasagne", "Лазанья"),
    ("suppe|eintopf|nudeltopf", "Суп"),
    ("oliven", "Оливки"),
    ("honig", "Мёд"),
    ("marmelade|konfitüre", "Варенье / джем"),
    # Drinks & snacks
    ("kaffee", "Кофе"),
    ("tee", "Чай"),
    ("saft", "Сок"),
    ("wasser", "Вода"),
    ("cola|pepsi", "Кола / газировка"),
    ("schokolade", "Шоколад"),
    ("keks|waffel|cantuccini", "Печенье / вафли"),
    ("chips", "Чипсы"),
    ("eis|cremissimo", "Мороженое"),
    ("nüsse|mandeln|walnuss", "Орехи"),
]

EXCLUDE_CATS = {"Tiernahrung"}
ALCOHOL_WORDS = (
    "sekt", "prosecco", "wein", "whiskey", "whisky", "wodka", "vodka", "rum",
    "gin", "likör", "likoer", "bier", "krombacher", "paulaner", "augustiner",
    "glühwein", "baileys", "jules mumm", "jim beam", "johnnie walker",
    "glenfiddich", "jagermeister", "jägermeister", "aperol", "champagner",
    "sprizz", "spritz", "feuerwerk", "raketen",
)
NON_FOOD_WORDS = (
    "pril", "spülmittel", "waschmittel", "toilettenpapier", "küchentücher",
    "zahnpasta", "duschgel", "shampoo", "deo ", "creme ", "hund", "katze",
    "blumen", "orchidee", "kerze", "batterie", "tischdecke", "raclette-grill",
    "gravierstift", "weihnachtstüten", "bastel-set", "bettwäsche", "spielzelt",
    "kartenspiel", "spielfigur", "dekokissen", "gesellschaftsspiel", "toaster",
    "wasserkocher", "teebereiter", "kopfkissen", "bettdecke", "kleid", "jacke",
    "schuh", "werkzeug", "bohrer", "lampe", "topfset", "pfanne", "mixer",
)

CAT_MAP = {
    "Fleisch & Wurst": "meat",
    "Fisch & Meeresfrüchte": "fish",
    "Molkerei & Käse": "dairy",
    "Obst & Gemüse": "produce",
    "Grundnahrung": "pantry",
    "Tiefkühl": "frozen",
    "Getränke": "drinks",
    "Knabbern & Naschen": "snacks",
    "Drogerie": "household",
    "Sonstiges": "other",
}


def guess_cat(name: str, desc: str = "") -> str:
    low = f"{name} {desc}".lower()
    if any(k in low for k in ("wurst", "salami", "schinken", "hähnchen", "pute", "hack", "fleisch", "schwein", "rind", "kalb", "lamm", "ente", "gans", "bacon", "speck", "schnitzel")):
        return "meat"
    if any(k in low for k in ("fisch", "lachs", "forelle", "thunfisch", "garnele", "hering")):
        return "fish"
    if any(k in low for k in ("käse", "raclette", "milch", "joghurt", "quark", "skyr", "butter", "sahne", "eier", "mozzarella", "camembert")):
        return "dairy"
    if any(k in low for k in ("tomat", "gurke", "paprika", "zwiebel", "kartoffel", "möhre", "salat", "rucola", "apfel", "banane", "orange", "mango", "kiwi", "gemüse", "obst", "kohl", "pilz", "beere")):
        return "produce"
    if any(k in low for k in ("tiefkühl", "tk", "pizza", "eis", "kroketten", "pommes")):
        return "frozen"
    if any(k in low for k in ("kaffee", "tee", "saft", "wasser", "cola", "pepsi")):
        return "drinks"
    if any(k in low for k in ("schokolade", "keks", "waffel", "chips", "gebäck", "berliner")):
        return "snacks"
    if any(k in low for k in ("brot", "baguette", "ciabatta", "brötchen", "partykranz", "nudeln", "pasta", "reis", "mais", "bohne", "öl", "mehl")):
        return "pantry"
    return "other"


def translate_ru(de_name: str, desc: str = "") -> str:
    low_name = de_name.lower()
    hits = []
    for pat, ru in RU_DICT:
        if re.search(pat, low_name):
            if ru not in hits:
                hits.append(ru)
            if len(hits) >= 2:
                break
    if not hits and desc:
        low_desc = desc.lower()
        for pat, ru in RU_DICT:
            if pat == "saft":
                continue
            if re.search(pat, low_desc):
                if ru not in hits:
                    hits.append(ru)
                if len(hits) >= 2:
                    break
    return " / ".join(hits) if hits else ""


def is_clean_food(name: str, desc: str, cat: str = "") -> bool:
    if cat in EXCLUDE_CATS:
        return False
    low = f"{name} {desc}".lower()
    if any(w in low for w in ALCOHOL_WORDS):
        return False
    if any(w in low for w in NON_FOOD_WORDS):
        return False
    return True


def fetch_text(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "ignore")


def fetch_edeka_022757(today: str) -> list[dict]:
    raw = fetch_text(EDEKA_URL)
    arts = re.findall(r"<article\b[^>]*>.*?</article>", raw, re.S)
    out = []
    seen = set()
    for a in arts:
        ev_m = re.search(r'data-tracking-event="([^"]*expiration_date[^"]*)"', a)
        if not ev_m:
            continue
        try:
            ev = json.loads(H.unescape(ev_m.group(1)))
        except Exception:
            continue
        if not isinstance(ev, list) or len(ev) < 2 or not isinstance(ev[1], dict):
            continue
        d = ev[1]
        pid = str(d.get("promotion_id") or "")
        name = re.sub(r"\s+", " ", (d.get("promotion_item_name") or "")).strip()
        price = d.get("promotion_item_price")
        exp = (d.get("promotion_item_expiration_date") or "")[:10]
        cat_de = d.get("promotion_item_category") or "Sonstiges"
        if not name or price is None or not pid or pid in seen:
            continue
        if exp and exp < today:
            continue
        desc_m = re.search(r'<p class="line-clamp-2">\s*(.*?)\s*</p>', a, re.S)
        desc = re.sub(r"\s+", " ", H.unescape(desc_m.group(1))).strip() if desc_m else ""
        if not is_clean_food(name, desc, cat_de):
            continue
        seen.add(pid)
        img_m = re.search(r'src="(https://offer-images\.api\.edeka/[^"]+)"', a)
        brand = (d.get("promotion_item_brand") or "").strip()
        promo_type = (d.get("promotion_item_type") or "").strip()
        size_m = re.search(r"\b(\d+(?:[.,]\d+)?\s*(?:g|kg|ml|l|Stück|Packung|Bund|Beutel|Dose|Glas|Becher))\b", desc, re.I)
        size = size_m.group(1) if size_m else ""
        is_app = "app" in a.lower() and "edeka app" in (desc.lower() + " " + promo_type.lower())
        badge = "EDEKA App" if is_app else (promo_type if promo_type else "Акция")
        out.append({
            "id": f"edeka-{pid}",
            "store": "edeka",
            "deName": name,
            "ruName": translate_ru(name, desc),
            "brand": brand,
            "desc": desc[:140],
            "size": size,
            "price": round(float(price), 2),
            "badge": badge,
            "category": CAT_MAP.get(cat_de, guess_cat(name, desc)),
            "validTo": exp,
            "img": img_m.group(1) if img_m else "",
        })
    return out


def find_latest_kaufda_lidl_urls() -> list[str]:
    urls = []
    for src in (KAUFDA_INSIGHTS_URL, KAUFDA_SEARCH_LIDL):
        try:
            raw = fetch_text(src, timeout=12)
            found = re.findall(r"https://www\.kaufda\.de/insights/lidl-prospekt-[a-z0-9\-]+/", raw)
            for u in found:
                if u not in urls:
                    urls.append(u)
        except Exception:
            continue
    return urls[:3]


def parse_article_price_sentences(raw_html: str, default_valid_to: str) -> list[dict]:
    """Extract clean food deals from kaufDA Lidl article prose paragraphs."""
    # Keep text inside <p> tags
    paras = re.findall(r"<p\b[^>]*>(.*?)</p>", raw_html, re.S)
    results = []
    seen = set()
    # Pattern: "<Name> ... (kostet|kosten|gibt es|bekommt ihr) ... <price> Euro (je/für <size>)?"
    pat = re.compile(
        r"([A-ZÄÖÜ][A-Za-zÄÖÜäöüß0-9\-\s'/&]{2,55}?)\s+"
        r"(?:kostet|kosten|gibt es|bekommt ihr|findet ihr|ist)\s+"
        r"(?:beispielhaft\s+|im\s+[^,]{1,25}\s+|mit\s+Lidl\s+Plus\s+für\s+|in\s+verschiedenen\s+Sorten\s+(?:für\s+|mit\s+Lidl\s+Plus\s+für\s+)?|für\s+|ab\s+)?"
        r"(\d{1,2},\d{2})\s*Euro"
        r"(?:\s+(?:je|für)\s+([^.,;]{1,30}))?",
    )
    bad_starts = ("Mit ", "Dazu ", "So ", "Wer ", "Als ", "Auch ", "Für ", "Im ", "Bei ", "In ", "Der ", "Die ", "Das ", "Ein ", "Eine ")
    for p in paras:
        clean = re.sub(r"<[^>]+>", " ", H.unescape(p))
        clean = re.sub(r"\s+", " ", clean).strip()
        if "Euro" not in clean:
            continue
        for sent in re.split(r"(?<=[.!?])\s+", clean):
            m = pat.search(sent)
            if not m:
                continue
            raw_name = m.group(1).strip()
            for pref in bad_starts:
                if raw_name.startswith(pref):
                    raw_name = raw_name[len(pref):].strip()
            # Drop leading clauses before comma
            if "," in raw_name:
                raw_name = raw_name.split(",")[-1].strip()
            raw_name = re.sub(r"^(?:frische[sn]?|ganze[sn]?)\s+", "", raw_name, flags=re.I).strip()
            if len(raw_name) < 3 or len(raw_name) > 55:
                continue
            ru = translate_ru(raw_name)
            if not ru:
                # Only keep prose-extracted items we confidently recognize as food
                continue
            if not is_clean_food(raw_name, sent):
                continue
            price = round(float(m.group(2).replace(",", ".")), 2)
            size = (m.group(3) or "").strip()
            key = f"{raw_name.lower()}|{price}"
            if key in seen:
                continue
            seen.add(key)
            is_plus = "lidl plus" in sent.lower()
            results.append({
                "id": f"lidl-txt-{abs(hash(key)) % 10**9}",
                "store": "lidl",
                "deName": raw_name,
                "ruName": ru,
                "brand": "",
                "desc": size or "",
                "size": size[:24] if size else "",
                "price": price,
                "badge": "Lidl Plus" if is_plus else "Акция",
                "category": guess_cat(raw_name, sent),
                "validTo": default_valid_to,
                "img": "",
            })
    return results


def fetch_lidl_flyer_info(today: str) -> dict:
    try:
        raw = fetch_text(LIDL_PROSPEKT_URL)
        slugs = sorted(set(re.findall(r"aktionsprospekt-(\d{2}-\d{2}-\d{4})-(\d{2}-\d{2}-\d{4})-([a-z0-9]+)", raw)))
        active = None
        for s_str, e_str, h_id in slugs:
            s_dt = dt.datetime.strptime(s_str, "%d-%m-%Y").strftime("%Y-%m-%d")
            e_dt = dt.datetime.strptime(e_str, "%d-%m-%Y").strftime("%Y-%m-%d")
            if s_dt <= today <= e_dt:
                active = (s_dt, e_dt, f"aktionsprospekt-{s_str}-{e_str}-{h_id}")
                break
        if not active and slugs:
            s_str, e_str, h_id = slugs[0]
            s_dt = dt.datetime.strptime(s_str, "%d-%m-%Y").strftime("%Y-%m-%d")
            e_dt = dt.datetime.strptime(e_str, "%d-%m-%Y").strftime("%Y-%m-%d")
            active = (s_dt, e_dt, f"aktionsprospekt-{s_str}-{e_str}-{h_id}")
        if active:
            return {
                "validFrom": active[0],
                "validTo": active[1],
                "url": f"https://www.lidl.de/l/prospekte/{active[2]}/ar/0",
            }
    except Exception:
        pass
    return {"validFrom": "", "validTo": "", "url": LIDL_PROSPEKT_URL}


def fetch_lidl_deals_auto(today: str, default_valid_to: str) -> list[dict]:
    """Fetch structured JSON offers + recognized food prose deals from kaufDA Lidl articles."""
    out = []
    seen = set()
    dec = json.JSONDecoder()
    for art_url in find_latest_kaufda_lidl_urls():
        try:
            raw = fetch_text(art_url, timeout=15)
        except Exception:
            continue
        # 1. Structured JSON offers embedded by kaufDA
        for m in re.finditer(r'"offers"\s*:\s*\[', raw):
            try:
                arr, _ = dec.raw_decode(raw[m.end() - 1:])
            except Exception:
                continue
            if not isinstance(arr, list):
                continue
            for o in arr:
                if not isinstance(o, dict):
                    continue
                pub = (o.get("publisherName") or "").lower()
                if pub and "lidl" not in pub:
                    continue
                title = (o.get("title") or "").strip()
                desc = (o.get("description") or "").strip()
                brand = (o.get("brand") or "").strip()
                prices = o.get("prices") or {}
                mp = prices.get("mainPrice")
                if not title or mp is None:
                    continue
                exp = (o.get("validUntil") or "")[:10] or default_valid_to
                if exp and exp < today:
                    continue
                if not is_clean_food(title, desc):
                    continue
                key = f"{title.lower()}|{mp}"
                if key in seen:
                    continue
                seen.add(key)
                per = (prices.get("priceByBaseUnit") or "").strip()
                img_obj = o.get("offerImages") or []
                img = ""
                if isinstance(img_obj, list) and img_obj:
                    first = img_obj[0]
                    if isinstance(first, dict):
                        img = first.get("url") or first.get("large") or first.get("normal") or ""
                    elif isinstance(first, str):
                        img = first
                out.append({
                    "id": f"lidl-{o.get('id') or abs(hash(key)) % 10**9}",
                    "store": "lidl",
                    "deName": title,
                    "ruName": translate_ru(title, desc),
                    "brand": brand,
                    "desc": per or desc[:120],
                    "size": per[:24] if per else "",
                    "price": round(float(mp), 2),
                    "badge": "Акция",
                    "category": guess_cat(title, desc),
                    "validTo": exp,
                    "img": img,
                })
        # 2. Food prose items recognized by RU_DICT (covers meat/poultry/dairy/pantry in article text)
        for p_item in parse_article_price_sentences(raw, default_valid_to):
            key = f"{p_item['deName'].lower()}|{p_item['price']}"
            # Skip near-duplicates already in structured JSON
            if any(p_item["price"] == x["price"] and p_item["deName"].lower()[:10] in x["deName"].lower() for x in out):
                continue
            if key in seen:
                continue
            seen.add(key)
            out.append(p_item)
    return out


def week_label(today_dt: dt.date) -> str:
    iso = today_dt.isocalendar()
    mon = today_dt - dt.timedelta(days=today_dt.weekday())
    sat = mon + dt.timedelta(days=5)
    return f"KW {iso.week} · {mon.strftime('%d.%m')}–{sat.strftime('%d.%m.%Y')}"


def main() -> None:
    tz = ZoneInfo("Europe/Berlin")
    now = dt.datetime.now(tz)
    today = now.strftime("%Y-%m-%d")

    lidl_info = fetch_lidl_flyer_info(today)
    lidl_valid_to = lidl_info.get("validTo") or (now.date() + dt.timedelta(days=(5 - now.weekday()) % 7)).strftime("%Y-%m-%d")

    # Fetch E center Sorge (022757)
    edeka_deals = []
    try:
        edeka_deals = fetch_edeka_022757(today)
        print(f"Fetched {len(edeka_deals)} active food offers from E center Sorge (022757)")
    except Exception as e:
        print(f"WARNING: EDEKA fetch failed: {e}")

    # Fetch Lidl automatically from kaufDA latest Lidl Prospekt article
    lidl_deals = []
    try:
        lidl_deals = fetch_lidl_deals_auto(today, lidl_valid_to)
        print(f"Auto-fetched {len(lidl_deals)} active food offers for Lidl from kaufDA")
    except Exception as e:
        print(f"WARNING: Lidl fetch failed: {e}")

    # Fallbacks keep only NON-EXPIRED items from previous deals.json
    if os.path.exists(DEALS_PATH):
        try:
            with open(DEALS_PATH, "r", encoding="utf-8") as f:
                old = json.load(f)
            if not edeka_deals:
                edeka_deals = [
                    d for d in old.get("deals", [])
                    if d.get("store") == "edeka" and (not d.get("validTo") or d["validTo"] >= today)
                ]
            if len(lidl_deals) < 3:
                old_lidl = [
                    d for d in old.get("deals", [])
                    if d.get("store") == "lidl" and (not d.get("validTo") or d["validTo"] >= today)
                ]
                seen_l = {(d["deName"].lower(), d["price"]) for d in lidl_deals}
                for ol in old_lidl:
                    if (ol["deName"].lower(), ol["price"]) not in seen_l:
                        lidl_deals.append(ol)
        except Exception:
            pass

    all_deals = lidl_deals + edeka_deals
    payload = {
        "updatedAt": now.strftime("%Y-%m-%d %H:%M"),
        "weekLabel": week_label(now.date()),
        "lidlFlyerUrl": lidl_info.get("url") or LIDL_PROSPEKT_URL,
        "lidlValidTo": lidl_valid_to,
        "edekaCount": len(edeka_deals),
        "lidlCount": len(lidl_deals),
        "deals": all_deals,
    }
    with open(DEALS_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Wrote {len(all_deals)} total active deals (Lidl={len(lidl_deals)}, EDEKA={len(edeka_deals)})")


if __name__ == "__main__":
    main()
