"""End-to-end verification of TraceMind AI 4-Agent Lost & Found Pipeline."""

from app import app


def run_tests():
    client = app.test_client()

    # Reset first for deterministic run
    r_reset = client.post("/api/reset-demo")
    assert r_reset.status_code == 200

    r = client.get("/api/bootstrap")
    assert r.status_code == 200
    data = r.get_json()
    print(f"Seeded items: {data['stats']['total_items']}, Matches: {data['stats']['active_matches']}")
    assert data["stats"]["total_items"] == 8
    assert data["stats"]["active_matches"] >= 3

    for m in data["matches"]:
        print(
            f"  Match {m['id']}: overall={round(m['overall_score']*100)}% "
            f"(img={round(m['image_score']*100)}%, txt={round(m['text_score']*100)}%, "
            f"geo={round(m['geo_score']*100)}%, time={round(m['time_score']*100)}%) "
            f"status={m['status']} proof={bool(m['proof_image_path'])}"
        )
        assert m["proof_image_path"]
        assert m["verification"] and len(m["verification"]["questions"]) == 3
        if m["id"] == "M_L_PHN_03_F_PHN_03":
            assert m["status"] == "VERIFIED", f"Expected pre-verified iPhone pass, got {m['status']}"

    # Test Live Report Preset 0: Lost Wallet -> autonomously matches F_WAL_04
    preset = data["demo_presets"][0]
    zone = next(z for z in data["zones"] if z["name"] == preset["location_name"])
    preset_payload = {**preset, "lat": zone["lat"], "lng": zone["lng"]}
    r2 = client.post("/api/items", json=preset_payload)
    assert r2.status_code == 201, r2.get_json()
    res2 = r2.get_json()
    assert len(res2["matches"]) >= 1
    m_wal = res2["matches"][0]
    print(f"New Lost Wallet autonomously matched -> {m_wal['id']} ({round(m_wal['overall_score']*100)}%)")

    # Test Imposter rejection
    r_imp = client.post(
        f"/api/matches/{m_wal['id']}/verify",
        json={"answers": ["no", "nothing", "black"]},
    )
    ver_imp = r_imp.get_json()["match"]["verification"]["overall_verdict"]
    print(f"Imposter verdict: {ver_imp}")
    assert ver_imp == "REJECTED"

    # Reset & verify True Owner
    client.post(f"/api/matches/{m_wal['id']}/retry-verify")
    r_own = client.post(
        f"/api/matches/{m_wal['id']}/verify",
        json={
            "answers": [
                "Metro transit smart card and 350 rupees cash inside",
                "Gold embossed initials RS on inner flap",
                "Small coffee stain near corner",
            ]
        },
    )
    ver_own = r_own.get_json()["match"]["verification"]
    print(
        f"Owner verdict: {ver_own['overall_verdict']} ({ver_own['confidence']}%) "
        f"Pass: {ver_own['recovery_code']} PIN: {ver_own['pickup_pin']}"
    )
    assert ver_own["overall_verdict"] == "VERIFIED"
    assert ver_own["recovery_code"].startswith("TM-")

    # Test Dual Handoff
    r_han = client.post(f"/api/matches/{m_wal['id']}/handoff", json={"role": "both"})
    assert r_han.get_json()["match"]["status"] == "RECOVERED"
    print("Handoff complete -> status RECOVERED!")

    # Test Live Report Preset 1: Found MacBook -> autonomously matches L_MAC_05
    preset2 = data["demo_presets"][1]
    zone2 = next(z for z in data["zones"] if z["name"] == preset2["location_name"])
    r3 = client.post("/api/items", json={**preset2, "lat": zone2["lat"], "lng": zone2["lng"]})
    assert r3.status_code == 201
    res3 = r3.get_json()
    assert len(res3["matches"]) >= 1
    print(f"New Found MacBook autonomously matched -> {res3['matches'][0]['id']} ({round(res3['matches'][0]['overall_score']*100)}%)")

    # Reset demo cleanly so user starts with fresh showcase state
    client.post("/api/reset-demo")
    print("ALL E2E CHECKS PASSED & DEMO RESET CLEANLY!")


if __name__ == "__main__":
    run_tests()
