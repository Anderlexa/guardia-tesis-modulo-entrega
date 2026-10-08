"""Integration test for the semantic evaluation API."""
import sys
import json
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8100"


def api_post(path, data, params=""):
    url = f"{BASE}{path}{params}"
    body = json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    res = urllib.request.urlopen(req)
    return json.loads(res.read())


def api_get(path):
    res = urllib.request.urlopen(f"{BASE}{path}")
    return json.loads(res.read())


def main():
    print("=" * 60)
    print("INTEGRATION TEST — Semantic Evaluation API")
    print("=" * 60)

    # 1. Login
    print("\n[1] Login G01E01...")
    login = api_post("/api/eval/login", {"group_number": 1, "evaluator_position": 1})
    eid = login["evaluator_id"]
    print(f"    OK: {login['evaluator_code']} | assigned={login['total_assigned']} | completed={login['completed']}")

    # 2. Get next pending
    print("\n[2] Get next pending...")
    nxt = api_get(f"/api/eval/next/{eid}")
    order = nxt["next_order"]
    print(f"    Next order: {order}")

    # 3. Get assignment data
    print(f"\n[3] Get assignment #{order}...")
    assign = api_get(f"/api/eval/assignment/{eid}/{order}")
    print(f"    Video: {assign['video_filename']}")
    print(f"    Lote: {assign['lot_number']} | Provider: {assign['model_provider']} | N={assign['n_frames']}")
    print(f"    Clase IA: {assign['categoria_normalizada']}")
    nd = assign["narrative_during"] or "(none)"
    print(f"    During: {nd[:70]}...")
    print(f"    Evidences: {len(assign['evidences'])}")
    print(f"    Locked: {assign['is_locked']}")

    # 4. Submit rating
    print(f"\n[4] Submit rating=4 for assignment_id={assign['assignment_id']}...")
    result = api_post("/api/eval/rate", {"assignment_id": assign["assignment_id"], "rating": 4}, f"?evaluator_id={eid}")
    print(f"    Result: {result['message']} | next_order={result['next_assignment_order']}")

    # 5. Verify lock
    print(f"\n[5] Verify lock on assignment #{order}...")
    verify = api_get(f"/api/eval/assignment/{eid}/{order}")
    print(f"    is_locked={verify['is_locked']} | is_rated={verify['is_rated']} | rating={verify['current_rating']}")
    assert verify["is_locked"], "FAIL: should be locked!"
    assert verify["current_rating"] == 4, "FAIL: rating mismatch!"

    # 6. Try re-rating (should fail with 409)
    print(f"\n[6] Try re-rating (should be blocked)...")
    try:
        api_post("/api/eval/rate", {"assignment_id": assign["assignment_id"], "rating": 2}, f"?evaluator_id={eid}")
        print("    FAIL: re-rating was allowed!")
        sys.exit(1)
    except urllib.error.HTTPError as e:
        print(f"    BLOCKED correctly: HTTP {e.code}")

    # 7. Check progress
    print(f"\n[7] Check progress...")
    prog = api_get(f"/api/eval/progress/{eid}")
    print(f"    {prog['completed']}/{prog['total_assigned']} completed | pending={prog['pending']}")
    print(f"    Next order: {prog['current_order']} | is_complete={prog['is_complete']}")

    # 8. Test different evaluator (G08E03)
    print(f"\n[8] Login G08E03 (different evaluator)...")
    login2 = api_post("/api/eval/login", {"group_number": 8, "evaluator_position": 3})
    print(f"    OK: {login2['evaluator_code']} | assigned={login2['total_assigned']}")

    # 9. HTML pages serve
    print(f"\n[9] Checking HTML pages serve...")
    res = urllib.request.urlopen(f"{BASE}/")
    assert res.status == 200, "Index page failed"
    print("    / -> 200 OK")
    res = urllib.request.urlopen(f"{BASE}/evaluar")
    assert res.status == 200, "Evaluation page failed"
    print("    /evaluar -> 200 OK")

    print("\n" + "=" * 60)
    print("ALL TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    main()
