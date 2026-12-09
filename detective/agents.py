"""Autonomous 4-Agent Detective Workflow Orchestrator."""

import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from detective.db import (
    BASE_DIR,
    bump_verification_attempts,
    get_item,
    get_match,
    get_verification_internal,
    insert_agent_log,
    insert_item,
    insert_notification,
    list_items,
    list_matches,
    update_item_status,
    update_match_status,
    upsert_match,
    upsert_verification,
    utc_now_iso,
)
from detective.gemini_client import gemini_grade_answers
from detective.geo_time import compare_locations, compare_timestamps, recommend_handoff_zone
from detective.nlp import (
    compare_descriptions,
    evaluate_verification_answers,
    extract_entities,
    generate_verification_questions,
    infer_category,
)
from detective.vision import compare_images, extract_visual_features, generate_match_proof_image

UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")
MATCH_THRESHOLD = 0.56
MAX_ATTEMPTS = 5


class TooManyAttempts(ValueError):
    """Raised when a match exceeded its verification attempt budget."""


def _short_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def _abs_image_path(rel_or_url: str | None) -> str | None:
    if not rel_or_url:
        return None
    filename = os.path.basename(rel_or_url)
    full = os.path.join(UPLOAD_DIR, filename)
    return full if os.path.exists(full) else None


def log_agent(
    agent_name: str,
    step_label: str,
    action_summary: str,
    details: dict | None = None,
    match_id: str | None = None,
    item_id: str | None = None,
    severity: str = "info",
) -> dict:
    entry = {
        "id": _short_id("log"),
        "agent_name": agent_name,
        "step_label": step_label,
        "action_summary": action_summary,
        "details": details or {},
        "match_id": match_id,
        "item_id": item_id,
        "severity": severity,
        "created_at": utc_now_iso(),
    }
    return insert_agent_log(entry)


def _send_notification(
    recipient_name: str,
    recipient_contact: str,
    recipient_role: str,
    title: str,
    message: str,
    channel: str = "push",
    match_id: str | None = None,
    item_id: str | None = None,
) -> dict:
    return insert_notification(
        {
            "id": _short_id("ntf"),
            "recipient_name": recipient_name,
            "recipient_contact": recipient_contact,
            "recipient_role": recipient_role,
            "channel": channel,
            "title": title,
            "message": message,
            "match_id": match_id,
            "item_id": item_id,
            "is_read": 0,
            "created_at": utc_now_iso(),
        }
    )


class ForensicsAgent:
    NAME = "Forensics & Intake Agent"

    @classmethod
    def ingest_item(cls, payload: dict, auto_scan: bool = True) -> dict:
        item_id = payload.get("id") or _short_id(payload["report_type"][:1].upper())
        title = payload["title"].strip()
        description = payload["description"].strip()
        vault_secrets = (payload.get("vault_secrets") or "").strip()

        category = payload.get("category", "Auto")
        if not category or category == "Auto":
            category = infer_category(title, description)

        rel_img = payload.get("image_path") or ""
        abs_img = _abs_image_path(rel_img)
        visual_feats = extract_visual_features(abs_img)
        # Note: Do NOT leak vault_secrets into public extracted_features keywords
        entities = extract_entities(title, description)

        extracted = {
            "entities": entities,
            "has_image": visual_feats.get("has_image", False),
            "dominant_colors": visual_feats.get("dominant_colors", []),
            "dhash": visual_feats.get("dhash", ""),
            "hsv_hist": visual_feats.get("hsv_hist", []),
            "edge_density": visual_feats.get("edge_density", 0.0),
            "aspect_ratio": visual_feats.get("aspect_ratio", 1.0),
        }

        item_record = {
            "id": item_id,
            "report_type": payload["report_type"],
            "title": title,
            "description": description,
            "category": category,
            "image_path": rel_img,
            "vault_secrets": vault_secrets,
            "location_name": payload["location_name"],
            "location_detail": payload.get("location_detail", ""),
            "lat": float(payload["lat"]),
            "lng": float(payload["lng"]),
            "event_time": payload["event_time"],
            "reporter_name": payload["reporter_name"],
            "reporter_contact": payload["reporter_contact"],
            "extracted_features": extracted,
            "status": "OPEN",
            "created_at": payload.get("created_at") or utc_now_iso(),
        }
        saved = insert_item(item_record)

        colors_summary = ", ".join(c["name"] for c in extracted["dominant_colors"][:2]) or "N/A"
        log_agent(
            cls.NAME,
            "1. Evidence Extraction",
            f"Indexed {saved['report_type'].upper()} case '{title}' ({category}) at {saved['location_name']}.",
            details={
                "brands": entities.get("brands", []),
                "markers": entities.get("markers", []),
                "dominant_colors": colors_summary,
                "vault_sealed": bool(vault_secrets and saved["report_type"] == "found"),
            },
            item_id=saved["id"],
            severity="info",
        )

        new_matches = []
        if auto_scan:
            new_matches = MatchmakerAgent.scan_for_item(saved["id"])

        return {"item": get_item(saved["id"], include_secrets=False), "matches": new_matches}


class MatchmakerAgent:
    NAME = "Cross-Modal Matchmaker Agent"

    @classmethod
    def evaluate_pair(cls, lost_item: dict, found_item: dict) -> dict:
        img_a = _abs_image_path(lost_item.get("image_path"))
        img_b = _abs_image_path(found_item.get("image_path"))
        feat_a = lost_item.get("extracted_features") or {}
        feat_b = found_item.get("extracted_features") or {}

        vis = compare_images(img_a, feat_a, img_b, feat_b)
        txt = compare_descriptions(lost_item, found_item)
        geo = compare_locations(lost_item, found_item)
        tim = compare_timestamps(lost_item, found_item)

        both_have_images = bool(feat_a.get("has_image") and feat_b.get("has_image"))
        if both_have_images:
            weights = {"image": 0.34, "text": 0.36, "geo": 0.15, "time": 0.15}
        else:
            weights = {"image": 0.14, "text": 0.50, "geo": 0.18, "time": 0.18}

        overall = (
            weights["image"] * vis["score"]
            + weights["text"] * txt["score"]
            + weights["geo"] * geo["score"]
            + weights["time"] * tim["score"]
        )

        anomalies = []
        if tim.get("anomaly"):
            anomalies.append(tim["anomaly"])
            overall *= 0.72
        if txt.get("brand_conflict"):
            anomalies.append("Brand conflict detected in item descriptions.")
        if not txt.get("category_match", True):
            anomalies.append("Cross-category mismatch penalty applied.")

        overall = round(max(0.0, min(1.0, overall)), 4)

        return {
            "overall_score": overall,
            "image_score": vis["score"],
            "text_score": txt["score"],
            "geo_score": geo["score"],
            "time_score": tim["score"],
            "score_details": {
                "weights": weights,
                "vision": vis,
                "text": txt,
                "geo": geo,
                "time": tim,
            },
            "anomaly_flags": anomalies,
        }

    @classmethod
    def scan_for_item(cls, item_id: str) -> list[dict]:
        target = get_item(item_id, include_secrets=True)
        if not target:
            return []
        if target["status"] in ("VERIFIED", "RECOVERED"):
            return []

        opposite_type = "found" if target["report_type"] == "lost" else "lost"
        candidates = [
            c
            for c in list_items(report_type=opposite_type, include_secrets=True)
            if c["status"] not in ("RECOVERED", "VERIFIED")
        ]

        created_or_updated = []
        for opp in candidates:
            lost_item = target if target["report_type"] == "lost" else opp
            found_item = opp if target["report_type"] == "lost" else target

            eval_res = cls.evaluate_pair(lost_item, found_item)
            if eval_res["overall_score"] >= MATCH_THRESHOLD:
                match_id = f"M_{lost_item['id']}_{found_item['id']}"
                proof_rel = ""
                abs_l = _abs_image_path(lost_item.get("image_path"))
                abs_f = _abs_image_path(found_item.get("image_path"))
                if abs_l and abs_f:
                    proof_filename = f"proof_{match_id}.png"
                    proof_abs = os.path.join(UPLOAD_DIR, proof_filename)
                    if generate_match_proof_image(
                        abs_l, abs_f, proof_abs, eval_res["image_score"] * 100.0
                    ):
                        proof_rel = f"/uploads/{proof_filename}"

                existing = get_match(match_id)
                is_brand_new = existing is None

                match_obj = upsert_match(
                    {
                        "id": match_id,
                        "lost_item_id": lost_item["id"],
                        "found_item_id": found_item["id"],
                        "overall_score": eval_res["overall_score"],
                        "image_score": eval_res["image_score"],
                        "text_score": eval_res["text_score"],
                        "geo_score": eval_res["geo_score"],
                        "time_score": eval_res["time_score"],
                        "score_details": eval_res["score_details"],
                        "proof_image_path": proof_rel,
                        "anomaly_flags": eval_res["anomaly_flags"],
                        "status": "CANDIDATE",
                    }
                )

                if lost_item["status"] == "OPEN":
                    update_item_status(lost_item["id"], "POTENTIAL_MATCH")
                if found_item["status"] == "OPEN":
                    update_item_status(found_item["id"], "POTENTIAL_MATCH")

                if is_brand_new:
                    pct = round(eval_res["overall_score"] * 100)
                    log_agent(
                        cls.NAME,
                        "2. Autonomous Match Detected",
                        f"Linked Lost '{lost_item['title']}' ↔ Found '{found_item['title']}' with {pct}% confidence.",
                        details={
                            "image_pct": round(eval_res["image_score"] * 100),
                            "text_pct": round(eval_res["text_score"] * 100),
                            "geo_pct": round(eval_res["geo_score"] * 100),
                            "time_pct": round(eval_res["time_score"] * 100),
                        },
                        match_id=match_obj["id"],
                        severity="success",
                    )
                    InterrogatorAgent.prepare_verification(match_obj["id"])
                    RecoveryCoordinatorAgent.notify_potential_match(get_match(match_obj["id"]))

                created_or_updated.append(get_match(match_obj["id"]))

        if not created_or_updated:
            log_agent(
                cls.NAME,
                "2. Autonomous Scan",
                f"Scanned {len(candidates)} opposite case(s) for '{target['title']}'; no match >= {int(MATCH_THRESHOLD*100)}% yet. Monitoring active.",
                item_id=target["id"],
                severity="info",
            )

        created_or_updated.sort(key=lambda m: m["overall_score"], reverse=True)
        return created_or_updated

    @classmethod
    def run_autonomous_sweep(cls) -> dict:
        lost_items = [i for i in list_items("lost", include_secrets=True) if i["status"] != "RECOVERED"]
        found_items = [i for i in list_items("found", include_secrets=True) if i["status"] != "RECOVERED"]
        found_matches = []
        seen_ids = set()

        for l_item in lost_items:
            res = cls.scan_for_item(l_item["id"])
            for m in res:
                if m["id"] not in seen_ids:
                    seen_ids.add(m["id"])
                    found_matches.append(m)

        log_agent(
            cls.NAME,
            "Autonomous Sweep Complete",
            f"Evaluated {len(lost_items)} lost x {len(found_items)} found items; {len(found_matches)} active match(es) maintained.",
            severity="info",
        )
        return {"scanned_pairs": len(lost_items) * len(found_items), "active_matches": len(found_matches)}


class InterrogatorAgent:
    NAME = "Ownership Interrogator Agent"

    @classmethod
    def prepare_verification(cls, match_id: str) -> dict | None:
        match = get_match(match_id)
        if not match:
            return None
        existing = get_verification_internal(match_id)
        if existing and existing.get("questions"):
            return get_match(match_id)["verification"]

        found_full = get_item(match["found_item_id"], include_secrets=True)
        lost_full = get_item(match["lost_item_id"], include_secrets=True)
        questions = generate_verification_questions(found_full, lost_full)

        ver = upsert_verification(
            {
                "id": _short_id("VER"),
                "match_id": match_id,
                "questions": questions,
                "claimant_answers": [],
                "score_breakdown": [],
                "overall_verdict": "PENDING",
                "confidence": 0.0,
                "reasoning": "Awaiting claimant answers to Detective Vault questions.",
            }
        )
        update_match_status(match_id, "VERIFICATION_ACTIVE")

        log_agent(
            cls.NAME,
            "3. Verification Protocol Armed",
            f"Generated {len(questions)} non-leading ownership questions from protected Detective Vault clues.",
            details={"clue_types": [q["clue_type"] for q in questions]},
            match_id=match_id,
            severity="info",
        )
        return ver

    @classmethod
    def submit_answers(cls, match_id: str, answers: list[str]) -> dict:
        match = get_match(match_id)
        if not match:
            raise ValueError("Match not found")

        ver_internal = get_verification_internal(match_id)
        if not ver_internal:
            cls.prepare_verification(match_id)
            ver_internal = get_verification_internal(match_id)

        if match["status"] in ("VERIFIED", "RECOVERED"):
            raise ValueError("Match already verified")
        if (ver_internal.get("attempts") or 0) >= MAX_ATTEMPTS:
            raise TooManyAttempts("Too many attempts. Please contact the Security Desk.")
        bump_verification_attempts(match_id)

        questions = ver_internal["questions"]
        local_eval = evaluate_verification_answers(questions, answers)

        # Optional Gemini LLM verification enhancement
        found_full = get_item(match["found_item_id"], include_secrets=True)
        gemini_eval = gemini_grade_answers(found_full, questions, answers)
        if gemini_eval:
            try:
                g_conf = max(0.0, min(100.0, float(gemini_eval["confidence"])))
            except (TypeError, ValueError):
                g_conf = local_eval["confidence"]
            # LLM may refine the local score but can never rescue a weak answer (prompt-injection guard)
            blended_conf = round(min(0.4 * local_eval["confidence"] + 0.6 * g_conf,
                                     local_eval["confidence"] + 15.0), 1)
            local_eval["confidence"] = blended_conf
            local_eval["reasoning"] = f"[Gemini + Local CV/NLP] {gemini_eval.get('reasoning', local_eval['reasoning'])}"
            if blended_conf >= 72.0:
                local_eval["overall_verdict"] = "VERIFIED"
            elif blended_conf >= 45.0:
                local_eval["overall_verdict"] = "NEEDS_MORE_INFO"
            else:
                local_eval["overall_verdict"] = "REJECTED"
            per_q = gemini_eval.get("per_question", [])
            for idx, item in enumerate(local_eval["score_breakdown"]):
                if idx < len(per_q):
                    try:
                        gs = max(0.0, min(100.0, float(per_q[idx].get("score", item["score"]))))
                    except (TypeError, ValueError, AttributeError):
                        continue
                    item["score"] = round(0.4 * item["score"] + 0.6 * gs, 1)
                    item["note"] = per_q[idx].get("note", item["note"])

        if local_eval["overall_verdict"] == "VERIFIED" and local_eval.get("vault_hits", 1) == 0:
            local_eval["overall_verdict"] = "NEEDS_MORE_INFO"
            local_eval["reasoning"] = (
                "Answers matched only publicly visible details. At least one sealed-vault clue must be "
                "recalled correctly; please contact the Security Desk for manual review."
            )

        verdict = local_eval["overall_verdict"]
        confidence = local_eval["confidence"]

        ver_record = {
            "id": ver_internal["id"],
            "match_id": match_id,
            "questions": questions,
            "claimant_answers": answers,
            "score_breakdown": local_eval["score_breakdown"],
            "overall_verdict": verdict,
            "confidence": confidence,
            "reasoning": local_eval["reasoning"],
            "recovery_code": ver_internal.get("recovery_code", ""),
            "pickup_pin": ver_internal.get("pickup_pin", ""),
            "handoff_zone": ver_internal.get("handoff_zone", ""),
            "handoff_time": ver_internal.get("handoff_time", ""),
            "owner_confirmed": ver_internal.get("owner_confirmed", 0),
            "finder_confirmed": ver_internal.get("finder_confirmed", 0),
        }
        upsert_verification(ver_record)

        if verdict == "VERIFIED":
            log_agent(
                cls.NAME,
                "3. Ownership Verified",
                f"Claimant passed Detective Vault interrogation ({confidence}% confidence). Handing off to Recovery Agent.",
                details={"confidence": confidence},
                match_id=match_id,
                severity="success",
            )
            RecoveryCoordinatorAgent.issue_recovery_pass(match_id)
        elif verdict == "NEEDS_MORE_INFO":
            update_match_status(match_id, "VERIFICATION_ACTIVE")
            log_agent(
                cls.NAME,
                "3. Verification Inconclusive",
                f"Claim scored {confidence}%. Requested clearer identifying evidence before release.",
                details={"confidence": confidence},
                match_id=match_id,
                severity="warning",
            )
            _send_notification(
                match["lost_item"]["reporter_name"],
                match["lost_item"]["reporter_contact"],
                "owner",
                "Additional Verification Detail Needed",
                f"Your claim for '{match['found_item']['title']}' scored {confidence}%. Please refine your answers with more specific marks/contents.",
                channel="push",
                match_id=match_id,
            )
        else:
            update_match_status(match_id, "REJECTED")
            update_item_status(match["found_item_id"], "OPEN")
            log_agent(
                cls.NAME,
                "3. Claim Rejected (Security Guard)",
                f"Blocked unverified claim ({confidence}%). Found item remains secured in Detective Vault.",
                details={"confidence": confidence},
                match_id=match_id,
                severity="alert",
            )
            _send_notification(
                match["found_item"]["reporter_name"],
                match["found_item"]["reporter_contact"],
                "finder",
                "Security Shield: Unverified Claim Blocked",
                f"A claim for '{match['found_item']['title']}' failed ownership verification ({confidence}%). Item stays protected.",
                channel="push",
                match_id=match_id,
            )

        return get_match(match_id)


class RecoveryCoordinatorAgent:
    NAME = "Notification & Recovery Agent"

    @classmethod
    def notify_potential_match(cls, match: dict) -> None:
        if not match:
            return
        pct = round(match["overall_score"] * 100)
        lost = match["lost_item"]
        found = match["found_item"]

        _send_notification(
            lost["reporter_name"],
            lost["reporter_contact"],
            "owner",
            f"Detective Match Found ({pct}% Confidence)",
            f"A found '{found['title']}' near {found['location_name']} matches your lost '{lost['title']}'. Answer 3 quick verification questions to unlock pickup.",
            channel="email",
            match_id=match["id"],
            item_id=lost["id"],
        )
        _send_notification(
            found["reporter_name"],
            found["reporter_contact"],
            "finder",
            f"Potential Owner Located ({pct}% Match)",
            f"CampusTrace matched your found '{found['title']}' with a lost report from {lost['reporter_name']}. Ownership interrogation is now active.",
            channel="push",
            match_id=match["id"],
            item_id=found["id"],
        )
        log_agent(
            cls.NAME,
            "4. Multi-Channel Alert Dispatched",
            f"Notified owner ({lost['reporter_name']}) & finder ({found['reporter_name']}) of {pct}% match.",
            match_id=match["id"],
            severity="info",
        )

    @classmethod
    def issue_recovery_pass(cls, match_id: str) -> dict:
        match = get_match(match_id)
        ver = get_verification_internal(match_id)
        lost = match["lost_item"]
        found = match["found_item"]

        handoff = recommend_handoff_zone(lost, found)
        recovery_code = ver.get("recovery_code") or f"TM-{secrets.randbelow(9000) + 1000}"
        pickup_pin = ver.get("pickup_pin") or f"{secrets.randbelow(900000) + 100000}"
        handoff_dt = (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%Y-%m-%d %H:%M UTC")
        handoff_zone_str = f"{handoff['zone_name']} — {handoff['safe_desk']}"

        ver["recovery_code"] = recovery_code
        ver["pickup_pin"] = pickup_pin
        ver["handoff_zone"] = handoff_zone_str
        ver["handoff_time"] = handoff_dt
        upsert_verification(ver)

        update_match_status(match_id, "VERIFIED")
        update_item_status(lost["id"], "VERIFIED")
        update_item_status(found["id"], "VERIFIED")

        _send_notification(
            lost["reporter_name"],
            lost["reporter_contact"],
            "owner",
            f"Recovery Pass Issued: {recovery_code}",
            f"Ownership verified! Meet at {handoff_zone_str} around {handoff_dt}. Present Pickup PIN {pickup_pin}.",
            channel="sms",
            match_id=match_id,
        )
        _send_notification(
            found["reporter_name"],
            found["reporter_contact"],
            "finder",
            f"Verified Owner Ready for Handoff ({recovery_code})",
            f"Owner {lost['reporter_name']} passed verification. Safe Handoff Hub: {handoff_zone_str}. Verify Pickup PIN {pickup_pin}.",
            channel="email",
            match_id=match_id,
        )

        log_agent(
            cls.NAME,
            "4. Digital Recovery Pass Issued",
            f"Issued Pass {recovery_code} (PIN {pickup_pin}) at {handoff_zone_str}. Dual confirmation armed.",
            details={"recovery_code": recovery_code, "handoff_zone": handoff_zone_str},
            match_id=match_id,
            severity="success",
        )
        return get_match(match_id)

    @classmethod
    def confirm_handoff(cls, match_id: str, role: str) -> dict:
        ver = get_verification_internal(match_id)
        if not ver or ver.get("overall_verdict") != "VERIFIED":
            raise ValueError("Match must be VERIFIED before confirming handoff.")
        current = get_match(match_id)
        if current and current["status"] == "RECOVERED":
            return current

        if role == "owner":
            ver["owner_confirmed"] = 1
        elif role == "finder":
            ver["finder_confirmed"] = 1
        elif role == "both" and os.environ.get("DEMO_MODE", "1") == "1":
            ver["owner_confirmed"] = 1
            ver["finder_confirmed"] = 1
        else:
            raise ValueError("Invalid role; expected 'owner', 'finder', or 'both'.")

        upsert_verification(ver)
        match = get_match(match_id)

        if ver["owner_confirmed"] and ver["finder_confirmed"]:
            update_match_status(match_id, "RECOVERED")
            update_item_status(match["lost_item_id"], "RECOVERED")
            update_item_status(match["found_item_id"], "RECOVERED")
            log_agent(
                cls.NAME,
                "5. Case Closed — Item Recovered!",
                f"Both Owner & Finder confirmed handover for Pass {ver['recovery_code']}. Case closed successfully.",
                match_id=match_id,
                severity="success",
            )
            _send_notification(
                match["lost_item"]["reporter_name"],
                match["lost_item"]["reporter_contact"],
                "owner",
                f"Case Closed: {ver['recovery_code']} Recovered",
                f"Your '{match['lost_item']['title']}' recovery is officially complete. Thank you for using CampusTrace!",
                channel="push",
                match_id=match_id,
            )
        else:
            who = "Owner" if role == "owner" else "Finder"
            log_agent(
                cls.NAME,
                "4. Handoff Check-in Recorded",
                f"{who} confirmed handover for Pass {ver['recovery_code']}. Waiting for second party confirmation.",
                match_id=match_id,
                severity="info",
            )

        return get_match(match_id)
