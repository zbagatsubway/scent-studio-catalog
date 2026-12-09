# Scent Studio supplier catalogue

Data feed for the Supplier Catalogue window in Scent Studio. Data only, no app source.

A GitHub Action runs `scripts/build_catalog.py` every day. It reads the supplier's public product list, keeps the perfumery materials, guesses the note type, longevity, strength and scent profiles, applies `overrides/`, and commits any changes under `catalog/`:

| File | What it is |
|---|---|
| `catalog/manifest.json` | Checked by the app first: one entry per supplier with a `version`, plus the rates version |
| `catalog/fraterworks.json` | Products with sizes, prices, link, kind, form, CAS, dilution and the guesses |
| `catalog/rates.json` | Exchange rates from the supplier's currency (ECB via frankfurter.app) |

The app reads these from `https://raw.githubusercontent.com/zbagatsubway/scent-studio-catalog/main/catalog/`.

## Suppliers

| Supplier | Source | Refresh | Currency |
|---|---|---|---|
| Fraterworks | Shopify `products.json` | Daily (`update-catalog.yml`) | USD |
| New Directions | **Paused.** Their site blocks automated requests (HTTP 403). Waiting on their permission and a product/price file. `scripts/newdirections.py` is kept but not run. | Not scheduled | AUD, GST included |

New Directions notes:

- Crawled categories are listed in `CATEGORIES` at the top of `scripts/newdirections.py`: essential oils (including certified organic), absolutes, CO2 extracts, oleoresins and resins, precious oil dilutions, fragrant oils, essential oil blends, organic oil blends, and carrier/vegetable oils. Massage blends, Ayurvedic oils, microencapsulated oils and infused oils are left out.
- Each size is its own product on their site. The sizes are grouped into one catalogue product.
- Sizes sold in mL or L have no `grams`. The app asks how many grams the bottle holds when you add one.
- Note type and strength come from the product page ("Note for Blends", "Strength of Aroma") where it gives them. Only missing values are guessed and marked as estimated.
- `rates.json` stays on the Fraterworks run (base USD). That table converts AUD too.

Quick test on your Mac (about 20 oils, writes `catalog/newdirections-test.json` and leaves the manifest alone):

```sh
python3 scripts/build_catalog.py --supplier newdirections --limit 20
python3 tests/test_newdirections.py      # offline parser check
```

## Fixing a guess

Edit `overrides/fraterworks.json`. Keys are the product's URL handle (the part after `/products/`):

```json
{
  "helvetolide": { "noteType": "base", "strength": "Strong", "longevity": "Long", "profiles": ["Musky"] },
  "some-bottle":  { "exclude": true },
  "some-kit-item": { "include": true }
}
```

- `noteType` takes `top`, `middle` or `base`.
- Override fields: `noteType`, `longevity`, `strength`, `profiles`, `kind`, `form`, `cas`, `name`, `dilution`.
- Overridden fields stop being marked as estimated.
- The change appears after the next run. To run it straight away, use **Actions → Update supplier catalogue → Run workflow**.

## Run it on your Mac

```sh
cd ~/Documents/GitHub/scent-studio-catalog
python3 scripts/build_catalog.py                          # live
python3 scripts/build_catalog.py --from-file tests/sample_products.json --skip-rates   # offline test
```

## Safety rails

- Pages are fetched politely: one request every 2 seconds, once a day.
- If the product count drops by more than 20%, the run fails and the old file stays. Use `--force` if the drop is real.
- If the exchange-rate fetch fails, the previous `rates.json` is kept.
- Supplier descriptions are included by default. **Get the supplier's permission before this repo is public or the app ships.** Set `INCLUDE_DESCRIPTIONS=0` in the workflow to leave them out.

## Before the App Store release

Anything a supplier might want removed (their written descriptions, product photos, anything else copied from their site) is **not included in the App Store version** until that supplier (Fraterworks, New Directions) gives permission. Until then it is only in Liam's own personal build. Names, sizes, prices and links back to the supplier's page can stay in the public version.
