#!/usr/bin/env python3
"""Offline check of the New Directions scraper against saved page snippets.

    python3 tests/test_newdirections.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_catalog  # noqa: E402
import newdirections as nd  # noqa: E402

FIX = Path(__file__).resolve().parent / "newdirections"

PAGES = {
    nd.category_url("12/Essential_Oils"): "essential_oils.html",
    nd.category_url("12/Essential_Oils/Amyris_Wood"): "amyris_wood.html",
    nd.category_url("12/122"): "precious_dilutions.html",
    nd.BASE + "?ObjectPath=/Shops/newdirections/Products/OE6AMYRISWOOD": "product_amyris.html",
    nd.BASE + "?ObjectID=43422": "product_jasmine.html",
    nd.BASE + "?ObjectID=43406": "product_jasmine.html",
}


class FakeFetcher:
    count = 0

    def get(self, url):
        self.count += 1
        if url not in PAGES:
            raise RuntimeError(f"unexpected URL {url}")
        return (FIX / PAGES[url]).read_text(encoding="utf-8")


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


def main():
    groups = nd.crawl(FakeFetcher(), categories=[("12/Essential_Oils", "natural"), ("12/122", "natural")])
    check(len(groups) == 3, f"expected 3 oils, got {len(groups)}")
    data = build_catalog.build_supplier("newdirections", groups, "AUD")
    by_name = {p["name"]: p for p in data["products"]}

    a = by_name["Amyris Wood Essential Oil"]
    check([v["size"] for v in a["variants"]] == ["6 mL", "17 mL", "500 g", "5 kg"], a["variants"])
    check(a["variants"][0]["grams"] is None, "mL sizes have no grams")
    check(a["variants"][2]["grams"] == 500 and a["variants"][3]["grams"] == 5000, "g/kg sizes")
    check(a["variants"][3]["price"] == 2717.0 and not a["variants"][3]["available"], "5 kg out of stock")
    check(a["available"], "other sizes in stock")
    check(a["noteType"] == "base" and "noteType" not in a["estimated"], "note from 'Note for Blends'")
    check(a["strength"] == "Medium" and "strength" not in a["estimated"], "strength from page")
    check("Woody" in a["profiles"], a["profiles"])
    check(a["image"].startswith("https://www.newdirections.com.au/") and a["image"].endswith("-L-20150702.jpg"), a["image"])
    check(a["form"] == "Essential oil", a["form"])
    check("Amyris balsamifera" in a["tags"], a["tags"])
    check("Safety Data Sheet: https://docs." in a["description"], "SDS link")
    check("Customers who bought" not in a["description"], "description cut before related products")
    check(a["id"] == "newdirections:essential-oils-amyris-wood", a["id"])
    check(a["currency"] == "AUD", a["currency"])

    j = by_name["Jasmine Grandiflorum Absolute 3% in Jojoba Oil"]
    check(j["dilution"] == {"percent": 3.0, "solvent": "Jojoba"}, j["dilution"])
    check(j["form"] == "Dilution", j["form"])
    check([v["size"] for v in j["variants"]] == ["6 mL", "17 mL", "1 L"], j["variants"])
    check(j["variants"][2]["price"] == 605.0, j["variants"])
    check("noteType" in j["estimated"], "no page note → estimated")
    check("Floral" in j["profiles"], j["profiles"])

    print(f"ok — {len(data['products'])} products parsed")


if __name__ == "__main__":
    main()
