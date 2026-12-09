"""TraceMind AI — The Lost & Found Detective Web Server & API."""

import base64
import os
import re
import uuid
from datetime import datetime, timezone

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

from detective.agents import (
    ForensicsAgent,
    InterrogatorAgent,
    MatchmakerAgent,
    RecoveryCoordinatorAgent,
    UPLOAD_DIR,
)
from detective.db import (
    BASE_DIR,
    get_match,
    init_db,
    list_agent_logs,
    list_items,
    list_matches,
    list_notifications,
    mark_notifications_read,
    set_setting,
    update_match_status,
    upsert_verification,
    get_verification_internal,
)
from detective.gemini_client import get_active_api_key
from detective.geo_time import CAMPUS_ZONES
from detective.seed_data import ensure_seed_data

STATIC_DIR = os.path.join(BASE_DIR, "static")

app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static")
CORS(app)

init_db()
ensure_seed_data(force=False)


def _save_base64_image(data_url: str) -> str:
    if not data_url:
        return ""
    if data_url.startswith("/uploads/"):
        return data_url
    match = re.match(r"^data:image/(png|jpeg|jpg|webp);base64,(.+)$", data_url, re.DOTALL | re.IGNORECASE)
    if not match:
        return ""
    ext = match.group(1).lower()
    if ext == "jpeg":
        ext = "jpg"
    raw = base64.b64decode(match.group(2))
    filename = f"upload_{uuid.uuid4().hex[:10]}.{ext}"
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    with open(os.path.join(UPLOAD_DIR, filename), "wb") as f:
        f.write(raw)
    return f"/uploads/{filename}"


@app.route("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.route("/uploads/<path:filename>")
def serve_upload(filename):
    return send_from_directory(UPLOAD_DIR, filename)


@app.route("/api/bootstrap", methods=["GET"])
def api_bootstrap():
    items = list_items()
    matches = list_matches()
    notifications = list_notifications(limit=60)
    agent_logs = list_agent_logs(limit=80)

    total_lost = sum(1 for i in items if i["report_type"] == "lost")
    total_found = sum(1 for i in items if i["report_type"] == "found")
    verified_count = sum(1 for m in matches if m["status"] in ("VERIFIED", "RECOVERED"))
    recovered_count = sum(1 for m in matches if m["status"] == "RECOVERED")
    avg_conf = (
        round(sum(m["overall_score"] for m in matches) / len(matches) * 100, 1)
        if matches
        else 0.0
    )

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")

    demo_presets = [
        {
            "label": "Autofill Lost Wallet (Matches Auditorium Found Wallet)",
            "report_type": "lost",
            "title": "Brown Leather Wallet with Metro Card",
            "description": "Lost my stitched brown leather bifold wallet in the Main Auditorium after the afternoon talk.",
            "category": "Bags & Wallets",
            "location_name": "Main Auditorium",
            "location_detail": "Center seating Row G",
            "image_path": "/uploads/sample_lost_wallet_preview.jpg",
            "event_time": now_iso,
            "reporter_name": "Rohan Singh",
            "reporter_contact": "rohan.s@campus.edu",
        },
        {
            "label": "Autofill Found MacBook (Matches NIAT Lab Lost Laptop)",
            "report_type": "found",
            "title": "Apple MacBook Pro 14 Silver with Sticker",
            "description": "Found a silver MacBook Pro 14-inch left charging at Workstation 6 inside the NIAT Innovation Lab.",
            "category": "Electronics",
            "location_name": "NIAT Innovation Lab",
            "location_detail": "Workstation 6 Desk",
            "image_path": "/uploads/sample_found_macbook_preview.jpg",
            "vault_secrets": "Blue round NASA sticker on lid bottom-left; login user displays Harshith; MagSafe 3 charger attached",
            "event_time": now_iso,
            "reporter_name": "Lab Coordinator",
            "reporter_contact": "robotics.lab@campus.edu",
        },
    ]

    return jsonify(
        {
            "zones": CAMPUS_ZONES,
            "items": items,
            "matches": matches,
            "notifications": notifications,
            "agent_logs": agent_logs,
            "gemini_configured": bool(get_active_api_key()),
            "demo_presets": demo_presets,
            "stats": {
                "total_items": len(items),
                "total_lost": total_lost,
                "total_found": total_found,
                "active_matches": len(matches),
                "verified_cases": verified_count,
                "recovered_cases": recovered_count,
                "avg_match_confidence": avg_conf,
                "unread_notifications": sum(1 for n in notifications if not n["is_read"]),
            },
        }
    )


@app.route("/api/items", methods=["POST"])
def api_create_item():
    if request.content_type and "multipart/form-data" in request.content_type:
        data = dict(request.form)
        file = request.files.get("image")
        if file and file.filename:
            ext = os.path.splitext(file.filename)[1].lower() or ".png"
            filename = f"upload_{uuid.uuid4().hex[:10]}{ext}"
            os.makedirs(UPLOAD_DIR, exist_ok=True)
            file.save(os.path.join(UPLOAD_DIR, filename))
            data["image_path"] = f"/uploads/{filename}"
    else:
        data = request.get_json(silent=True) or {}
        if data.get("image_data"):
            data["image_path"] = _save_base64_image(data["image_data"])

    required = ["report_type", "title", "description", "location_name", "lat", "lng", "event_time", "reporter_name", "reporter_contact"]
    missing = [k for k in required if not str(data.get(k, "")).strip()]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400

    res = ForensicsAgent.ingest_item(data, auto_scan=True)
    return jsonify(res), 201


@app.route("/api/sweep", methods=["POST"])
def api_sweep():
    res = MatchmakerAgent.run_autonomous_sweep()
    return jsonify(res)


@app.route("/api/matches/<match_id>", methods=["GET"])
def api_get_match(match_id):
    match = get_match(match_id)
    if not match:
        return jsonify({"error": "Match not found"}), 404
    logs = list_agent_logs(limit=50, match_id=match_id)
    return jsonify({"match": match, "logs": logs})


@app.route("/api/matches/<match_id>/verify", methods=["POST"])
def api_verify_match(match_id):
    body = request.get_json(silent=True) or {}
    answers = body.get("answers", [])
    if not isinstance(answers, list):
        return jsonify({"error": "answers must be a list"}), 400
    try:
        updated = InterrogatorAgent.submit_answers(match_id, [str(a) for a in answers])
        return jsonify({"match": updated})
    except ValueError as e:
        return jsonify({"error": str(e)}), 404


@app.route("/api/matches/<match_id>/retry-verify", methods=["POST"])
def api_retry_verify(match_id):
    ver = get_verification_internal(match_id)
    if not ver:
        return jsonify({"error": "Verification not found"}), 404
    ver["overall_verdict"] = "PENDING"
    ver["claimant_answers"] = []
    ver["score_breakdown"] = []
    ver["confidence"] = 0.0
    ver["reasoning"] = "Verification session reset for fresh interrogation."
    upsert_verification(ver)
    update_match_status(match_id, "VERIFICATION_ACTIVE")
    return jsonify({"match": get_match(match_id)})


@app.route("/api/matches/<match_id>/handoff", methods=["POST"])
def api_confirm_handoff(match_id):
    body = request.get_json(silent=True) or {}
    role = body.get("role", "both")
    try:
        updated = RecoveryCoordinatorAgent.confirm_handoff(match_id, role)
        return jsonify({"match": updated})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/notifications/read", methods=["POST"])
def api_mark_notifications_read():
    mark_notifications_read()
    return jsonify({"ok": True})


@app.route("/api/settings", methods=["POST"])
def api_save_settings():
    body = request.get_json(silent=True) or {}
    if "gemini_api_key" in body:
        set_setting("gemini_api_key", str(body["gemini_api_key"]).strip())
    return jsonify({"gemini_configured": bool(get_active_api_key())})


@app.route("/api/reset-demo", methods=["POST"])
def api_reset_demo():
    ensure_seed_data(force=True)
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050, debug=False)
