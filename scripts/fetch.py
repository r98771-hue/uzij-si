#!/usr/bin/env python3
"""Stáhne veřejné akce z otevřených zdrojů a zapíše docs/data/events.json.
Když zdroj selže, ponechá jeho poslední data (s časem posledního úspěšného stažení)."""
import html, json, re, sys, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone, date
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Prague")
OUT = Path(__file__).resolve().parent.parent / "docs" / "data" / "events.json"
UA = {"User-Agent": "uzij.si event aggregator (+https://github.com/r98771-hue/uzij-si)"}

BRNO_URL = "https://services6.arcgis.com/fUWVlHWZNxUvTUh8/arcgis/rest/services/Events/FeatureServer/0/query"

def get_json(url, params):
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params), headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)

def clean(s):
    s = html.unescape(s or "").replace("\xa0", " ")
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()

def to_date(ms):
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000, timezone.utc).astimezone(TZ).date()

BRNO_DLOUHE_DNY = 60

def brno_noise(name, cats, df, dt):
    """Trvalé průvodcovské služby (např. 2021-2050), dlouhodobé kurzy/kroužky a programy jen pro školy."""
    n = name.lower()
    c = {x.strip() for x in cats.split(",") if x.strip()}
    days = (dt - df).days
    if "pro školy" in n: return True
    if days > 365 and "Výstava" not in c: return True          # trvalé služby a celoroční kurzy
    if days > BRNO_DLOUHE_DNY:
        if "Komentované prohlídky" in c: return True
        if "Výstava" in c: return False                         # dlouhodobé výstavy jsou v pořádku
        if "Veletrhy / vzdělávací" in c: return True            # kurzy, kroužky, dílny
        if re.search(r"\bkurz|krouž|díln|prohlíd|průvodc|\btras[ay]\b", n): return True
    return False

def map_brno(cats):
    c = {x.strip() for x in (cats or "").split(",") if x.strip()}
    if "Sport" in c: return "Sport"
    if "Výstava" in c: return "Výstavy a galerie"
    if "Divadlo" in c or "Tanec" in c: return "Divadlo"
    if "Hudba" in c: return "Koncerty"
    if any("film" in x.lower() or "kino" in x.lower() for x in c): return "Kino"
    return "Ostatní"

def fetch_brno(today):
    feats, offset = [], 0
    while True:
        d = get_json(BRNO_URL, {"where": "1=1", "outFields": "ID,name,url,categories,date_from,date_to,address,tickets",
                                 "returnGeometry": "false", "f": "json", "resultOffset": offset,
                                 "resultRecordCount": 1000, "orderByFields": "ObjectId"})
        if "error" in d: raise RuntimeError(d["error"])
        page = d.get("features", [])
        feats += page
        if not d.get("exceededTransferLimit") or not page: break
        offset += len(page)
    out = []
    for f in feats:
        a = f["attributes"]
        df, dt = to_date(a.get("date_from")), to_date(a.get("date_to"))
        dt = dt or df
        if not df or dt < today: continue
        if brno_noise(clean(a.get("name")), a.get("categories") or "", df, dt): continue
        addr = clean(a.get("address"))
        out.append({
            "id": f"brno-{a['ID']}", "name": clean(a.get("name")),
            "date_from": df.isoformat(), "date_to": dt.isoformat(), "time": None,
            "place": addr, "city": "Brno", "region": "jihomoravsky",
            "category": map_brno(a.get("categories")), "source_categories": clean(a.get("categories")),
            "url": a.get("url") or "https://www.gotobrno.cz/", "source": "brno",
        })
    return out


def get_html(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (uzij.si; +https://uzij.si)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")

# Domácí kluby -> (město, kraj). Klíč = název týmu tak, jak ho uvádí oficiální web soutěže.
HOKEJ_TYMY = {
    "HC Sparta Praha": ("Praha", "praha"), "HC Slavia Praha": ("Praha", "praha"),
    "Rytíři Kladno": ("Kladno", "stredocesky"), "BK Mladá Boleslav": ("Mladá Boleslav", "stredocesky"),
    "SC Retia Kolín": ("Kolín", "stredocesky"),
    "Banes Motor Č. Budějovice": ("České Budějovice", "jihocesky"), "HC Tábor": ("Tábor", "jihocesky"),
    "HC Škoda Plzeň": ("Plzeň", "plzensky"),
    "BYD Energie Karlovy Vary": ("Karlovy Vary", "karlovarsky"), "HC Baník Sokolov": ("Sokolov", "karlovarsky"),
    "HC VERVA Litvínov": ("Litvínov", "ustecky"), "HC Stadion Litoměřice": ("Litoměřice", "ustecky"),
    "Piráti Chomutov": ("Chomutov", "ustecky"),
    "Bílí Tygři Liberec": ("Liberec", "liberecky"),
    "Mountfield HK": ("Hradec Králové", "kralovehradecky"),
    "HC Dynamo Pardubice": ("Pardubice", "pardubicky"), "HC Dynamo Pardubice B": ("", "pardubicky"),
    "HC Dukla Jihlava": ("Jihlava", "vysocina"), "Horácká Slavia Třebíč": ("Třebíč", "vysocina"),
    "HC Kometa Brno": ("Brno", "jihomoravsky"),
    "HC Olomouc": ("Olomouc", "olomoucky"), "HC ZUBR Přerov": ("Přerov", "olomoucky"),
    "RI OKNA Berani Zlín": ("Zlín", "zlinsky"), "VHK ROBE Vsetín": ("Vsetín", "zlinsky"),
    "HC VÍTKOVICE RIDERA": ("Ostrava", "moravskoslezsky"), "HC Oceláři Třinec": ("Třinec", "moravskoslezsky"),
    "HC Frýdek-Místek": ("Frýdek-Místek", "moravskoslezsky"), "AZ Havířov": ("Havířov", "moravskoslezsky"),
}
FOTBAL_TYMY = {
    "AC Sparta Praha": ("Praha", "praha"), "SK Slavia Praha": ("Praha", "praha"), "Bohemians Praha 1905": ("Praha", "praha"),
    "FK Mladá Boleslav": ("Mladá Boleslav", "stredocesky"), "FC Viktoria Plzeň": ("Plzeň", "plzensky"),
    "FK Teplice": ("Teplice", "ustecky"), "FC Slovan Liberec": ("Liberec", "liberecky"), "FK Jablonec": ("Jablonec nad Nisou", "liberecky"),
    "FC Hradec Králové": ("Hradec Králové", "kralovehradecky"), "FK Pardubice": ("Pardubice", "pardubicky"),
    "FC Zbrojovka Brno": ("Brno", "jihomoravsky"), "SK Artis Brno": ("Brno", "jihomoravsky"),
    "SK Sigma Olomouc": ("Olomouc", "olomoucky"), "FC Zlín": ("Zlín", "zlinsky"), "1.FC Slovácko": ("Uherské Hradiště", "zlinsky"),
    "FC Baník Ostrava": ("Ostrava", "moravskoslezsky"),
}
HORIZONT_DNY = 61

def parse_hokej_cards(s):
    """Nová podoba hokej.cz (od 12/2026): karty <div class="match-infoContainer">.
    Vrací (id zápasu, domácí, hosté, den, měsíc, rok, čas)."""
    out = []
    for card in s.split('match-infoContainer')[1:]:
        card = card.split('match-tabsContainer')[0]
        href = re.search(r'href="/zapas/(\d+)"', card)
        left = re.search(r'match-team--left">(.*?)</a>', card, re.S)
        right = re.search(r'match-team--right">(.*?)</a>', card, re.S)
        if not (href and left and right): continue
        home = re.search(r'alt="([^"]*)"', left.group(1))
        away = re.search(r'alt="([^"]*)"', right.group(1))
        m = re.search(r'(\d+)\.\s*(\d+)\.\s*(\d{4})(?:\s*(?:•|&bull;)\s*(\d{1,2}:\d{2}))?', card)
        if not (home and away and m): continue
        out.append((href.group(1), clean(home.group(1)), clean(away.group(1)),
                    int(m.group(1)), int(m.group(2)), int(m.group(3)), (m.group(4) or "").strip()))
    return out

def parse_hokej_rows(s, sezona):
    """Původní podoba hokej.cz: řádky <tr data-href="/zapas/...">."""
    out = []
    for href, r in re.findall(r'<tr data-href="(/zapas/\d+)" class="js-preview__link">(.*?)</tr>', s, re.S):
        names = re.findall(r'preview__name--long">([^<]*)<', r)
        m = re.search(r'preview__mobile.*?col-1_3">[^<]*</div>\s*<div class="col-1_3">(\d+)\. ?(\d+)\.</div>\s*<div class="col-1_3">([^<]*)</div>', r, re.S)
        if len(names) < 2 or not m: continue
        mo = int(m.group(2))
        out.append((href.rsplit("/", 1)[1], clean(names[0]), clean(names[1]), int(m.group(1)), mo,
                    sezona if mo >= 7 else sezona + 1, m.group(3).strip()))
    return out

def fetch_hokej(today):
    out, seen = [], set()
    for liga, slug in (("Tipsport extraliga", "tipsport-extraliga"), ("Maxa liga", "maxa-liga")):
        sezona = today.year if today.month >= 7 else today.year - 1
        s = get_html(f"https://www.hokej.cz/{slug}/zapasy?matchList-filter-season={sezona}&matchList-filter-competition=")
        rows = parse_hokej_cards(s) or parse_hokej_rows(s, sezona)
        if not rows: raise RuntimeError(f"{liga}: stránka neobsahuje žádné zápasy (změněná struktura?)")
        for mid, home, away, d, mo, y, cas in rows:
            dt = date(y, mo, d)
            if dt < today or (dt - today).days > HORIZONT_DNY: continue
            if home not in HOKEJ_TYMY: print(f"[hokej] neznámý tým {home}", file=sys.stderr); continue
            if mid in seen: continue
            seen.add(mid)
            city, reg = HOKEJ_TYMY[home]
            out.append({"id": "hokej-" + mid, "name": f"{home} – {away} (hokej, {liga})",
                        "date_from": dt.isoformat(), "date_to": dt.isoformat(), "time": cas or None,
                        "place": "", "city": city, "region": reg, "category": "Sport",
                        "source_categories": f"Sport, Hokej, {liga}", "url": "https://www.hokej.cz/zapas/" + mid, "source": "hokej"})
    if not out: raise RuntimeError("žádné zápasy")
    return out

def fetch_fotbal(today):
    s = get_html("https://www.chanceliga.cz/rozpis-zapasu")
    out = []
    for g in re.findall(r'<tr class="game">(.*?)</tr>', s, re.S):
        m = re.search(r'(\d\d)/(\d\d)/(\d{4})', g)
        home = re.search(r'team home.*?hidden-xs">([^<]*)', g, re.S)
        away = re.search(r'team away.*?hidden-xs">([^<]*)', g, re.S)
        link = re.search(r'href="(/zapas/[^"]+)"', g)
        if not (m and home and away and link): continue
        dt = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if dt < today or (dt - today).days > HORIZONT_DNY: continue
        t = re.search(r'class="time[^"]*">([^<]*)<', g)
        home, away = clean(home.group(1)), clean(away.group(1))
        if home not in FOTBAL_TYMY: print(f"[fotbal] neznámý tým {home}", file=sys.stderr); continue
        city, reg = FOTBAL_TYMY[home]
        out.append({"id": "fotbal-" + link.group(1).split("/")[2], "name": f"{home} – {away} (fotbal, Chance Liga)",
                    "date_from": dt.isoformat(), "date_to": dt.isoformat(), "time": (t.group(1).strip() if t else "") or None,
                    "place": "", "city": city, "region": reg, "category": "Sport",
                    "source_categories": "Sport, Fotbal, Chance Liga", "url": "https://www.chanceliga.cz" + link.group(1), "source": "fotbal"})
    if not out: raise RuntimeError("žádné zápasy")
    return out

CURATED = Path(__file__).resolve().parent / "curated"

def fetch_poradatele(today):
    """Ručně ověřené akce z oficiálních zdrojů pořadatelů (scripts/curated/<kraj>.json)."""
    out = []
    for f in sorted(CURATED.glob("*.json")):
        for e in json.loads(f.read_text("utf-8")):
            if e["date_to"] < today.isoformat(): continue
            e.setdefault("time", None); e.setdefault("source", "poradatele")
            out.append(e)
    return out

# ---------------------------------------------------------------------------
# Fáze 1 – pražský pilot: oficiální programy pořadatelů + rozcestník Prague City Tourism
# ---------------------------------------------------------------------------
import gzip, unicodedata, urllib.robotparser
from datetime import timedelta

BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
PRAHA_DNY = 60          # okno pro programy divadel, koncertních sálů a hal
PRAHA_FEST_DNY = 90     # festivaly (mj. filmové pro kategorii Kino) bereme o něco dopředu
_ROBOTS = {}

def robots_allowed(url):
    """Ověří robots.txt daného webu pro našeho robota. Když robots.txt nejde stáhnout (4xx), považuje se za povolené."""
    u = urllib.parse.urlsplit(url)
    base = f"{u.scheme}://{u.netloc}"
    if base not in _ROBOTS:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": BROWSER_UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                rp.parse(r.read().decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            if e.code in (401, 403): rp.disallow_all = True
            else: rp.allow_all = True
        except Exception:
            rp.allow_all = True
        _ROBOTS[base] = rp
    return _ROBOTS[base].can_fetch(UA["User-Agent"], url)

def fetch_page(url, browser=False):
    if not robots_allowed(url):
        raise RuntimeError(f"robots.txt zakazuje stahování {url}")
    req = urllib.request.Request(url, headers={
        "User-Agent": BROWSER_UA if browser else UA["User-Agent"],
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "cs,en;q=0.8", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip": raw = gzip.decompress(raw)
        return raw.decode("utf-8", "replace")

def nodia(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn").lower()

def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", nodia(s)).strip("-")[:60]

def praha_event(source, name, df, dt, time, place, category, cats, url, organizer, organizer_url, ident=None):
    df = df.isoformat() if isinstance(df, date) else df
    dt = dt.isoformat() if isinstance(dt, date) else (dt or df)
    return {"id": f"{source}-{ident or slugify(name)}-{df}", "name": name, "date_from": df, "date_to": dt,
            "time": time or None, "place": place or "", "city": "Praha", "region": "praha", "category": category,
            "source_categories": ", ".join(dict.fromkeys(c for c in cats if c)), "url": url, "source": source,
            "organizer": organizer, "organizer_url": organizer_url}

def cz_date(d, m, y):
    return date(int(y), int(m), int(d))

def in_window(today, df, dt, days):
    return dt >= today and df <= today + timedelta(days=days)

FAMILY_RE = re.compile(r"pro celou rodinu|pro děti|pro deti|pro rodiny|děti s rodiči|rodinn", re.I)

def fetch_nd(today):
    """Národní divadlo – program všech scén. Jedna položka na inscenaci (nejbližší představení, přednost má premiéra)."""
    s = fetch_page("https://www.narodni-divadlo.cz/cs/program")
    rows = []
    for p in s.split("ProgrammeRowItem__Wrapper-sc")[1:]:
        st = re.search(r'itemProp="startDate" content="([^"]+)"', p)
        nm = re.search(r'itemProp="name">(.*?)</span>', p, re.S)
        href = re.search(r'href="(/cs/predstaveni/[^"]+)"', p)
        if not (st and nm and href): continue
        place = re.search(r'ProgrammeRowItem__Place-sc-[^"]*">([^<]*)<', p)
        cat = re.search(r'ProgrammeRowItem__CategoryLabel-sc-[^"]*">([^<]*)<', p)
        tags = [clean(t) for t in re.findall(r'Tag__Wrapper-sc-[^"]*">([^<]*)<', p)]
        rows.append((datetime.fromisoformat(st.group(1)), clean(nm.group(1)), html.unescape(href.group(1)),
                     clean(place.group(1)) if place else "", clean(cat.group(1)) if cat else "", tags))
    if not rows: raise RuntimeError("program ND: nenalezena žádná představení (změněná struktura?)")
    groups = {}
    for start, name, href, place, cat, tags in rows:
        d = start.astimezone(TZ).date()
        if not in_window(today, d, d, PRAHA_DNY): continue
        if any(t in ("Zrušeno",) for t in tags): continue
        if "Pro školy" in tags and not any(FAMILY_RE.search(t) for t in tags): continue
        premiere = any(re.fullmatch(r"(\d\. )?premiéra|předpremiéra", t.lower()) for t in tags)
        groups.setdefault(nodia(name), []).append((not premiere, start, name, href, place, cat, tags, premiere))
    out = []
    for key, items in groups.items():
        items.sort(key=lambda x: (x[0], x[1]))
        _, start, name, href, place, cat, tags, premiere = items[0]
        start = start.astimezone(TZ)
        family = any(FAMILY_RE.search(t) for it in items for t in it[6])
        label = name + (f" ({cat.lower()})" if cat and cat.lower() not in name.lower() else "")
        cats = ["Divadlo", cat] + [t for t in tags if t in ("Premiéra", "1. premiéra", "2. premiéra", "Předpremiéra", "Premiérový titul")]
        if premiere and not any("Premiéra" in c or "premiéra" in c for c in cats): cats.append("Premiéra")
        if family: cats.append("Pro rodiny")
        out.append(praha_event("nd", label, start.date(), start.date(), start.strftime("%H:%M"), place,
                               "Koncerty" if cat == "Koncert" else "Divadlo", cats,
                               "https://www.narodni-divadlo.cz" + href, "Národní divadlo", "https://www.narodni-divadlo.cz/",
                               ident=slugify(href.split("?")[0].rsplit("/", 1)[1])))
    return out

CF_TOUR = {"Evropské turné", "Londýn", "Vídeň", "Hamburk", "Amsterdam", "Linec"}

def fetch_cf(today):
    """Česká filharmonie – program. Stránkování ?stranka=N (robots zakazuje jen /umbraco/ a URL s '&')."""
    rows, seen_pages = [], 0
    for page in range(1, 8):
        url = "https://www.ceskafilharmonie.cz/program/" + (f"?stranka={page}" if page > 1 else "")
        s = fetch_page(url)
        parts = s.split('<div class="event-wrap">')[1:]
        if not parts: break
        seen_pages += 1
        last = None
        for p in parts:
            h = re.search(r'event__headline">.*?href="([^"]+)"[^>]*aria-label="([^"]*)"', p, re.S)
            ts = re.findall(r'<time class="term[^"]*" datetime="([^"]+)"', p)
            if not (h and ts): continue
            tags = [clean(t) for t in re.findall(r'badge[^"]*">([^<]*)<', p)]
            start = datetime.fromisoformat(html.unescape(ts[0])[:19] + html.unescape(ts[0])[-6:])
            rows.append((start, clean(h.group(2)), html.unescape(h.group(1)), tags))
            last = start.astimezone(TZ).date()
        if last and last > today + timedelta(days=PRAHA_DNY): break
    if not seen_pages or not rows: raise RuntimeError("program ČF: nenalezeny žádné koncerty (změněná struktura?)")
    groups = {}
    for start, name, href, tags in rows:
        d = start.astimezone(TZ).date()
        if not in_window(today, d, d, PRAHA_DNY): continue
        if "Generální zkouška" in tags or CF_TOUR & set(tags): continue
        groups.setdefault(nodia(name), []).append((start, name, href, tags))
    out = []
    for items in groups.values():
        items.sort(key=lambda x: x[0])
        first_day = items[0][0].astimezone(TZ).date()
        same_day = [it for it in items if it[0].astimezone(TZ).date() == first_day]
        evening = [it for it in same_day if it[0].astimezone(TZ).hour >= 17]
        start, name, href, tags = (evening or same_day)[0]
        start = start.astimezone(TZ)
        alltags = set(tags)
        family = any(FAMILY_RE.search(t) for t in alltags)
        cats = ["Koncerty", "Česká filharmonie"] + sorted(t for t in alltags if t and t not in ("Koncert",))
        if family: cats.append("Pro rodiny")
        workshop = "Workshop" in alltags
        out.append(praha_event("cf", name, start.date(), start.date(), start.strftime("%H:%M"), "Rudolfinum",
                               "Ostatní" if workshop else "Koncerty", cats,
                               urllib.parse.urljoin("https://www.ceskafilharmonie.cz/", href),
                               "Česká filharmonie", "https://www.ceskafilharmonie.cz/"))
    return out

O2_SPORT = re.compile(r"hokej|\bhc\b|sparta praha.*–|oktagon|florbal|superfinále|champions|turnaj|playoffs|mma|basketbal|volejbal|tenis|atletika|zápas", re.I)
O2_OTHER = re.compile(r"comic-con|festival chutí|gastro|veletrh|výstav|ples\b|stand-up|one man", re.I)

def fetch_o2(today):
    """O2 arena + O2 universum – jeden výpis /events/ (bez parametrů, robots zakazuje URL s '?')."""
    s = fetch_page("https://www.o2arena.cz/events/")
    blocks = s.split('<div class="event_preview')[1:]
    if not blocks: raise RuntimeError("O2: nenalezeny žádné akce (změněná struktura?)")
    out, seen = [], set()
    for b in blocks:
        t = re.search(r'<p class="time">([^<]*)</p>', b)
        a = re.search(r'<h3>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', b, re.S)
        perex = re.search(r'<p class="perex">(.*?)</p>', b, re.S)
        if not (t and a): continue
        name, url = clean(a.group(2)), html.unescape(a.group(1))
        if re.search(r"zrušeno|zruseno", name, re.I): continue
        tt = clean(t.group(1))
        m = re.match(r"(\d+)\.(\d+)\.(\d{4})(?:\s+(\d{1,2}:\d{2}))?(?:\s*-\s*(\d+)\.(\d+)\.(\d{4}))?", tt)
        if not m: continue
        df = cz_date(m.group(1), m.group(2), m.group(3))
        dt = cz_date(m.group(5), m.group(6), m.group(7)) if m.group(5) else df
        tm = m.group(4)
        if tm and len(tm) == 4: tm = "0" + tm
        if not in_window(today, df, dt, PRAHA_DNY): continue
        if re.search(r"prohlídk", name, re.I): continue
        universum = "o2universum" in url
        venue = "O2 universum" if universum else "O2 arena"
        text = name + " " + (clean(perex.group(1)) if perex else "")
        hockey = bool(re.search(r"hokej", text, re.I)) and bool(re.search(r"\bHC\b|sparta", name, re.I))
        if hockey: continue   # domácí zápasy Sparty už jsou z oficiálního rozpisu hokej.cz
        if O2_SPORT.search(text) and not re.search(r"in concert|koncert", text, re.I): cat = "Sport"
        elif O2_OTHER.search(name) or re.search(r"stand-up|silvestrovský speciál|one-man", text, re.I): cat = "Ostatní"
        else: cat = "Koncerty"
        if url in seen: continue
        seen.add(url)
        cats = [cat, venue] + (["Hokej"] if cat == "Sport" and "hokej" in text.lower() else [])
        if FAMILY_RE.search(text) or re.search(r"pro děti|rodin", text, re.I): cats.append("Pro rodiny")
        out.append(praha_event("o2", name, df, dt, tm, venue, cat, cats, url, venue,
                               "https://www.o2universum.cz/" if universum else "https://www.o2arena.cz/",
                               ident=slugify(url.rstrip("/").rsplit("/", 1)[1])))
    return out

def fetch_fk(today):
    s = fetch_page("https://www.forumkarlin.cz/program/")
    blocks = re.split(r'<div class="event(?=[ "])', s)[1:]
    if not blocks: raise RuntimeError("Forum Karlín: nenalezeny žádné akce (změněná struktura?)")
    out = []
    for b in blocks:
        cls = b[:15]
        a = re.search(r'<h3><a href="([^"]+)"[^>]*>(.*?)</a>', b, re.S)
        d = re.search(r'<div class="date">(.*?)</div>', b, re.S)
        p = re.search(r'<p>(.*?)</p>', b, re.S)
        if not (a and d): continue
        if "cancel" in cls or (p and re.search(r"zrušeno", clean(p.group(1)), re.I)): continue
        ds = re.findall(r"(\d+)\.\s*(\d+)\.\s*(\d{4})", d.group(1))
        if not ds: continue
        df = cz_date(*ds[0]); dt = cz_date(*ds[-1])
        if not in_window(today, df, dt, PRAHA_DNY): continue
        name, url = clean(a.group(2)), html.unescape(a.group(1))
        out.append(praha_event("fk", name, df, dt, None, "Forum Karlín", "Koncerty", ["Koncerty", "Forum Karlín"], url,
                               "Forum Karlín", "https://www.forumkarlin.cz/", ident=slugify(url.rstrip("/").rsplit("/", 1)[1])))
    return out

def fetch_ghmp(today):
    s = fetch_page("https://www.ghmp.cz/vystavy/", browser=True)
    blocks = s.split('article--exhibition')[1:]
    if not blocks: raise RuntimeError("GHMP: nenalezeny žádné výstavy (změněná struktura?)")
    out = []
    for b in blocks:
        href = re.search(r'href="(https://www\.ghmp\.cz/vystavy/[^"]+)"', b)
        h = re.search(r'<h3 class="article__title">(.*?)<span class="section__date">(.*?)</span>', b, re.S)
        if not (href and h) or "/page/" in href.group(1): continue
        title = clean(re.sub(r'<span class="title__sub">(.*?)</span>', r" – \1", h.group(1), flags=re.S))
        title = re.sub(r"\s+–\s*$", "", title)
        ds = re.findall(r"(\d+)\.\s*(\d+)\.\s*(\d{4})", h.group(2))
        if not ds: continue
        df = cz_date(*ds[0]); dt = cz_date(*ds[-1]) if len(ds) > 1 else df
        if dt < today: continue
        after = b[h.end():]
        pl = re.search(r"<p>(.*?)</p>", after, re.S)
        place = clean(pl.group(1)) if pl else ""
        out.append(praha_event("ghmp", title, df, dt, None, place, "Výstavy a galerie", ["Výstavy a galerie", "GHMP"],
                               href.group(1), "Galerie hlavního města Prahy", "https://www.ghmp.cz/",
                               ident=slugify(href.group(1).rstrip("/").rsplit("/", 1)[1])))
    return out

def fetch_p12(today):  # zatím nezařazeno mezi zdroje: robots.txt www.praha12.cz má "User-agent: * / Disallow: /"
    """MČ Praha 12 – otevřený XML feed akcí. Stahuje se jen tehdy, když to dovolí robots.txt."""
    import xml.etree.ElementTree as ET
    s = fetch_page("https://www.praha12.cz/rss2/?12")
    root = ET.fromstring(s)
    evs = root.findall(".//event")
    if not evs: raise RuntimeError("Praha 12: feed neobsahuje žádné akce")
    out = []
    for e in evs:
        name = clean(e.findtext("name"))
        types = clean(e.findtext("types/type"))
        for d in e.findall("dates/date"):
            sd, ed = d.findtext("start_date"), d.findtext("end_date")
            if not sd: continue
            df = date.fromisoformat(sd.strip()); dt = date.fromisoformat(ed.strip()) if ed and ed.strip() else df
            if not in_window(today, df, dt, PRAHA_DNY): continue
            tm = (d.findtext("start_time") or "").strip() or None
            if "Výukový program" in name: continue
            place = clean(e.findtext("places/place/other")).split("  ")[0][:80]
            url = clean(e.findtext("details/url")) or "https://www.praha12.cz/"
            if re.search(r"^výstava", name, re.I): cat = "Výstavy a galerie"
            elif re.search(r"^koncert|koncert", name, re.I): cat = "Koncerty"
            elif re.search(r"^promítání", name, re.I): cat = "Kino"
            elif re.search(r"^pohádka|divadl", name, re.I): cat = "Divadlo"
            else: cat = "Ostatní"
            cats = [cat, "Praha 12"] + [x.strip() for x in types.split(",")]
            if "Akce pro děti" in types or FAMILY_RE.search(name): cats.append("Pro rodiny")
            out.append(praha_event("p12", name, df, dt, tm, place, cat, cats, url, "Městská část Praha 12",
                                   "https://www.praha12.cz/", ident=e.findtext("id")))
    return out

PCT_FILM = re.compile(r"\bfilm|shorts|jeden svět|febiofest|dokument", re.I)
PCT_DIVADLO = re.compile(r"inventura|fringe|quadriennale|divadl|loutk", re.I)
PCT_HUDBA = re.compile(r"pražské jaro|dvořákova praha|united islands|respect|proms|hud|jazz|varhanní|zpěvaček|fest\b", re.I)

def pct_dates(text, end_attr):
    ds = re.findall(r"(\d+)\.\s*(\d+)\.\s*(\d{4})", text or "")
    end = None
    try: end = datetime.strptime(end_attr, "%d-%m-%Y").date()
    except Exception: pass
    if not ds:
        return (end, end) if end else (None, None)
    df = cz_date(*ds[0])
    dt = cz_date(*ds[1]) if len(ds) > 1 else df
    if end and end > dt: dt = end
    return df, dt

def fetch_pct(today):
    """Prague City Tourism – JEN jedna hlavní stránka výpisu, jednou za běh (robots: Crawl-delay 600).
    Detaily akcí se neprocházejí. Vybírají se festivaly (včetně filmových), trhy, tradice, sportovní akce a výstavy."""
    s = fetch_page("https://prague.eu/cs/akce-kategorie/akce/", browser=True)
    parts = re.split(r'<div class="tile-switching" ', s)[1:]
    if not parts: raise RuntimeError("prague.eu: nenalezeny žádné karty akcí (změněná struktura?)")
    cand = []
    for p in parts:
        end = re.search(r"data-limitedend='([^']*)'", p)
        cat = re.search(r'tile-switching__beforeHeading">([^<]*)<', p)
        a = re.search(r'<h2>\s*<a href="([^"]+)">(.*?)</a>', p, re.S)
        dtm = re.search(r"</h2>\s*<p>(.*?)</p>", p, re.S)
        pl = re.search(r'tile-switching__afterHeading">(.*?)</span>', p, re.S)
        if not (a and end): continue
        cat = clean(cat.group(1)) if cat else ""
        name = clean(a.group(2)); url = html.unescape(a.group(1))
        text = clean(dtm.group(1)) if dtm else ""
        place = clean(pl.group(1)) if pl else ""
        if text == "Trvalá expozice": continue
        df, dt = pct_dates(text, end.group(1))
        if not df or dt < today: continue
        tm = re.search(r"(\d{1,2}:\d{2})", text)
        time = tm.group(1) if tm and df == dt else None
        if time and len(time) == 4: time = "0" + time
        n = nodia(name)
        if cat in ("festivaly", "festivaly a oslavy"):
            if PCT_FILM.search(name): category = "Kino"
            elif PCT_DIVADLO.search(name): category = "Divadlo"
            elif PCT_HUDBA.search(name): category = "Koncerty"
            else: category = "Ostatní"
            horizon = PRAHA_FEST_DNY
        elif cat == "sport":
            if "zapasy" in n or "kluziste" in n: continue       # souhrny ligových zápasů a kluziště
            category, horizon = "Sport", PRAHA_FEST_DNY
        elif cat in ("trhy", "oslavy a tradice"):
            category, horizon = "Ostatní", PRAHA_DNY
        elif cat in ("muzejní výstavy", "tematické výstavy", "výstavy a expozice", "fotografie", "současné umění", "design"):
            if (dt - df).days > 200: continue
            category, horizon = "Výstavy a galerie", PRAHA_DNY
        else:
            continue
        if df > today + timedelta(days=horizon): continue
        family = category == "Ostatní" and cat in ("trhy", "oslavy a tradice")
        cats = [category, cat.capitalize(), "Festivaly" if "festival" in cat else "", "Pro rodiny" if family else ""]
        e = praha_event("pct", name, df, dt, time, place if place != name else "", category, cats, url,
                        "Prague City Tourism", "https://prague.eu/", ident=slugify(url.rstrip("/").rsplit("/", 1)[1]))
        cand.append(e)
    # kurátorovaný výběr: nejbližší akce, nejvýše 8 na kategorii, výstavy nejvýše 6
    cand.sort(key=lambda e: (max(e["date_from"], today.isoformat()), e["name"]))
    out, cnt, names = [], {}, set()
    for e in cand:
        k = e["category"]
        key = (nodia(e["name"]), e["date_from"])
        if key in names: continue
        if cnt.get(k, 0) >= (6 if k == "Výstavy a galerie" else 8): continue
        names.add(key); cnt[k] = cnt.get(k, 0) + 1
        out.append(e)
    return out

def dedup_events(events):
    """Sloučí duplicity podle normalizovaného názvu + data + města; přednost má odkaz pořadatele před agregátorem (prague.eu)."""
    def key(e):
        n = nodia(e["name"])
        n = re.sub(r"\(.*?\)", " ", n)
        n = re.sub(r"[^a-z0-9]+", " ", n).strip()
        return (n, e["date_from"], nodia(e.get("city", "")))
    prio = lambda e: 1 if e.get("source") == "pct" else 0
    best, order = {}, []
    for e in events:
        k = key(e)
        if k not in best:
            best[k] = e; order.append(k)
        elif prio(e) < prio(best[k]):
            best[k] = e
    out = [best[k] for k in order]
    # prague.eu vs. pořadatel: stejný začátek a jeden název je obsažen v druhém (např. "Comic-Con" vs "Comic-Con Prague 2027")
    drop = set()
    org = [e for e in out if e.get("source") != "pct" and e.get("region") == "praha"]
    for e in out:
        if e.get("source") != "pct": continue
        n = re.sub(r"[^a-z0-9]+", " ", nodia(e["name"])).strip()
        for o in org:
            m = re.sub(r"[^a-z0-9]+", " ", nodia(o["name"])).strip()
            if len(n) >= 5 and o["date_from"] == e["date_from"] and (n in m or (len(m) >= 5 and m in n)):
                drop.add(id(e)); break
    return [e for e in out if id(e) not in drop]

SOURCES = {
    "brno": {"short_name": "Statutární město Brno",
             "name": "Statutární město Brno – Akce / Events (data.brno.cz, GO TO BRNO)",
             "url": "https://data.brno.cz/datasets/e06ae10d2f8a49d5861852cf6a0f45e1",
             "license": "CC BY 4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/deed.cs",
             "fn": fetch_brno},
    "hokej": {"short_name": "hokej.cz", "name": "Rozpis zápasů – Tipsport extraliga a Maxa liga (hokej.cz, oficiální web soutěží)",
              "url": "https://www.hokej.cz/tipsport-extraliga/zapasy", "license": "veřejný rozpis, odkaz na zdroj",
              "license_url": "https://www.hokej.cz/", "fn": fetch_hokej},
    "fotbal": {"short_name": "chanceliga.cz", "name": "Rozpis zápasů – Chance Liga (chanceliga.cz, oficiální web soutěže)",
               "url": "https://www.chanceliga.cz/rozpis-zapasu", "license": "veřejný rozpis, odkaz na zdroj",
               "license_url": "https://www.chanceliga.cz/", "fn": fetch_fotbal},
    "nd": {"short_name": "Národní divadlo", "name": "Program – Národní divadlo (oficiální web)",
           "url": "https://www.narodni-divadlo.cz/cs/program", "license": "fakta o akci, odkaz na pořadatele",
           "license_url": "https://www.narodni-divadlo.cz/", "fn": fetch_nd},
    "cf": {"short_name": "Česká filharmonie", "name": "Program – Česká filharmonie (oficiální web)",
           "url": "https://www.ceskafilharmonie.cz/program/", "license": "fakta o akci, odkaz na pořadatele",
           "license_url": "https://www.ceskafilharmonie.cz/", "fn": fetch_cf},
    "o2": {"short_name": "O2 arena", "name": "Program – O2 arena a O2 universum (oficiální web)",
           "url": "https://www.o2arena.cz/events/", "license": "fakta o akci, odkaz na pořadatele",
           "license_url": "https://www.o2arena.cz/", "fn": fetch_o2},
    "fk": {"short_name": "Forum Karlín", "name": "Program – Forum Karlín (oficiální web)",
           "url": "https://www.forumkarlin.cz/program/", "license": "fakta o akci, odkaz na pořadatele",
           "license_url": "https://www.forumkarlin.cz/", "fn": fetch_fk},
    "ghmp": {"short_name": "GHMP", "name": "Výstavy – Galerie hlavního města Prahy (oficiální web)",
             "url": "https://www.ghmp.cz/vystavy/", "license": "fakta o akci, odkaz na pořadatele",
             "license_url": "https://www.ghmp.cz/", "fn": fetch_ghmp},
    "pct": {"short_name": "Prague City Tourism", "name": "Přehled akcí – Prague City Tourism (prague.eu)",
            "url": "https://prague.eu/cs/akce-kategorie/akce/", "license": "fakta o akci, odkaz na zdroj",
            "license_url": "https://prague.eu/", "fn": fetch_pct},
    "poradatele": {"short_name": "web pořadatele", "name": "Oficiální weby a tiskové zprávy pořadatelů (ručně ověřeno)",
                   "url": "https://github.com/r98771-hue/uzij-si/tree/main/scripts/curated", "license": "fakta o akci, odkaz na pořadatele",
                   "license_url": "https://github.com/r98771-hue/uzij-si/tree/main/scripts/curated", "fn": fetch_poradatele},
}

def main():
    today = datetime.now(TZ).date()
    old = {}
    if OUT.exists():
        try: old = json.loads(OUT.read_text("utf-8"))
        except Exception: old = {}
    old_src = old.get("sources", {})
    events, sources, ok_any = [], {}, False
    for key, s in SOURCES.items():
        meta = {k: v for k, v in s.items() if k != "fn"}
        try:
            ev = s["fn"](today)
            meta.update(status="ok", fetched_at=datetime.now(TZ).isoformat(timespec="seconds"), count=len(ev))
            ok_any = True
        except Exception as e:
            print(f"[{key}] CHYBA: {e}", file=sys.stderr)
            prev = old_src.get(key, {})
            ev = [x for x in old.get("events", []) if x.get("source") == key and x.get("date_to", "") >= today.isoformat()]
            meta.update(status="stale", fetched_at=prev.get("fetched_at"), error=str(e)[:200], count=len(ev))
        events += ev
        sources[key] = meta
        print(f"[{key}] {meta['status']}: {len(ev)} akcí")
    before = len(events)
    events = dedup_events(events)
    if before != len(events): print(f"[dedup] sloučeno {before - len(events)} duplicit")
    events.sort(key=lambda x: (x["date_from"], x["name"]))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"generated_at": datetime.now(TZ).isoformat(timespec="seconds"),
                               "sources": sources, "events": events}, ensure_ascii=False, indent=1), "utf-8")
    return 0

if __name__ == "__main__":
    sys.exit(main())
