"""New Directions Australia (newdirections.com.au) catalogue source.

The site runs on ePages, not Shopify, so there is no product feed. Instead
this walks the shop's category pages:

  * Category pages link to sub-categories ("CategoryViewSection" blocks or
    "ListItemCategory" tiles); these are followed.
  * An oil is either a "SubCategoryViewSection" block with a drop-down of its
    sizes ("6mL Boronia Absolute = AU$36.30"), or a page of its own where each
    size is listed as a separate product with its price and stock.
  * One product page per oil (the smallest size) gives the details: odour,
    "Note for Blends", "Strength of Aroma", botanical name, description, photo.

Sizes are grouped into one catalogue product with variants, the same shape
build_catalog.py writes for Fraterworks. Sizes sold by volume (mL / L) get no
grams: the app asks the user for the weight when they add one.

Standard library only.
"""

from __future__ import annotations

import html
import re
import sys
import time
import urllib.error
import urllib.request

SHOP = "https://www.newdirections.com.au"
BASE = SHOP + "/epages/newdirections.sf/en_AU/"
CATEGORY_PREFIX = "/Shops/newdirections/Categories/"

# Category paths under Categories/ that are crawled, with the catalogue kind
# their products get. Sub-categories inherit their parent's entry.
CATEGORIES = [
    ("12/Essential_Oils",                    "natural"),
    ("12/Certified_Organic_Essential_Oils",  "natural"),
    ("12/115",                               "natural"),    # Absolutes
    ("12/211",                               "natural"),    # CO2 extracted oils
    ("12/165",                               "natural"),    # Oleoresins & resins
    ("12/122",                               "natural"),    # Precious oil dilutions (3% in jojoba)
    ("12/Fragrant_Oil",                      "compound"),   # Fragrant oils (all sub-ranges)
    ("12/118",                               "compound"),   # Essential oil blends
    ("12/Certified_Organic_Oil_Blends",      "compound"),
    ("12/Vegetable_Carrier_Emollient",       "other"),      # Carriers / vegetable oils
]

PAGE_DELAY_SECONDS = 1.5
MAX_DEPTH = 4
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
              "(KHTML, like Gecko) Version/17.0 Safari/605.1.15 ScentStudioCatalog/1.0")

SIZE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(ml|lt|ltr|litres?|liters?|l|g|kgs?)\b", re.I)
UNITS = {"ml": "ml", "lt": "l", "ltr": "l", "litre": "l", "litres": "l", "liter": "l", "liters": "l",
         "l": "l", "g": "g", "kg": "kg", "kgs": "kg"}
PRICE_RE = re.compile(r"AU\$\s*([\d,]+(?:\.\d{1,2})?)")
OUT_OF_STOCK_RE = re.compile(r"out of stock", re.I)


# ── Fetching ───────────────────────────────────────────────────────────────

class Fetcher:
    """Polite GET with retries; counts requests for the log."""

    def __init__(self, delay: float = PAGE_DELAY_SECONDS):
        self.delay = delay
        self.count = 0
        self._last = 0.0

    def get(self, url: str, retries: int = 3) -> str:
        last_err = None
        for attempt in range(retries):
            wait = self.delay - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            try:
                req = urllib.request.Request(url, headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml",
                    "Accept-Language": "en-AU,en;q=0.9",
                })
                with urllib.request.urlopen(req, timeout=40) as resp:
                    self.count += 1
                    return resp.read().decode("utf-8", errors="replace")
            except (urllib.error.URLError, TimeoutError) as e:
                last_err = e
                time.sleep(4 * (attempt + 1))
        raise RuntimeError(f"failed to fetch {url}: {last_err}")


def abs_url(href: str) -> str:
    href = html.unescape(href.strip())
    if href.startswith("http"):
        return href.replace("http://", "https://", 1)
    if href.startswith("/"):
        return SHOP + href
    return BASE + href      # "?ObjectPath=…" / "?ObjectID=…"


def category_url(path: str) -> str:
    return f"{BASE}?ObjectPath={CATEGORY_PREFIX}{path}"


def path_of(href: str) -> str | None:
    """Category path after Categories/ from a link, or None if not a category."""
    m = re.search(r"ObjectPath=" + re.escape(CATEGORY_PREFIX) + r"([^&\"'#]+)", html.unescape(href))
    return m.group(1).strip("/") if m else None


# ── Text helpers ───────────────────────────────────────────────────────────

def text_of(fragment: str) -> str:
    t = re.sub(r"<!--.*?-->", "", fragment, flags=re.S)
    t = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", "\n", t, flags=re.I)
    t = re.sub(r"<li[^>]*>", "• ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t).replace("\r", "\n").replace("\xa0", " ")
    t = re.sub(r"[ \t\f\v]+", " ", t)
    t = re.sub(r" *\n *", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def one_line(fragment: str) -> str:
    return re.sub(r"\s+", " ", text_of(fragment)).strip()


def parse_price(text: str) -> float | None:
    m = PRICE_RE.search(text)
    return round(float(m.group(1).replace(",", "")), 2) if m else None


def parse_size(label: str):
    """("17 mL", None) / ("500 g", 500.0) / ("1 kg", 1000.0) from "17mL Amyris…"."""
    m = SIZE_RE.match(label)
    if not m:
        return "", None
    value, unit = float(m.group(1)), UNITS[m.group(2).lower()]
    pretty = {"ml": "mL", "l": "L", "g": "g", "kg": "kg"}[unit]
    size = f"{value:g} {pretty}"
    if unit == "g":
        return size, value
    if unit == "kg":
        return size, value * 1000
    return size, None       # volume: the app asks for the weight


def strip_size(label: str) -> str:
    return SIZE_RE.sub("", label, count=1).strip()


def blocks(page: str, cls: str) -> list[str]:
    """Each `<div class="cls">…` up to the next one (good enough for these pages)."""
    marker = f'<div class="{cls}">'
    parts = page.split(marker)
    return parts[1:]


def h1_of(page: str) -> str:
    m = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    return one_line(m.group(1)) if m else ""


# ── Category page parsing ──────────────────────────────────────────────────

def parse_category_page(page: str):
    """Returns (child category paths, groups, sizes listed on this page).

    groups: oils shown with a size drop-down on this page.
    sizes:  individual size products, when this page *is* one oil.
    """
    children: list[str] = []
    groups: list[dict] = []
    sizes: list[dict] = []

    # Sub-category tiles ("View Sizes" / "View All").
    for cls in ("ListItemCategory", "CategoryViewSection"):
        for b in blocks(page, cls):
            m = re.search(r"<h[23][^>]*>\s*<a href=\"([^\"]+)\"", b)
            p = path_of(m.group(1)) if m else None
            if p and p not in children:
                children.append(p)

    for b in blocks(page, "SubCategoryViewSection"):
        b = b.split('<div class="SubCategoryViewSection">')[0]
        img = re.search(r"<img[^>]+src=\"([^\"]+)\"", b)
        image = abs_url(img.group(1)) if img else ""
        select = re.search(r"<select[^>]*>(.*?)</select>", b, re.S)
        if select:
            title = re.search(r"<h2>\s*<a href=\"([^\"]+)\"[^>]*>(.*?)</a>", b, re.S)
            if not title:
                continue
            variants = []
            for oid, label in re.findall(r"<option value=\"(\d+)\"[^>]*>(.*?)</option>", select.group(1), re.S):
                label = one_line(label)
                price = parse_price(label)
                if price is None:
                    continue
                size, grams = parse_size(label)
                variants.append({"id": int(oid), "size": size, "grams": grams, "price": price,
                                 "available": True, "detail": f"{BASE}?ObjectID={oid}"})
            if variants:
                groups.append({"name": one_line(title.group(2)), "path": path_of(title.group(1)) or "",
                               "image": image, "variants": variants, "stockKnown": False})
            continue
        # One size of the oil this page is about.
        link = re.search(r"<a href=\"([^\"]*Products/[^\"]+)\"[^>]*>\s*<h2>(.*?)</h2>", b, re.S)
        if not link:
            continue
        label = one_line(link.group(2))
        price_div = re.search(r"IndividualProductPrice\">(.*?)</div>", b, re.S)
        price = parse_price(text_of(price_div.group(1)) if price_div else b)
        if price is None:
            continue
        oid = re.search(r"name=\"ChangeObjectID\" value=\"(\d+)\"", b)
        size, grams = parse_size(label)
        sizes.append({"id": int(oid.group(1)) if oid else None, "size": size, "grams": grams, "price": price,
                      "available": not OUT_OF_STOCK_RE.search(text_of(b)),
                      "detail": abs_url(link.group(1)), "label": label, "image": image})
    return children, groups, sizes


# ── Product page parsing ───────────────────────────────────────────────────

FIELD_RE = re.compile(r"<strong>\s*([^<]{2,60}?)\s*:?\s*</strong>\s*:?\s*(.*?)(?=<strong>|</p>|</div>|<p>|<ul>|$)",
                      re.S | re.I)


def parse_product_page(page: str) -> dict:
    """Label → value fields, the readable description, photo and SDS link."""
    start = page.find('<div class="IndividualProductDescription">')
    end = page.find("Customers who bought", start if start >= 0 else 0)
    block = page[start:end if end > 0 else len(page)] if start >= 0 else ""
    block = re.sub(r"<!--.*?-->", "", block, flags=re.S)

    fields: dict[str, str] = {}
    for label, value in FIELD_RE.findall(block):
        key = one_line(label).rstrip(":").strip().lower()
        val = one_line(value)
        if key and val and key not in fields:
            fields[key] = val

    desc_block = re.split(r"<div class=\"DescriptionTableRow\">\s*<!--\s*SDS", block)[0]
    desc_block = re.split(r"Documentation:", desc_block)[0]
    desc = text_of(desc_block)
    desc = re.sub(r"^Product Description\s*", "", desc).strip()
    desc = re.sub(r"\n{2,}", "\n", desc)

    og = re.search(r"<meta property=\"og:image\" content=\"([^\"]+)\"", page)
    sds = re.search(r"href=\"([^\"]+\.pdf)\"[^>]*class=\"safetydatasheet\"", page)
    code = re.search(r"Product number:\s*([A-Z0-9\-]+)", page)
    return {
        "fields": fields,
        "description": desc,
        "image": abs_url(og.group(1)) if og else "",
        "sds": sds.group(1) if sds else "",
        "code": code.group(1) if code else "",
        "outOfStock": bool(re.search(r"out of stock", text_of(page[:start]) if start > 0 else "", re.I)),
    }


# ── Crawl ──────────────────────────────────────────────────────────────────

def crawl(fetch: Fetcher, categories=CATEGORIES, with_details: bool = True, limit: int | None = None) -> list[dict]:
    """Walks the configured categories; returns grouped oils (raw)."""
    seen_paths: set[str] = set()
    seen_variant_ids: set[int] = set()
    groups: list[dict] = []

    def add_group(g: dict, kind: str, category: str):
        ids = {v["id"] for v in g["variants"] if v["id"] is not None}
        if ids and ids & seen_variant_ids:
            return          # same oil listed in two categories
        seen_variant_ids.update(ids)
        g["kind"] = kind
        g["category"] = category
        g["variants"].sort(key=lambda v: (v["grams"] is None and _volume(v["size"]) is None,
                                          v["grams"] or _volume(v["size"]) or 0, v["price"]))
        groups.append(g)

    def walk(path: str, kind: str, category: str, depth: int):
        if path in seen_paths or depth > MAX_DEPTH or (limit and len(groups) >= limit):
            return
        seen_paths.add(path)
        page = fetch.get(category_url(path))
        title = h1_of(page)
        print(f"  {'  ' * depth}{title or path}", file=sys.stderr)
        children, page_groups, sizes = parse_category_page(page)
        for g in page_groups:
            add_group(g, kind, category or title)
        if sizes:
            image = next((s["image"] for s in sizes if s.get("image")), "")
            add_group({"name": title or strip_size(sizes[0]["label"]), "path": path, "image": image,
                       "variants": [{k: s[k] for k in ("id", "size", "grams", "price", "available", "detail")}
                                    for s in sizes],
                       "stockKnown": True}, kind, category)
        for child in children:
            if limit and len(groups) >= limit:
                break
            walk(child, kind, category or title, depth + 1)

    for path, kind in categories:
        walk(path, kind, "", 0)

    if limit:
        groups = groups[:limit]
    if with_details:
        print(f"  fetching details for {len(groups)} oils…", file=sys.stderr)
        for i, g in enumerate(groups, 1):
            try:
                g["details"] = parse_product_page(fetch.get(g["variants"][0]["detail"]))
            except RuntimeError as e:
                print(f"  warning: no details for {g['name']}: {e}", file=sys.stderr)
                g["details"] = None
            if i % 50 == 0:
                print(f"    {i}/{len(groups)}", file=sys.stderr)
    return groups


def _volume(size: str) -> float | None:
    m = re.match(r"([\d.]+) (mL|L)$", size)
    if not m:
        return None
    return float(m.group(1)) * (1000 if m.group(2) == "L" else 1)
