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
        resp = cffi_requests.get(url, headers=headers, impersonate="chrome124", timeout=15)
        if resp.status_code != 200:
            print(f"BB STATUS: {resp.status_code} | QUERY: {query}")
            return []
        data = resp.json()
        tabs = data.get("tabs") or []
        if not tabs:
            print(f"BB STATUS: