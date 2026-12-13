from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from typing import List
from config import LAT, LON, DEFAULT_MIN_RATING, PLATFORM_FEES
from matcher import filter_and_rank_options

app = FastAPI(title="Kondapur Grocery Price Comparator")

class GroceryQuery(BaseModel):
    items: List[str]
    min_rating: float = DEFAULT_MIN_RATING

def fetch_platform_mock_or_live(platform: str, query: str) -> List[dict]:
    sample_catalog = {
        "zepto": [
            {"brand": "Daawat", "name": "Daawat Sona Masoori Rice", "pack_size": "1 kg", "price": 78, "mrp": 95, "rating": 4.4, "in_stock": True},
            {"brand": "India Gate", "name": "India Gate Sona Masoori Rice", "pack_size": "1 kg", "price": 84, "mrp": 105, "rating": 4.5, "in_stock": True},
            {"brand": "Amul", "name": "Amul Pasteurised Butter", "pack_size": "100 g", "price": 60, "mrp": 62, "rating": 4.7, "in_stock": True},
            {"brand": "Heritage", "name": "Heritage Cooking Butter", "pack_size": "100 g", "price": 56, "mrp": 60, "rating": 4.2, "in_stock": True},
            {"brand": "Amul", "name": "Amul Pure Cow Ghee", "pack_size": "100 ml", "price": 75, "mrp": 80, "rating": 4.6, "in_stock": True},
            {"brand": "GRB", "name": "GRB Pure Cow Ghee", "pack_size": "100 ml", "price": 79, "mrp": 85, "rating": 4.5, "in_stock": True},
        ],
        "bigbasket": [
            {"brand": "bb Royal", "name": "bb Royal Sona Masoori Raw Rice", "pack_size": "1 kg", "price": 69, "mrp": 89, "rating": 4.1, "in_stock": True},
            {"brand": "24 Mantra", "name": "24 Mantra Organic Sona Masoori Rice", "pack_size": "1 kg", "price": 98, "mrp": 115, "rating": 4.3, "in_stock": True},
            {"brand": "Amul", "name": "Amul Pasteurised Butter", "pack_size": "100 g", "price": 58, "mrp": 62, "rating": 4.6, "in_stock": True},
            {"brand": "Nandini", "name": "Nandini Pure Cow Ghee", "pack_size": "100 ml", "price": 70, "mrp": 75, "rating": 4.5, "in_stock": True},
            {"brand": "Amul", "name": "Amul Cow Ghee", "pack_size": "100 ml", "price": 74, "mrp": 80, "rating": 4.6, "in_stock": True},
        ]
    }
    keywords = [w for w in query.lower().split() if w not in ("1kg", "100", "gms", "g", "ml", "of")]
    items = sample_catalog.get(platform, [])
    return [i for i in items if any(k in i["name"].lower() for k in keywords)]

def calculate_final_bill(platform: str, item_subtotal: float) -> dict:
    rules = PLATFORM_FEES[platform]
    delivery = 0.0 if item_subtotal >= rules["free_delivery_above"] else rules["delivery"]
    handling = rules["handling"] if item_subtotal > 0 else 0.0
    return {
        "items_subtotal": round(item_subtotal, 2),
        "handling_fee": handling,
        "delivery_fee": delivery,
        "final_payable": round(item_subtotal + handling + delivery, 2)
    }

@app.post("/compare")
def compare_groceries(payload: GroceryQuery):
    platforms = ["zepto", "bigbasket", "blinkit", "jiomart", "instamart"]
    results = {}

    for p in platforms:
        line_items = []
        subtotal = 0.0
        for raw_query in payload.items:
            raw_matches = fetch_platform_mock_or_live(p, raw_query)
            ranked_brands = filter_and_rank_options(raw_matches, raw_query, payload.min_rating)
            cheapest = ranked_brands[0] if ranked_brands else None
            if cheapest:
                subtotal += cheapest["price"]
            line_items.append({
                "query": raw_query,
                "cheapest_selected": cheapest,
                "all_qualifying_brands": ranked_brands
            })
        results[p] = {
            "items": line_items,
            "bill": calculate_final_bill(p, subtotal)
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
      <button onclick="runCompare()">Compare Final Bills</button>
      <div id="out"></div>
      <script>
        async function runCompare() {
          const items = document.getElementById('list').value.split('\\n').map(s => s.trim()).filter(Boolean);
          const min_rating = parseFloat(document.getElementById('rating').value) || 4.0;
          const res = await fetch('/compare', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({items, min_rating})
          });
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
          document.getElementById('out').innerHTML = html;
        }
      </script>
    </body>
    </html>
    """