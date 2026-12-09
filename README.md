# CampusTrace — The Lost & Found Detective

**Aurora University & NIAT Hackathon Edition**

An AI-powered Lost & Found platform built for the **"The Lost & Found Detective"** challenge. It autonomously matches lost and found items across **images, descriptions, timestamps, and locations**, verifies true ownership through **non-leading Detective Vault questions**, notifies users, and coordinates **secure item recovery** via a 4-agent workflow.

## Problem Statement

> Develop an AI-powered Lost & Found platform that intelligently matches lost and found items using images, descriptions, timestamps, and locations. The system should autonomously identify potential matches, verify ownership through relevant questions, notify users, and facilitate item recovery through an agentic workflow.

## 4-Agent Autonomous Architecture

1. **Vision & Forensics Intake Agent (`detective/agents.py`, `detective/vision.py`)**
   - Uses **OpenCV + NumPy** to extract HSV color histograms, ORB structural keypoints, 64-bit perceptual dHash, edge density, and top-3 dominant RGB color palettes.
   - Extracts NLP entities (brands, colors, model codes, distinguishing markers) while sealing private finder clues inside the **Detective Vault**.
2. **Spatio-Temporal & CV Matcher Agent (`detective/agents.py`, `detective/geo_time.py`)**
   - Fuses 4 weighted signals:
     - **Visual Similarity (34%)**: OpenCV HSV histogram correlation, ORB keypoint descriptor matching, palette alignment, and dHash — plus generates side-by-side **OpenCV Forensic Keypoint Proof** images (`proof_<match_id>.png`).
     - **Semantic & Entity NLP (36%)**: Synonym-normalized cosine similarity, character-bigram fuzzy matching, brand conflict detection, and category gating.
     - **Geospatial Proximity (15%)**: Haversine distance across Aurora University & NIAT landmarks (`Central Library`, `NIAT Innovation Lab`, `Aurora Block B Canteen`, `Main Auditorium`, `Student Union Security Desk`, `Campus Gate A`).
     - **Temporal Plausibility (15%)**: Chronological order verification + anomaly detection if found time precedes loss time.
3. **Ownership Interrogator Agent (`detective/nlp.py`, `detective/gemini_client.py`)**
   - Generates 3 non-leading verification questions directly from the Found item's sealed Detective Vault clues.
   - Grades claimant responses locally via semantic + fuzzy clue matching (with optional **Gemini 2.0 Flash** multimodal grading via Settings).
   - Blocks imposters (`<45%` → `REJECTED`) and approves true owners (`>=72%` → `VERIFIED`).
4. **Recovery & Dispatch Agent (`detective/agents.py`)**
   - Dispatches multi-channel notifications (Push / Email / SMS dispatch log) to both Owner and Finder.
   - Recommends the nearest Safe Handoff Hub, issues a **Digital Recovery Pass** (`TM-XXXX`, 6-digit Pickup PIN, QR code), and tracks dual confirmation (`Confirm Physical Handover`) to close cases as `RECOVERED`.

## Security & Anti-Fraud Guardrails (Detective Vault)

- **Vault Masking**: Public API endpoints strictly mask `vault_secrets` as `[PROTECTED BY DETECTIVE VAULT]`.
- **Clue Stripping**: `expected_clues` and `raw_reference` are stripped from verification question payloads sent to the frontend so claimants cannot inspect ground-truth answers.
- **Imposter Blocking**: Failed ownership attempts log a Security Shield alert and keep the found item secured for the true owner.

## Tech Stack

- **Backend**: Python 3, Flask, Flask-CORS, SQLite (`tracemind.db`)
- **Computer Vision**: OpenCV (`opencv-python`), Pillow, NumPy
- **NLP & Geo-Time**: Custom semantic/fuzzy entity engine + Haversine geospatial & temporal decay models + optional Gemini 2.0 Flash REST integration
- **Frontend**: HTML5, CSS3, Vanilla JS SPA (zero external CDN dependencies)

## Setup & Run Instructions

```bash
pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:5050** in your browser (or double-click `run.bat` on Windows).

To run automated end-to-end tests:

```bash
python test_e2e.py
```

## Sample API Payloads

### `POST /api/items` (Report Lost or Found Item)
```json
{
  "report_type": "found",
  "title": "Apple MacBook Pro 14 Silver with Sticker",
  "description": "Found a silver MacBook Pro 14-inch left charging at Workstation 6 inside the NIAT Innovation Lab.",
  "category": "Electronics",
  "vault_secrets": "Blue round NASA sticker on lid bottom-left; login user displays Harshith",
  "location_name": "NIAT Innovation Lab",
  "location_detail": "Workstation 6 Desk",
  "lat": 17.4467,
  "lng": 78.3508,
  "event_time": "2026-12-09T11:30",
  "reporter_name": "Lab Coordinator",
  "reporter_contact": "robotics.lab@campus.edu"
}
```

### `POST /api/matches/<match_id>/verify` (Submit Ownership Answers)
```json
{
  "answers": [
    "A golden retriever dog sitting on a sunny beach",
    "Green MagSafe ring sticker on the back",
    "Hairline crack near the top right corner of the screen protector"
  ]
}
```
