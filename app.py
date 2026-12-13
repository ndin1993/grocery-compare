from typing import List
from urllib.parse import quote

from curl_cffi import requests as cffi_requests
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from config import DEFAULT_MIN_RATING, LAT, LON, PLATFORM_FEES
from matcher import filter_and_rank_options

app = FastAPI(title="Kondapur Grocery Price Comparator")


class GroceryQuery(BaseModel):
    items: List[str]
    min_rating: float = DEFAULT_MIN_RATING


def fetch_zepto_items(query: str) -> List[dict]:
    return []


def fetch_blinkit_items(query: str) -> List[dict]:
    return []


def fetch_jiomart_items(query: str) -> List[dict]:
    return []


def _extract_bb_record(prod: dict) -> dict | None:
    brand_obj = prod.get("brand")
    brand = (
        brand_obj.get("name")
        if isinstance(brand_obj, dict)
        else (str(brand_obj) if brand_obj else "Unknown")
    )
    name = prod.get("desc") or prod.get("name") or ""
    pack_size = str(prod.get("w") or "")

    discount = (prod.get("pricing") or {}).get("discount") or {}
    prim_price = discount.get("prim_price") or {}
    sp_raw = prim_price.get("sp")
    mrp_raw = discount.get("mrp") or prim_price.get("rsp") or sp_raw

    try:
        price_val = float(str(sp_raw).replace("₹", "").replace(",", "").strip())
        mrp_val = float(str(mrp_raw).replace("₹", "").replace(",", "").strip())
    except (ValueError, TypeError):
        return None

    rating_raw = (prod.get("rating_info") or {}).get("avg_rating")
    try:
        rating_val = float(rating_raw) if rating_raw is not None else None
    except (ValueError, TypeError):
        rating_val = None

    avail = prod.get("availability") or {}
    in_stock = (avail.get("avail_status") == "001") and (price_val > 0)

    return {
        "brand": brand,
        "name": name,
        "pack_size": pack_size,
        "price": price_val,
        "mrp": mrp_val,
        "rating": rating_val,
        "in_stock": in_stock,
    }


def fetch_bigbasket_items(query: str) -> List[dict]:
    clean_slug = quote(query.strip().lower().replace(" ", "-"))
    url = f"https://www.bigbasket.com/listing-svc/v2/products?type=ps&slug={clean_slug}&page=1&bucket_id=53"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.bigbasket.com/",
    }
    try:
        resp = cffi_requests.get(url, headers=headers, impersonate="chrome124", timeout=8)
        if resp.status_code != 200:
            print(f"BB STATUS: {resp.status_code} | QUERY: {query}", flush=True)
            return []
        data = resp.json()
        tabs = data.get("tabs") or []
        if not tabs:
            print(f"BB STATUS: 200 | TABS: 0 | QUERY: {query}", flush=True)
            return []
        products = ((tabs[0].get("product_info") or {}).get("products")) or []
        print(f"BB STATUS: 200 | COUNT: {len(products)} | QUERY: {query}", flush=True)

        items = []
        for p in products:
            rec = _extract_bb_record(p)
            if rec:
                items.append(rec)
            for child in (p.get("children") or []):
                child_rec = _extract_bb_record(child)
                if child_rec:
                    items.append(child_rec)
        return items
    except Exception as exc:
        print(f"BB ERROR: {exc} | QUERY: {query}", flush=True)
        return []


def fetch_instamart_items(query: str) -> List[dict]:
    return []


def fetch_platform_items(platform: str, query: str) -> List[dict]:
    adapters = {
        "zepto": fetch_zepto_items,
        "blinkit": fetch_blinkit_items,
        "jiomart": fetch_jiomart_items,
        "bigbasket": fetch_bigbasket_items,
        "instamart": fetch_instamart_items,
    }
    fetcher = adapters.get(platform)
    if not fetcher:
        return []
    return fetcher(query)


def calculate_final_bill(platform: str, item_subtotal: float) -> dict:
    rules = PLATFORM_FEES[platform]
    if item_subtotal <= 0:
        handling = 0.0
    elif item_subtotal >= rules["min_order_for_handling"]:
        handling = rules["handling"]
    else:
        handling = 0.0

    delivery = 0.0 if item_subtotal >= rules["free_delivery_above"] else rules["delivery"]
    return {
        "items_subtotal": round(item_subtotal, 2),
        "handling_fee": handling,
        "delivery_fee": delivery,
        "final_payable": round(item_subtotal + handling + delivery, 2),
    }


@app.post("/compare")
def compare_groceries(payload: GroceryQuery):
    platforms = ["zepto", "bigbasket", "blinkit", "jiomart", "instamart"]
    results = {}

    for p in platforms:
        line_items = []
        subtotal = 0.0
        for raw_query in payload.items:
            raw_matches = fetch_platform_items(p, raw_query)
            ranked_brands = filter_and_rank_options(raw_matches, raw_query, payload.min_rating)
            cheapest = ranked_brands[0] if ranked_brands else None
            if cheapest:
                subtotal += cheapest["price"]
            line_items.append({
                "query": raw_query,
                "cheapest_selected": cheapest,
                "all_qualifying_brands": ranked_brands,
            })
        results[p] = {
            "items": line_items,
            "bill": calculate_final_bill(p, subtotal),
        }
    return {"location": f"{LAT},{LON}", "min_rating": payload.min_rating, "platforms": results}


@app.get("/", response_class=HTMLResponse)
def mobile_ui():
    return """
<!DOCTYPE html>
<html>
<head>
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Kondapur Basket Compare</title>
  <style>
    body { font-family: -apple-system, sans-serif; padding: 16px; max-width: 600px; margin: auto; }
    textarea, input, button { width: 100%; padding: 10px; margin: 8px 0; font-size: 16px; box-sizing: border-box; }
    button { background: #111; color: #fff; border: none; border-radius: 6px; font-weight: bold; }
    .card { border: 1px solid #ddd; border-radius: 8px; padding: 12px; margin-top: 12px; }
  </style>
</head>
<body>
  <h3>Basket Comparator (500084)</h3>
  <label>Min Rating (default 4.0):</label>
  <input id="rating" type="number" step="0.1" value="4.0" />
  <label>Grocery List (one per line):</label>
  <textarea id="list" rows="4">1kg sonamasuri rice
100 gms butter
100 gms cow ghee</textarea>
  <button id="cmpBtn" type="button" onclick="runCompare()">Compare Final Bills</button>
  <div id="out"></div>
  <script>
    async function runCompare() {
      const out = document.getElementById('out');
      const btn = document.getElementById('cmpBtn');
      out.innerHTML = '<p>Comparing prices...</p>';
      btn.disabled = true;
      try {
        const items = document.getElementById('list').value.split('\n').map(s => s.trim()).filter(Boolean);
        const min_rating = parseFloat(document.getElementById('rating').value) || 4.0;
        const res = await fetch('/compare', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({items, min_rating})
        });
        if (!res.ok) {
          const txt = await res.text();
          out.innerHTML = `<p>Server error ${res.status}: ${txt}</p>`;
          return;
        }
        const data = await res.json();
        let html = '';
        for (const [plat, info] of Object.entries(data.platforms)) {
          html += `<div class="card"><b>${plat.toUpperCase()}</b> — Final Bill: <b>₹${info.bill.final_payable}</b>
            <br><small>Items: ₹${info.bill.items_subtotal} | Handling: ₹${info.bill.handling_fee} | Delivery: ₹${info.bill.delivery_fee}</small><ul>`;
          for (const row of info.items) {
            const brands = row.all_qualifying_brands.map(b => `${b.brand} (${b.pack_size}) ₹${b.price} [${b.rating}★]`).join(', ') || 'No match >= rating';
            html += `<li><b>${row.query}:</b> ${brands}</li>`;
          }
          html += `</ul></div>`;
        }
        out.innerHTML = html;
      } catch (err) {
        out.innerHTML = `<p>Request failed: ${err.message}</p>`;
      } finally {
        btn.disabled = false;
      }
    }
  </script>
</body>
</html>
"""
