import re
from typing import List, Dict, Optional

def parse_weight_grams(text: str) -> Optional[float]:
    text = text.lower().replace("gms", "g").replace("gm", "g")
    match = re.search(r"(\d+(?:\.\d+)?)\s*(kg|g|l|ml)\b", text)
    if not match:
        return None
    val = float(match.group(1))
    unit = match.group(2)
    if unit in ("kg", "l"):
        return val * 1000.0
    return val

def filter_and_rank_options(
    raw_items: List[Dict],
    target_qty_str: str,
    min_rating: float = 4.0,
    tolerance_pct: float = 0.05
) -> List[Dict]:
    target_grams = parse_weight_grams(target_qty_str)
    valid_options = []

    for item in raw_items:
        if not item.get("in_stock", True):
            continue

        rating = item.get("rating")
        if rating is not None and rating < min_rating:
            continue

        item_grams = parse_weight_grams(item.get("pack_size", "") or item.get("name", ""))
        if target_grams and item_grams:
            diff = abs(item_grams - target_grams) / target_grams
            if diff > tolerance_pct:
                continue

        valid_options.append({
            "brand": item.get("brand", "Unknown"),
            "name": item["name"],
            "pack_size": item.get("pack_size", ""),
            "price": float(item["price"]),
            "mrp": float(item.get("mrp", item["price"])),
            "rating": rating if rating is not None else "N/A",
        })

    return sorted(valid_options, key=lambda x: x["price"])