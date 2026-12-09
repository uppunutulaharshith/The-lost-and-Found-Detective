"""Semantic NLP, Entity Extraction, Matching & Ownership Interrogation Engine."""

import math
import re
from collections import Counter

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "is", "was", "were", "are", "be", "been", "my", "i",
    "it", "this", "that", "near", "around", "inside", "outside", "lost",
    "found", "item", "missing", "someone", "please", "has", "have", "had",
}

SYNONYM_GROUPS = [
    {"headphones", "headset", "earphones", "cans", "overear", "xm5", "wh1000xm5"},
    {"earbuds", "airpods", "tws", "pods", "bud"},
    {"backpack", "bag", "rucksack", "knapsack", "daypack", "schoolbag"},
    {"wallet", "billfold", "purse", "cardholder", "pouch"},
    {"laptop", "macbook", "notebook", "ultrabook", "computer", "pc"},
    {"phone", "smartphone", "iphone", "mobile", "android", "handset", "galaxy", "pixel"},
    {"keys", "keychain", "keyring", "fob", "key"},
    {"watch", "smartwatch", "timepiece", "applewatch"},
    {"bottle", "flask", "tumbler", "hydroflask", "thermos"},
    {"glasses", "sunglasses", "eyewear", "spectacles", "shades"},
    {"charger", "adapter", "cable", "powerbank", "cord"},
    {"id", "badge", "card", "license", "passport", "pass"},
    {"dog", "puppy", "retriever", "golden", "pet"},
    {"scratch", "scratched", "scuff", "scuffed", "scrape", "nick"},
    {"crack", "cracked", "shattered", "chipped", "broken"},
    {"sticker", "decal", "label", "patch", "emblem", "logo"},
    {"cash", "money", "notes", "rupees", "inr", "dollars", "currency"},
]

SYNONYM_CANON = {}
for idx, grp in enumerate(SYNONYM_GROUPS):
    canon = sorted(grp)[0]
    for w in grp:
        SYNONYM_CANON[w] = canon

BRANDS = {
    "apple", "sony", "samsung", "dell", "hp", "lenovo", "asus", "bose", "jbl",
    "herschel", "nike", "adidas", "puma", "fossil", "casio", "rayban", "hydro",
    "stanley", "logitech", "kindle", "nintendo", "canon", "nikon", "anker",
    "oneplus", "xiaomi", "google", "pixel", "garmin", "timex", "jansport",
    "samsonite", "coach", "gucci", "tissot", "seiko", "beats", "sennheiser",
}

COLORS = {
    "black", "matte", "charcoal", "gray", "grey", "silver", "white", "navy",
    "blue", "cyan", "red", "crimson", "orange", "coral", "yellow", "amber",
    "gold", "green", "olive", "emerald", "brown", "tan", "beige", "leather",
    "purple", "violet", "pink", "rose", "transparent", "clear",
}

MARKERS = {
    "sticker", "decal", "scratch", "scratched", "scuff", "crack", "cracked",
    "dent", "dented", "keychain", "carabiner", "tag", "lanyard", "charm",
    "engraved", "initials", "monogram", "patch", "pin", "case", "cover",
    "wallpaper", "lockscreen", "zipper", "strap", "buckle", "broken", "ripped",
    "torn", "stain", "cash", "card", "cards", "id", "metro", "usb",
}

CATEGORY_KEYWORDS = {
    "Electronics": {
        "laptop", "macbook", "phone", "iphone", "smartphone", "headphones",
        "earbuds", "airpods", "tablet", "ipad", "charger", "powerbank",
        "camera", "kindle", "watch", "smartwatch", "mouse", "keyboard", "xm5",
    },
    "Bags & Wallets": {
        "backpack", "bag", "rucksack", "wallet", "purse", "cardholder",
        "tote", "duffel", "pouch", "handbag", "briefcase", "luggage", "sling",
    },
    "Keys & Cards": {
        "key", "keys", "keychain", "fob", "card", "id", "badge", "passport",
        "license", "metro", "pass", "lanyard",
    },
    "Accessories": {
        "glasses", "sunglasses", "bottle", "flask", "umbrella", "ring",
        "bracelet", "hat", "cap", "jacket", "hoodie", "scarf",
    },
    "Documents": {
        "notebook", "folder", "document", "book", "textbook", "file", "binder",
        "certificate", "diary", "journal",
    },
}


def tokenize(text: str) -> list[str]:
    cleaned = re.sub(r"[^a-z0-9]+", " ", (text or "").lower())
    tokens = [t for t in cleaned.split() if t and t not in STOPWORDS]
    return tokens


def canonicalize(tokens: list[str]) -> list[str]:
    return [SYNONYM_CANON.get(t, t) for t in tokens]


def infer_category(title: str, description: str) -> str:
    tokens = set(canonicalize(tokenize(f"{title} {description}")))
    raw_tokens = set(tokenize(f"{title} {description}"))
    all_toks = tokens | raw_tokens
    best_cat = "Other"
    best_hits = 0
    for cat, kws in CATEGORY_KEYWORDS.items():
        hits = len(all_toks & kws)
        if hits > best_hits:
            best_hits = hits
            best_cat = cat
    return best_cat


def extract_entities(title: str, description: str, extra: str = "") -> dict:
    full = f"{title} {description} {extra}"
    raw_tokens = tokenize(full)
    canon_tokens = canonicalize(raw_tokens)
    token_set = set(raw_tokens) | set(canon_tokens)

    brands = sorted(token_set & BRANDS)
    colors = sorted(token_set & COLORS)
    markers = sorted(token_set & MARKERS)
    numbers = re.findall(r"\b\d{2,6}\b", full)
    model_codes = re.findall(r"\b[a-z]{1,4}[- ]?\d{2,4}[a-z0-9]*\b", full.lower())

    return {
        "brands": brands,
        "colors": colors,
        "markers": markers,
        "numbers": numbers[:5],
        "model_codes": list(dict.fromkeys(model_codes))[:5],
        "keywords": list(dict.fromkeys(canon_tokens))[:16],
    }


def _char_bigrams(s: str) -> Counter:
    s = re.sub(r"[^a-z0-9]", "", s.lower())
    if len(s) < 2:
        return Counter([s]) if s else Counter()
    return Counter(s[i : i + 2] for i in range(len(s) - 1))


def _fuzzy_token_sim(a: str, b: str) -> float:
    if a == b:
        return 1.0
    ba, bb = _char_bigrams(a), _char_bigrams(b)
    if not ba or not bb:
        return 0.0
    inter = sum((ba & bb).values())
    union = sum((ba | bb).values())
    return inter / max(union, 1)


def compare_descriptions(item_a: dict, item_b: dict) -> dict:
    """Compute semantic, entity, category, and fuzzy similarity between two items."""
    text_a = f"{item_a.get('title', '')} {item_a.get('description', '')}"
    text_b = f"{item_b.get('title', '')} {item_b.get('description', '')}"

    tok_a = canonicalize(tokenize(text_a))
    tok_b = canonicalize(tokenize(text_b))

    set_a, set_b = set(tok_a), set(tok_b)
    if not set_a or not set_b:
        return {"score": 0.0, "matched_terms": [], "brand_conflict": False, "note": "Insufficient text."}

    # Cosine similarity over normalized term frequencies
    ca, cb = Counter(tok_a), Counter(tok_b)
    common = set_a & set_b
    dot = sum(ca[w] * cb[w] for w in common)
    mag_a = math.sqrt(sum(v * v for v in ca.values()))
    mag_b = math.sqrt(sum(v * v for v in cb.values()))
    cosine = dot / max(mag_a * mag_b, 1e-6)

    # Fuzzy soft-match for model names / near-spellings
    soft_hits = 0.0
    for wa in set_a:
        best = max((_fuzzy_token_sim(wa, wb) for wb in set_b), default=0.0)
        if best >= 0.72:
            soft_hits += best
    soft_sim = soft_hits / max(min(len(set_a), len(set_b)), 1)

    ent_a = extract_entities(item_a.get("title", ""), item_a.get("description", ""))
    ent_b = extract_entities(item_b.get("title", ""), item_b.get("description", ""))

    brands_a, brands_b = set(ent_a["brands"]), set(ent_b["brands"])
    brand_bonus = 0.0
    brand_conflict = False
    if brands_a and brands_b:
        if brands_a & brands_b:
            brand_bonus = 0.22
        else:
            brand_conflict = True
            brand_bonus = -0.30

    colors_a, colors_b = set(ent_a["colors"]), set(ent_b["colors"])
    color_bonus = 0.0
    if colors_a and colors_b:
        if colors_a & colors_b:
            color_bonus = 0.12
        else:
            color_bonus = -0.10

    cat_a = item_a.get("category", "Other")
    cat_b = item_b.get("category", "Other")
    cat_factor = 1.0
    if cat_a != "Other" and cat_b != "Other" and cat_a != cat_b:
        cat_factor = 0.45

    raw_score = (0.50 * cosine + 0.35 * min(1.0, soft_sim) + 0.15 * (len(common) / max(min(len(set_a), len(set_b)), 1)))
    adjusted = max(0.0, min(1.0, (raw_score + brand_bonus + color_bonus) * cat_factor))

    notes = []
    if common:
        notes.append(f"Shared concepts: {', '.join(sorted(common)[:6])}")
    if brands_a & brands_b:
        notes.append(f"Brand match ({', '.join(sorted(brands_a & brands_b)).title()})")
    if brand_conflict:
        notes.append(f"Brand conflict ({', '.join(brands_a)} vs {', '.join(brands_b)})")
    if cat_factor < 1.0:
        notes.append(f"Category mismatch ({cat_a} vs {cat_b})")

    return {
        "score": round(adjusted, 4),
        "matched_terms": sorted(common)[:10],
        "brand_conflict": brand_conflict,
        "category_match": cat_factor == 1.0,
        "note": "; ".join(notes) if notes else "Lexical comparison completed.",
    }


def _has(low: str, *pats: str) -> bool:
    """Word-boundary-prefix match so 'tag' no longer hits 'vintage' or 'pin' hits 'pink'."""
    return any(re.search(rf"\b(?:{p})", low) for p in pats)


def _build_question_for_clause(clause: str, idx: int) -> dict:
    low = clause.lower()
    tokens = tokenize(clause)
    canon = canonicalize(tokens)
    clues = list(dict.fromkeys([t for t in tokens + canon if len(t) >= 2]))

    if _has(low, "wallpaper", r"lock ?screen", "background", r"home ?screen"):
        q = "What image, photo, or theme appears on the lockscreen/wallpaper?"
        clue_type = "digital_screen"
    elif _has(low, "sticker", "decal", "patch", "emblem"):
        q = "Are there any stickers, decals, or patches on the item? If yes, describe what they depict and where they are."
        clue_type = "surface_marker"
    elif _has(low, "engrav", "initial", "monogram", "signature", "written", r"name\b"):
        q = "Are there any initials, name, or custom engraving on the item? What exactly does it say?"
        clue_type = "personal_marking"
    elif _has(low, "scratch", r"dent(?:ed)?\b", "crack", "scuff", "chip", "damage", "torn"):
        q = "Does the item have any specific wear, scratch, crack, or mark, and roughly where is it located?"
        clue_type = "physical_wear"
    elif _has(low, "keychain", "carabiner", "charm", "lanyard", r"tag\b", "strap"):
        q = "Is anything attached to it (such as a keychain, tag, charm, or strap)? Describe its color or style."
        clue_type = "attachment"
    elif _has(low, "inside", "pocket", "compartment", "cash", "rupee", "dollar", "card", "contents"):
        q = "What specific items, cards, or approximate cash amount were inside the compartments/pockets?"
        clue_type = "hidden_contents"
    elif _has(low, r"case\b", "cover", "sleeve", "pouch", "zipper"):
        q = "Describe the protective case, cover, or distinctive zipper/closure detail on the item."
        clue_type = "casing_detail"
    elif _has(low, r"pin\b", "passcode", "serial", "imei", "last 4", "number"):
        q = "Can you provide any identifying number, partial serial/code, or passcode hint linked to the item?"
        clue_type = "identifier"
    else:
        q = f"Can you share a specific distinguishing detail about the item's hidden or interior features (Clue #{idx+1})?"
        clue_type = "distinguishing_feature"

    return {
        "id": f"q_{idx+1}",
        "question": q,
        "clue_type": clue_type,
        "expected_clues": clues[:12],
        "raw_reference": clause.strip(),
    }


def generate_verification_questions(found_item: dict, lost_item: dict | None = None) -> list[dict]:
    """Generate 3 non-leading ownership verification questions from Found item Vault secrets & forensics."""
    vault = (found_item.get("vault_secrets") or "").strip()
    if vault == "[PROTECTED BY DETECTIVE VAULT]":
        vault = ""

    clauses = [c.strip() for c in re.split(r"[;\n]+|(?:\.\s+)", vault) if len(c.strip()) > 3]
    if len(clauses) == 1 and "," in clauses[0]:  # vault typed with commas
        clauses = [c.strip() for c in clauses[0].split(",") if len(c.strip()) > 3]

    questions = []
    seen_types = set()

    for clause in clauses:
        q_obj = _build_question_for_clause(clause, len(questions))
        if q_obj["clue_type"] in seen_types and len(questions) < 2:
            # Make question distinct if same clue type repeats
            q_obj["question"] = (
                f"Besides that, what other specific detail ({q_obj['clue_type'].replace('_', ' ')}) "
                f"can you recall about the item?"
            )
        seen_types.add(q_obj["clue_type"])
        questions.append(q_obj)
        if len(questions) >= 3:
            break

    # Supplement up to 3 questions using forensic CV colors & description attributes
    if len(questions) < 3:
        feats = found_item.get("extracted_features") or {}
        colors = [c["name"].lower() for c in feats.get("dominant_colors", [])[:2]]
        ent = extract_entities(found_item.get("title", ""), found_item.get("description", ""))
        if colors and "color_tone" not in seen_types:
            seen_types.add("color_tone")
            color_tokens = []
            for cn in colors:
                color_tokens.extend(cn.split())
            questions.append(
                {
                    "id": f"q_{len(questions)+1}",
                    "question": "What are the primary and secondary colors/finishes visible on the item?",
                    "clue_type": "color_tone",
                    "public": True,
                    "expected_clues": list(dict.fromkeys(color_tokens + ent.get("colors", [])))[:8],
                    "raw_reference": f"Visual palette: {', '.join(colors)}",
                }
            )

    if len(questions) < 3:
        ent = extract_entities(found_item.get("title", ""), found_item.get("description", ""))
        brand_clues = ent.get("brands", []) + ent.get("model_codes", []) + ent.get("keywords", [])[:4]
        if brand_clues and "model_brand" not in seen_types:
            seen_types.add("model_brand")
            questions.append(
                {
                    "id": f"q_{len(questions)+1}",
                    "question": "What exact brand, model, or material is the item made of?",
                    "clue_type": "model_brand",
                    "public": True,
                    "expected_clues": list(dict.fromkeys(brand_clues))[:8],
                    "raw_reference": found_item.get("title", ""),
                }
            )

    if len(questions) < 3:
        loc_toks = tokenize(found_item.get("location_name", "") + " " + found_item.get("location_detail", ""))
        questions.append(
            {
                "id": f"q_{len(questions)+1}",
                "question": "Roughly which specific area or spot did you last have it before losing it?",
                "clue_type": "last_location",
                "public": True,
                "expected_clues": loc_toks[:8] or ["campus"],
                "raw_reference": found_item.get("location_name", ""),
            }
        )

    return questions[:3]


def evaluate_verification_answers(questions: list[dict], answers: list[str]) -> dict:
    """Grade claimant responses against hidden expected clues using semantic + fuzzy matching."""
    breakdown = []
    total_score = 0.0

    for idx, q in enumerate(questions):
        ans = (answers[idx] if idx < len(answers) else "").strip()
        expected = q.get("expected_clues", [])
        ans_low = ans.lower()
        ans_tokens = tokenize(ans)
        ans_canon = canonicalize(ans_tokens)
        ans_all = set(ans_tokens) | set(ans_canon)

        negative_claims = {"none", "nothing", "no", "nope", "nil", "blank", "idk", "dont know", "don't know"}
        if not ans or ans_low in negative_claims:
            q_score = 0.0
            matched = []
            note = "Claimant provided no matching detail or denied presence of the feature."
        else:
            matched = []
            exp_canon = set(canonicalize(expected)) | set(expected)
            for exp_tok in exp_canon:
                if exp_tok in ans_all:
                    matched.append(exp_tok)
                else:
                    # Fuzzy match (e.g. 'pikacu' vs 'pikachu', '240' vs '250')
                    for at in ans_all:
                        if exp_tok.isdigit() and at.isdigit():
                            try:
                                if abs(int(exp_tok) - int(at)) <= max(20, int(exp_tok) * 0.15):
                                    matched.append(f"~{exp_tok}")
                                    break
                            except ValueError:
                                pass
                        elif len(exp_tok) >= 4 and _fuzzy_token_sim(exp_tok, at) >= 0.72:
                            matched.append(exp_tok)
                            break

            unique_matched = list(dict.fromkeys(matched))
            # Need 2+ strong clue hits (or half of short expected list) for full score
            target_hits = max(1, min(3, math.ceil(len(expected) * 0.45)))
            q_score = min(100.0, round((len(unique_matched) / target_hits) * 100.0, 1))
            if q.get("clue_type") in ("physical_wear", "surface_marker", "attachment") and \
               re.search(r"\b(no|not|without|never|none|nothing)\b|n't", ans_low):
                q_score = round(q_score * 0.25, 1)  # "no scratches" must not match clue "scratch"
            note = (
                f"Matched {len(unique_matched)} hidden clue token(s): {', '.join(unique_matched)}."
                if unique_matched
                else "Answer did not align with protected Detective Vault evidence."
            )

        total_score += q_score
        breakdown.append(
            {
                "question_id": q.get("id"),
                "question": q.get("question"),
                "answer": ans,
                "score": q_score,
                "matched_clues": matched,
                "note": note,
            }
        )

    confidence = round(total_score / max(len(questions), 1), 1)
    if confidence >= 72.0:
        verdict = "VERIFIED"
        reasoning = (
            f"Ownership confidence {confidence}% exceeds the 72% threshold. "
            "Claimant accurately recalled protected physical and contextual clues unknown to the public."
        )
    elif confidence >= 45.0:
        verdict = "NEEDS_MORE_INFO"
        reasoning = (
            f"Partial match ({confidence}%). Some details align, but additional specificity is required "
            "before releasing the Digital Recovery Pass."
        )
    else:
        verdict = "REJECTED"
        reasoning = (
            f"Low ownership confidence ({confidence}%). Responses contradicted or missed hidden Detective Vault "
            "clues. Item remains secured against false claims."
        )

    vault_hits = sum(
        1 for q, b in zip(questions, breakdown) if not q.get("public") and b["score"] >= 70
    )
    if verdict == "VERIFIED" and vault_hits == 0:
        verdict = "NEEDS_MORE_INFO"
        reasoning = (
            "Answers matched only publicly visible details. At least one sealed-vault clue "
            "must be recalled correctly; please contact the Security Desk for manual review."
        )

    return {
        "vault_hits": vault_hits,
        "confidence": confidence,
        "overall_verdict": verdict,
        "reasoning": reasoning,
        "score_breakdown": breakdown,
    }
