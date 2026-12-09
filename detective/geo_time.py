"""Geospatial Proximity, Safe Handoff Routing & Temporal Plausibility Engine."""

import math
from datetime import datetime, timezone

CAMPUS_ZONES = [
    {
        "name": "Central Library",
        "short": "Central Library",
        "lat": 17.4452,
        "lng": 78.3489,
        "map_x": 460,
        "map_y": 210,
        "type": "academic",
        "safe_desk": "Library Ground Floor Helpdesk",
    },
    {
        "name": "NIAT Innovation Lab",
        "short": "NIAT Innovation Lab",
        "lat": 17.4467,
        "lng": 78.3508,
        "map_x": 720,
        "map_y": 140,
        "type": "academic",
        "safe_desk": "NIAT Lab Reception Desk",
    },
    {
        "name": "Main Auditorium",
        "short": "Main Auditorium",
        "lat": 17.4437,
        "lng": 78.3514,
        "map_x": 760,
        "map_y": 365,
        "type": "venue",
        "safe_desk": "Auditorium Lobby Security",
    },
    {
        "name": "Aurora Block B Canteen",
        "short": "Block B Canteen",
        "lat": 17.4445,
        "lng": 78.3472,
        "map_x": 230,
        "map_y": 270,
        "type": "social",
        "safe_desk": "Student Union Security Desk",
    },
    {
        "name": "Campus Gate A",
        "short": "Campus Gate A",
        "lat": 17.4420,
        "lng": 78.3455,
        "map_x": 150,
        "map_y": 430,
        "type": "transit",
        "safe_desk": "Gate A Security & Lost Kiosk",
    },
    {
        "name": "Student Union Security Desk",
        "short": "Security Desk",
        "lat": 17.4450,
        "lng": 78.3494,
        "map_x": 510,
        "map_y": 310,
        "type": "hub",
        "safe_desk": "Central Lost & Found Vault (24/7)",
    },
]


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def parse_iso_dt(ts: str) -> datetime:
    if not ts:
        return datetime.now(timezone.utc)
    cleaned = ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return datetime.now(timezone.utc)


def compare_locations(lost_item: dict, found_item: dict) -> dict:
    dist_m = haversine_meters(
        float(lost_item["lat"]),
        float(lost_item["lng"]),
        float(found_item["lat"]),
        float(found_item["lng"]),
    )
    same_zone = lost_item.get("location_name") == found_item.get("location_name")
    if same_zone:
        score = max(0.88, math.exp(-dist_m / 600.0))
    else:
        score = math.exp(-dist_m / 550.0)

    # Transit corridor boost (people drop items between Campus Gate A & Canteen/Security Desk)
    transit_zones = {"Campus Gate A", "Aurora Block B Canteen", "Student Union Security Desk"}
    transit_link = (
        lost_item.get("location_name") in transit_zones
        and found_item.get("location_name") in transit_zones
    )
    if transit_link and not same_zone:
        score = min(1.0, score + 0.14)

    score = max(0.0, min(1.0, score))

    if dist_m < 40:
        note = f"Exact zone match ({lost_item.get('location_name')}, ~{int(dist_m)}m apart)."
    elif dist_m <= 300:
        note = f"Close proximity ({int(dist_m)}m apart between {lost_item.get('location_name')} & {found_item.get('location_name')})."
    else:
        note = f"Separated by {int(dist_m)}m ({lost_item.get('location_name')} -> {found_item.get('location_name')})."

    return {
        "score": round(score, 4),
        "distance_meters": round(dist_m, 1),
        "same_zone": same_zone,
        "note": note,
    }


def compare_timestamps(lost_item: dict, found_item: dict) -> dict:
    dt_lost = parse_iso_dt(lost_item.get("event_time", ""))
    dt_found = parse_iso_dt(found_item.get("event_time", ""))
    delta_hours = (dt_found - dt_lost).total_seconds() / 3600.0

    anomaly = None
    if delta_hours < -2.5:
        # Found significantly BEFORE reported loss time -> suspicious or mismatched
        score = max(0.08, 0.35 * math.exp(delta_hours / 12.0))
        anomaly = (
            f"Temporal anomaly: Found timestamp is {abs(delta_hours):.1f}h earlier "
            "than reported lost time."
        )
        note = anomaly
    elif delta_hours < 0:
        # Small estimation margin (<= 2.5h)
        score = 0.80
        note = f"Within estimation margin (found {abs(delta_hours)*60:.0f}m before estimated loss)."
    elif delta_hours <= 6:
        score = 0.98 - (delta_hours / 6.0) * 0.08
        note = f"Found {delta_hours:.1f}h after loss (high temporal plausibility)."
    elif delta_hours <= 48:
        score = 0.90 - ((delta_hours - 6.0) / 42.0) * 0.22
        note = f"Found {delta_hours:.1f}h after loss (plausible recovery window)."
    elif delta_hours <= 168:
        score = 0.68 - ((delta_hours - 48.0) / 120.0) * 0.30
        note = f"Found {delta_hours/24:.1f} days after loss."
    else:
        score = max(0.15, 0.38 * math.exp(-(delta_hours - 168.0) / 240.0))
        note = f"Long gap ({delta_hours/24:.1f} days between lost & found)."

    return {
        "score": round(max(0.0, min(1.0, score)), 4),
        "delta_hours": round(delta_hours, 2),
        "anomaly": anomaly,
        "note": note,
    }


def recommend_handoff_zone(lost_item: dict, found_item: dict) -> dict:
    """Pick the nearest safe security/helpdesk hub between the found & lost locations."""
    mid_lat = (float(lost_item["lat"]) + float(found_item["lat"])) / 2.0
    mid_lng = (float(lost_item["lng"]) + float(found_item["lng"])) / 2.0

    best_zone = CAMPUS_ZONES[-1]
    best_dist = float("inf")
    for z in CAMPUS_ZONES:
        d = haversine_meters(mid_lat, mid_lng, z["lat"], z["lng"])
        # Slight preference for the 24/7 Student Union Security Hub
        weighted = d * (0.8 if z["type"] == "hub" else 1.0)
        if weighted < best_dist:
            best_dist = weighted
            best_zone = z

    return {
        "zone_name": best_zone["name"],
        "safe_desk": best_zone["safe_desk"],
        "lat": best_zone["lat"],
        "lng": best_zone["lng"],
    }
