#!/usr/bin/env python3
"""Fetch current live offers for E center Sorge (Forchheim, market 022757) and
current Lidl Aktionsprospekt metadata/deals, translate common German product
names into Russian, drop expired deals, and write deals.json.

Uses only Python stdlib so GitHub Actions needs zero pip installs.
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
UA = "Python-urllib/3.12"

# Longest phrases first for clean DE -> RU hints / search keywords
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
    ("rinderfilet|roastbeef", "Говядина (вырезка/ростбиф)"),
    ("rinder", "Говядина"),
    ("schweinefilet", "Свиная вырезка"),
    ("schweine", "Свинина"),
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
    ("margerine|margarine", "Маргарин"),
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
    ("baguette", "Багет"),
    ("ciabatta", "Чиабатта"),
    ("croissant", "Круассан"),
    ("brötchen", "Булочки"),
    ("toast", "Тостовый хлеб"),
    ("brot", "Хлеб"),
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

# Categories to keep as food (exclude alcohol/non-food noise unless searched? Keep Getränke/Sonstiges lightly filtered)
EXCLUDE_CATS = {"Tiernahrung"}
ALCOHOL_WORDS = (
    "sekt", "prosecco", "wein", "whiskey", "whisky", "wodka", "vodka", "rum",
    "gin", "likör", "likoer", "bier", "krombacher", "paulaner", "augustiner",
    "glühwein", "baileys", "jules mumm", "jim beam", "johnnie walker",
    "glenfiddich", "jagermeister", "jägermeister", "aperol", "champagner",
    "sprizz", "spritz", "feuerwerk", "raclette-grill", "raketen",
)
NON_FOOD_WORDS = (
    "pril", "spülmittel", "waschmittel", "toilettenpapier", "küchentücher",
    "zahnpasta", "duschgel", "shampoo", "deo ", "creme ", "hund", "katze",
    "blumen", "orchidee", "kerze", "batterie", "tischdecke",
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


def is_clean_food(name: str, desc: str, cat: str) -> bool:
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
        # Try detect App-Preis
        is_app = "app" in (a.lower()) and "edeka app" in (desc.lower() + " " + promo_type.lower())
        badge = "EDEKA App" if is_app else (promo_type if promo_type else "Акция")
        ru = translate_ru(name, desc)
        out.append({
            "id": f"edeka-{pid}",
            "store": "edeka",
            "deName": name,
            "ruName": ru,
            "brand": brand,
            "desc": desc[:140],
            "size": size,
            "price": round(float(price), 2),
            "badge": badge,
            "category": CAT_MAP.get(cat_de, "other"),
            "validTo": exp,
            "img": img_m.group(1) if img_m else "",
        })
    return out


def fetch_lidl_flyer_info(today: str) -> dict:
    """Return latest active Lidl Aktionsprospekt metadata (URL, start, end)."""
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


def load_existing_lidl(today: str) -> list[dict]:
    if not os.path.exists(DEALS_PATH):
        return []
    try:
        with open(DEALS_PATH, "r", encoding="utf-8") as f:
            old = json.load(f)
        return [
            d for d in old.get("deals", [])
            if d.get("store") == "lidl" and (not d.get("validTo") or d["validTo"] >= today)
        ]
    except Exception:
        return []


def week_label(today_dt: dt.date) -> str:
    iso = today_dt.isocalendar()
    mon = today_dt - dt.timedelta(days=today_dt.weekday())
    sat = mon + dt.timedelta(days=5)
    return f"KW {iso.week} · {mon.strftime('%d.%m')}–{sat.strftime('%d.%m.%Y')}"


def main() -> None:
    tz = ZoneInfo("Europe/Berlin")
    now = dt.datetime.now(tz)
    today = now.strftime("%Y-%m-%d")

    edeka_deals = []
    try:
        edeka_deals = fetch_edeka_022757(today)
        print(f"Fetched {len(edeka_deals)} active food offers from E center Sorge (022757)")
    except Exception as e:
        print(f"WARNING: EDEKA fetch failed: {e}")

    lidl_info = fetch_lidl_flyer_info(today)
    lidl_deals = load_existing_lidl(today)
    print(f"Kept {len(lidl_deals)} non-expired Lidl offers; active flyer -> {lidl_info.get('url')}")

    # If EDEKA fetch failed entirely, keep existing non-expired EDEKA deals
    if not edeka_deals and os.path.exists(DEALS_PATH):
        try:
            with open(DEALS_PATH, "r", encoding="utf-8") as f:
                old = json.load(f)
            edeka_deals = [
                d for d in old.get("deals", [])
                if d.get("store") == "edeka" and (not d.get("validTo") or d["validTo"] >= today)
            ]
            print(f"Fallback kept {len(edeka_deals)} existing EDEKA offers")
        except Exception:
            pass

    all_deals = lidl_deals + edeka_deals
    payload = {
        "updatedAt": now.strftime("%Y-%m-%d %H:%M"),
        "weekLabel": week_label(now.date()),
        "lidlFlyerUrl": lidl_info.get("url") or LIDL_PROSPEKT_URL,
        "lidlValidTo": lidl_info.get("validTo") or "",
        "edekaCount": len(edeka_deals),
        "lidlCount": len(lidl_deals),
        "deals": all_deals,
    }
    with open(DEALS_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Wrote {len(all_deals)} total active deals to {DEALS_PATH}")


if __name__ == "__main__":
    main()
