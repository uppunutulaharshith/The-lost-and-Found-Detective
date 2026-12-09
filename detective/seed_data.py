"""Seeds realistic photo evidence and Lost & Found detective cases."""

import os
from datetime import datetime, timedelta, timezone
import cv2
import numpy as np
from PIL import Image, ImageEnhance

from detective.agents import ForensicsAgent, InterrogatorAgent, UPLOAD_DIR
from detective.db import BASE_DIR, list_items, reset_all_data

ASSETS_DIR = os.path.join(BASE_DIR, "static", "assets")


def _dt_hours_ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M")


def _prepare_real_photo(src_name: str, dst_name: str, variant: str = "original") -> str:
    """Save a crisp web-sized copy or realistic second-angle camera variant from real photos."""
    src_path = os.path.join(ASSETS_DIR, src_name)
    dst_path = os.path.join(UPLOAD_DIR, dst_name)
    os.makedirs(UPLOAD_DIR, exist_ok=True)

    img = cv2.imread(src_path)
    if img is None:
        return dst_path

    # Resize to crisp 768px max dimension for fast OpenCV processing and web display
    h, w = img.shape[:2]
    scale = 768.0 / max(h, w)
    if scale < 1.0:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    h, w = img.shape[:2]

    if variant == "lost_angle":
        m = cv2.getRotationMatrix2D((w / 2, h / 2), -2.5, 1.12)
        img = cv2.warpAffine(img, m, (w, h), borderMode=cv2.BORDER_REFLECT_101)
        pil_img = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        pil_img = ImageEnhance.Brightness(pil_img).enhance(1.05)
        pil_img = ImageEnhance.Color(pil_img).enhance(1.05)
        pil_img.save(dst_path, quality=92)
        return dst_path

    if variant == "found_angle":
        m = cv2.getRotationMatrix2D((w / 2, h / 2), 2.8, 1.16)
        img = cv2.warpAffine(img, m, (w, h), borderMode=cv2.BORDER_REFLECT_101)
        # Clean zoom-crop offset (no edge reflection visible)
        y1, x1 = int(h * 0.04), int(w * 0.05)
        img = img[y1 : h - int(h * 0.02), x1 : w - int(w * 0.01)]
        img = cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
        pil_img = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        pil_img = ImageEnhance.Brightness(pil_img).enhance(0.93)
        pil_img = ImageEnhance.Contrast(pil_img).enhance(1.07)
        pil_img.save(dst_path, quality=92)
        return dst_path

    cv2.imwrite(dst_path, img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return dst_path


def ensure_seed_data(force: bool = False) -> None:
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    if not force and len(list_items()) > 0:
        return

    if force:
        reset_all_data()

    imgs = {
        "lost_xm5": "sample_lost_xm5.jpg",
        "found_xm5": "sample_found_xm5.jpg",
        "lost_bag": "sample_lost_bag.jpg",
        "found_bag": "sample_found_bag.jpg",
        "lost_phone": "sample_lost_phone.jpg",
        "found_phone": "sample_found_phone.jpg",
        "found_wallet": "sample_found_wallet.jpg",
        "lost_macbook": "sample_lost_macbook.jpg",
        "sample_wallet_lost": "sample_lost_wallet_preview.jpg",
        "sample_macbook_found": "sample_found_macbook_preview.jpg",
    }

    _prepare_real_photo("real_xm5.jpg", imgs["lost_xm5"], "lost_angle")
    _prepare_real_photo("real_xm5.jpg", imgs["found_xm5"], "found_angle")

    _prepare_real_photo("real_backpack.jpg", imgs["lost_bag"], "lost_angle")
    _prepare_real_photo("real_backpack.jpg", imgs["found_bag"], "found_angle")

    _prepare_real_photo("real_iphone_lost.jpg", imgs["lost_phone"], "original")
    _prepare_real_photo("real_iphone_found.jpg", imgs["found_phone"], "original")

    _prepare_real_photo("real_wallet.jpg", imgs["found_wallet"], "found_angle")
    _prepare_real_photo("real_wallet.jpg", imgs["sample_wallet_lost"], "lost_angle")

    _prepare_real_photo("real_macbook.jpg", imgs["lost_macbook"], "lost_angle")
    _prepare_real_photo("real_macbook.jpg", imgs["sample_macbook_found"], "found_angle")

    # Seed Case 1: Sony WH-1000XM5 Headphones (Matched & awaiting user Verification demo)
    ForensicsAgent.ingest_item(
        {
            "id": "L_XM5_01",
            "report_type": "lost",
            "title": "Sony WH-1000XM5 Matte Black Headphones",
            "description": "Left my matte black Sony WH-1000XM5 wireless over-ear headphones on the wooden oak table near the 2nd floor quiet study pods.",
            "category": "Electronics",
            "image_path": f"/uploads/{imgs['lost_xm5']}",
            "location_name": "Central Library",
            "location_detail": "2nd Floor Quiet Study Pods",
            "lat": 17.4452,
            "lng": 78.3489,
            "event_time": _dt_hours_ago(4.5),
            "reporter_name": "Aarav Kulkarni",
            "reporter_contact": "aarav.k@campus.edu",
        },
        auto_scan=False,
    )
    ForensicsAgent.ingest_item(
        {
            "id": "F_XM5_01",
            "report_type": "found",
            "title": "Black Sony Over-Ear Wireless Headset",
            "description": "Found matte black Sony noise-cancelling headphones on Study Table 14 next to a notebook. Turned in to the Library Desk.",
            "category": "Electronics",
            "image_path": f"/uploads/{imgs['found_xm5']}",
            "vault_secrets": "Small silver scratch on left earcup hinge; red braided USB-C cable inside case; initials AK written on inner tag",
            "location_name": "Central Library",
            "location_detail": "2nd Floor Study Table 14",
            "lat": 17.4453,
            "lng": 78.3490,
            "event_time": _dt_hours_ago(2.5),
            "reporter_name": "Meera Nair",
            "reporter_contact": "meera.nair@campus.edu",
        },
        auto_scan=True,
    )

    # Seed Case 2: Navy Herschel Backpack (Matched across nearby zones)
    ForensicsAgent.ingest_item(
        {
            "id": "L_BAG_02",
            "report_type": "lost",
            "title": "Navy Blue Herschel Classic Backpack",
            "description": "Misplaced my navy blue Herschel canvas backpack with brown leather diamond patch near the wooden seating of the cafeteria.",
            "category": "Bags & Wallets",
            "image_path": f"/uploads/{imgs['lost_bag']}",
            "location_name": "Aurora Block B Canteen",
            "location_detail": "Wooden Bench Seating",
            "lat": 17.4445,
            "lng": 78.3472,
            "event_time": _dt_hours_ago(7.0),
            "reporter_name": "Riya Sharma",
            "reporter_contact": "riya.sharma@campus.edu",
        },
        auto_scan=False,
    )
    ForensicsAgent.ingest_item(
        {
            "id": "F_BAG_02",
            "report_type": "found",
            "title": "Blue Canvas Daypack with Orange Carabiner",
            "description": "Found a navy blue backpack with leather diamond emblem left on a bench outside the Student Union walkway.",
            "category": "Bags & Wallets",
            "image_path": f"/uploads/{imgs['found_bag']}",
            "vault_secrets": "Orange climbing carabiner attached on side zipper; Pikachu sticker inside laptop sleeve; spiral physics notebook inside",
            "location_name": "Student Union Security Desk",
            "location_detail": "West Walkway Bench",
            "lat": 17.4450,
            "lng": 78.3494,
            "event_time": _dt_hours_ago(5.0),
            "reporter_name": "Devansh Patel",
            "reporter_contact": "+91-98490-22114",
        },
        auto_scan=True,
    )

    # Seed Case 3: iPhone 15 Pro (Already Verified -> Digital Recovery Pass Demo)
    ForensicsAgent.ingest_item(
        {
            "id": "L_PHN_03",
            "report_type": "lost",
            "title": "iPhone 15 Pro Space Black",
            "description": "Dropped my space black iPhone 15 Pro between Metro Transit Gate A and the Campus Cafeteria path.",
            "category": "Electronics",
            "image_path": f"/uploads/{imgs['lost_phone']}",
            "location_name": "Campus Gate A",
            "location_detail": "Shuttle Stop Path",
            "lat": 17.4420,
            "lng": 78.3455,
            "event_time": _dt_hours_ago(14.0),
            "reporter_name": "Kabir Mehta",
            "reporter_contact": "kabir.m@campus.edu",
        },
        auto_scan=False,
    )
    res3 = ForensicsAgent.ingest_item(
        {
            "id": "F_PHN_03",
            "report_type": "found",
            "title": "Black iPhone with Cracked Screen Protector",
            "description": "Picked up a black iPhone near the cafeteria entrance shuttle drop-off. Screen is locked and battery at 42%.",
            "category": "Electronics",
            "image_path": f"/uploads/{imgs['found_phone']}",
            "vault_secrets": "Lockscreen wallpaper shows a golden retriever dog on a beach; green MagSafe sticker on back; hairline crack at top right corner",
            "location_name": "Aurora Block B Canteen",
            "location_detail": "Shuttle Drop-off Curb",
            "lat": 17.4445,
            "lng": 78.3472,
            "event_time": _dt_hours_ago(11.0),
            "reporter_name": "Ananya Rao",
            "reporter_contact": "ananya.rao@campus.edu",
        },
        auto_scan=True,
    )
    m3 = next((m for m in res3.get("matches", []) if m["id"] == "M_L_PHN_03_F_PHN_03"), None)
    if m3:
        InterrogatorAgent.submit_answers(
            m3["id"],
            [
                "A golden retriever dog sitting on a sunny beach",
                "Green MagSafe ring sticker on the back",
                "Hairline crack near the top right corner of the screen protector",
            ],
        )

    # Seed Open Unmatched Items (for Live Demo Submission!)
    ForensicsAgent.ingest_item(
        {
            "id": "F_WAL_04",
            "report_type": "found",
            "title": "Brown Leather Bifold Wallet",
            "description": "Found a stitched brown leather bifold wallet wedged under Row G seat in the Main Auditorium after the afternoon seminar.",
            "category": "Bags & Wallets",
            "image_path": f"/uploads/{imgs['found_wallet']}",
            "vault_secrets": "Metro transit smart card and 350 rupees cash inside; gold embossed initials RS on inner flap; small coffee stain near bottom corner",
            "location_name": "Main Auditorium",
            "location_detail": "Row G Seat 12",
            "lat": 17.4437,
            "lng": 78.3514,
            "event_time": _dt_hours_ago(1.5),
            "reporter_name": "Campus Security Officer",
            "reporter_contact": "security@campus.edu",
        },
        auto_scan=True,
    )

    ForensicsAgent.ingest_item(
        {
            "id": "L_MAC_05",
            "report_type": "lost",
            "title": "Silver MacBook Pro 14-inch Laptop",
            "description": "Left my silver Apple MacBook Pro 14 laptop at Workstation 6 in the Innovation & Robotics Lab during the hackathon sprint.",
            "category": "Electronics",
            "image_path": f"/uploads/{imgs['lost_macbook']}",
            "location_name": "NIAT Innovation Lab",
            "location_detail": "Workstation 6",
            "lat": 17.4467,
            "lng": 78.3508,
            "event_time": _dt_hours_ago(3.0),
            "reporter_name": "Harshith V.",
            "reporter_contact": "harshith@campus.edu",
        },
        auto_scan=True,
    )
