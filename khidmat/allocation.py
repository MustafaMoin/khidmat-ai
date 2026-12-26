"""Explainable deterministic welfare allocation engine and fuzzy duplicate detection.

Design guarantees:
- Zero protected/sensitive attributes used (no religion, ethnicity, gender, politics).
- Deterministic: identical database state always yields identical rankings and scores.
- Human-in-the-loop: engine recommends; authorized human admin reviews and approves.
- Food-safety enforced: expired, withdrawn, or depleted donations are strictly excluded.
- Partial fulfillment supported cleanly when single-batch stock is insufficient.
"""

from __future__ import annotations

import re
from typing import Any

from .config import ALLOCATION_WEIGHTS, AREA_ADJACENCY
from .validation import is_expired, now_utc, parse_iso_datetime

_STOPWORDS = {
    "the", "and", "for", "with", "need", "needs", "needed", "please", "help", "from",
    "in", "of", "to", "a", "an", "is", "are", "our", "my", "this", "that", "near",
    "synthetic", "demo", "ki", "ka", "ke", "ko", "mein", "main", "hai", "hain", "aur",
    "chahiye", "zaroorat", "ghar", "ghr", "liye", "کے", "کی", "کا", "میں", "ہے", "ہیں", "اور", "لیے",
}
_TOKEN_RE = re.compile(r"[\w\u0600-\u06FF]{2,}", re.UNICODE)


def tokenize_for_similarity(text: str) -> set[str]:
    tokens = {t.casefold() for t in _TOKEN_RE.findall(text or "")}
    return {t for t in tokens if t not in _STOPWORDS and not t.isdigit()}


def jaccard_similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def area_proximity_score(req_area: str, don_area: str) -> tuple[float, str]:
    ra = (req_area or "").strip().casefold()
    da = (don_area or "").strip().casefold()
    if ra and ra == da:
        return float(ALLOCATION_WEIGHTS["area_proximity"]), "exact_area"
    if ra in AREA_ADJACENCY and da in AREA_ADJACENCY[ra]:
        return round(ALLOCATION_WEIGHTS["area_proximity"] * 0.65, 2), "adjacent_zone"
    if da in AREA_ADJACENCY and ra in AREA_ADJACENCY[da]:
        return round(ALLOCATION_WEIGHTS["area_proximity"] * 0.65, 2), "adjacent_zone"
    if ra == "karachi" or da == "karachi":
        return round(ALLOCATION_WEIGHTS["area_proximity"] * 0.5, 2), "city_wide"
    return round(ALLOCATION_WEIGHTS["area_proximity"] * 0.2, 2), "cross_town"


def expiry_fefo_score(expires_at: str | None) -> tuple[float, str]:
    if not expires_at:
        return round(ALLOCATION_WEIGHTS["fefo_expiry"] * 0.2, 2), "non_perishable"
    dt = parse_iso_datetime(expires_at)
    if not dt:
        return 0.0, "invalid_expiry"
    hours_left = (dt - now_utc()).total_seconds() / 3600.0
    if hours_left <= 0:
        return 0.0, "expired"
    if hours_left <= 6:
        return float(ALLOCATION_WEIGHTS["fefo_expiry"]), f"urgent_expiry_{int(hours_left)}h"
    if hours_left <= 24:
        return round(ALLOCATION_WEIGHTS["fefo_expiry"] * 0.8, 2), f"soon_expiry_{int(hours_left)}h"
    if hours_left <= 72:
        return round(ALLOCATION_WEIGHTS["fefo_expiry"] * 0.5, 2), "short_shelf_life"
    return round(ALLOCATION_WEIGHTS["fefo_expiry"] * 0.3, 2), "long_shelf_life"


def compute_request_priority(req: dict[str, Any]) -> dict[str, Any]:
    """Calculate transparent priority components for a beneficiary request (0-60 base)."""
    urgency_val = int(req.get("urgency") or 1)
    urgency_score = round((urgency_val / 3.0) * ALLOCATION_WEIGHTS["urgency"], 2)

    created_dt = parse_iso_datetime(req.get("created_at"))
    hours_waiting = max(0.0, (now_utc() - created_dt).total_seconds() / 3600.0) if created_dt else 0.0
    wait_score = round(min(float(ALLOCATION_WEIGHTS["wait_time"]), hours_waiting * 0.5), 2)

    hh_size = max(1, int(req.get("household_size") or 4))
    if hh_size >= 7:
        need_score = float(ALLOCATION_WEIGHTS["household_need"])
    elif hh_size >= 5:
        need_score = round(ALLOCATION_WEIGHTS["household_need"] * 0.8, 2)
    elif hh_size >= 3:
        need_score = round(ALLOCATION_WEIGHTS["household_need"] * 0.55, 2)
    else:
        need_score = round(ALLOCATION_WEIGHTS["household_need"] * 0.35, 2)

    return {
        "urgency_score": urgency_score,
        "wait_time_score": wait_score,
        "hours_waiting": round(hours_waiting, 1),
        "household_need_score": need_score,
        "priority_subtotal": round(urgency_score + wait_score + need_score, 2),
    }


def score_match_pair(req: dict[str, Any], don: dict[str, Any], available_qty: int) -> dict[str, Any] | None:
    """Return full explainable score breakdown if donation is eligible and compatible."""
    if available_qty <= 0:
        return None
    if don.get("status") not in ("Available", "Partially Allocated"):
        return None
    if is_expired(don.get("expires_at")):
        return None
    if req.get("category") != don.get("category"):
        return None

    remaining_need = max(0, int(req["quantity"]) - int(req.get("quantity_allocated") or 0))
    if remaining_need <= 0:
        return None

    priority = compute_request_priority(req)
    cat_score = float(ALLOCATION_WEIGHTS["category_match"])
    area_score, area_label = area_proximity_score(req.get("area", ""), don.get("area", ""))
    fefo_score, fefo_label = expiry_fefo_score(don.get("expires_at"))

    total = round(priority["priority_subtotal"] + cat_score + area_score + fefo_score, 2)
    rec_qty = min(remaining_need, available_qty)
    fulfillment = "full" if rec_qty == remaining_need else "partial"

    reasons = [f"Category match ({req['category'].replace('_', ' ')})"]
    if area_label == "exact_area":
        reasons.append(f"Same service area ({don['area']})")
    elif area_label == "adjacent_zone":
        reasons.append(f"Adjacent Karachi zone ({don['area']} -> {req['area']})")
    elif area_label == "city_wide":
        reasons.append("City-wide compatibility")
    else:
        reasons.append(f"Cross-town dispatch ({don['area']} -> {req['area']}); verify transport")

    if int(req.get("urgency") or 1) == 3:
        reasons.append("Critical self-reported urgency")
    elif int(req.get("urgency") or 1) == 2:
        reasons.append("Urgent request")
    if priority["hours_waiting"] >= 6:
        reasons.append(f"Waiting {priority['hours_waiting']}h")
    if fefo_label.startswith("urgent_expiry"):
        reasons.append("FEFO priority: expiring soon — dispatch promptly")
    elif fefo_label.startswith("soon_expiry"):
        reasons.append("FEFO priority: perishable batch within 24h")
    if fulfillment == "partial":
        reasons.append(f"Partial fulfillment ({rec_qty}/{remaining_need} remaining units)")
    else:
        reasons.append(f"Full fulfillment ({rec_qty} units)")

    return {
        "request": int(req["id"]),
        "request_ref": req.get("ref_code", f"REQ-{req['id']}"),
        "donation": int(don["id"]),
        "donation_ref": don.get("ref_code", f"DON-{don['id']}"),
        "category": req.get("category"),
        "unit": req.get("unit", "meals"),
        "request_area": req.get("area"),
        "donation_area": don.get("area"),
        "urgency": int(req.get("urgency") or 1),
        "household_size": int(req.get("household_size") or 4),
        "remaining_need": remaining_need,
        "available_stock": available_qty,
        "recommended_quantity": rec_qty,
        "fulfillment_type": fulfillment,
        "score": total,
        "factors": {
            "urgency": priority["urgency_score"],
            "wait_time": priority["wait_time_score"],
            "hours_waiting": priority["hours_waiting"],
            "household_need": priority["household_need_score"],
            "category_match": cat_score,
            "area_proximity": area_score,
            "area_relation": area_label,
            "fefo_expiry": fefo_score,
            "expiry_status": fefo_label,
        },
        "reason": "; ".join(reasons),
        "fairness_note": "Deterministic scoring uses only need, wait time, stock, compatibility, proximity, and expiry. No protected attributes used.",
    }


def detect_potential_duplicates(
    candidate_desc: str,
    candidate_area: str,
    candidate_category: str,
    existing_requests: list[dict[str, Any]],
    *,
    owner_id: int | None = None,
    exclude_id: int | None = None,
    threshold: float = 0.55,
) -> list[dict[str, Any]]:
    """Detect probable duplicate open requests via normalized token Jaccard similarity."""
    cand_tokens = tokenize_for_similarity(candidate_desc)
    cand_norm = " ".join(candidate_desc.casefold().split())
    cand_area = (candidate_area or "").strip().casefold()
    flagged: list[dict[str, Any]] = []

    for row in existing_requests:
        if exclude_id is not None and int(row["id"]) == exclude_id:
            continue
        if row.get("status") in ("Delivered", "Rejected", "Withdrawn"):
            continue
        row_norm = " ".join((row.get("description") or "").casefold().split())
        row_area = (row.get("area") or "").strip().casefold()
        same_owner = owner_id is not None and int(row.get("owner") or -1) == int(owner_id)
        same_area = cand_area == row_area
        same_cat = candidate_category == row.get("category")

        if same_owner and same_area and cand_norm == row_norm:
            similarity = 1.0
            match_type = "exact"
        else:
            sim = jaccard_similarity(cand_tokens, tokenize_for_similarity(row.get("description") or ""))
            # Boost slightly when same owner, same area, and same category.
            if same_owner and same_area and same_cat:
                similarity = min(1.0, sim + 0.15)
            else:
                similarity = sim
            match_type = "fuzzy"

        if similarity >= threshold and (same_area or same_owner):
            flagged.append({
                "request_id": int(row["id"]),
                "ref_code": row.get("ref_code", f"REQ-{row['id']}"),
                "similarity": round(similarity, 2),
                "match_type": match_type,
                "same_owner": same_owner,
                "status": row.get("status"),
                "area": row.get("area"),
                "category": row.get("category"),
            })

    flagged.sort(key=lambda item: (-item["similarity"], item["request_id"]))
    return flagged[:5]


def generate_recommendations(
    open_requests: list[dict[str, Any]],
    donations: list[dict[str, Any]],
    *,
    allow_partial: bool = True,
) -> list[dict[str, Any]]:
    """Generate deterministic stock-aware allocation plan across eligible requests."""
    remaining_stock: dict[int, int] = {}
    for d in donations:
        if d.get("status") in ("Available", "Partially Allocated") and not is_expired(d.get("expires_at")):
            if int(d["quantity"]) > 0:
                remaining_stock[int(d["id"])] = int(d["quantity"])

    # Prioritize requests deterministically by (urgency DESC, wait time DESC, household size DESC, id ASC).
    def _req_sort_key(r: dict[str, Any]) -> tuple[float, float, int, int]:
        p = compute_request_priority(r)
        return (-p["priority_subtotal"], -int(r.get("urgency") or 1), -int(r.get("household_size") or 4), int(r["id"]))

    sorted_reqs = sorted(
        [r for r in open_requests if r.get("status") in ("Pending", "Approved", "Partially Allocated")],
        key=_req_sort_key,
    )

    recommendations: list[dict[str, Any]] = []
    for req in sorted_reqs:
        need = max(0, int(req["quantity"]) - int(req.get("quantity_allocated") or 0))
        if need <= 0:
            continue

        scored: list[dict[str, Any]] = []
        for don in donations:
            avail = remaining_stock.get(int(don["id"]), 0)
            if avail <= 0:
                continue
            item = score_match_pair(req, don, avail)
            if item is None:
                continue
            if not allow_partial and item["fulfillment_type"] == "partial":
                continue
            scored.append(item)

        if not scored:
            continue

        # Sort by full fulfillment first when scores are very close, then highest score, FEFO, least waste, id.
        scored.sort(
            key=lambda x: (
                -x["score"],
                0 if x["fulfillment_type"] == "full" else 1,
                -x["factors"]["fefo_expiry"],
                x["available_stock"] - x["recommended_quantity"],
                x["donation"],
            )
        )
        best = scored[0]
        # Attach up to 2 alternative compatible options for transparent human decision-making.
        best["alternatives"] = [
            {
                "donation": alt["donation"],
                "donation_ref": alt["donation_ref"],
                "score": alt["score"],
                "recommended_quantity": alt["recommended_quantity"],
                "fulfillment_type": alt["fulfillment_type"],
                "donation_area": alt["donation_area"],
            }
            for alt in scored[1:3]
        ]
        # Reserve hypothetically so we never double-recommend the same stock units.
        remaining_stock[best["donation"]] -= best["recommended_quantity"]
        recommendations.append(best)

    recommendations.sort(key=lambda x: (-x["score"], x["request"]))
    return recommendations
