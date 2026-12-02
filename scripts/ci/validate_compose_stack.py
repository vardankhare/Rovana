"""
Phase 7C CI Stack Validation Script (Nginx + Next Standalone + Uvicorn + PostgreSQL 16).
Intended for execution inside a Docker-enabled CI runner after bringing up the isolated
`docker-compose.yml` `--profile postgres` stack with test-only `.env.ci` credentials.
Never modifies any live repository SQLite database or external host.
"""

import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

from sqlalchemy import create_engine, text
import websockets

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))


def assert_true(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def http_req(
    url: str,
    *,
    method: str = "GET",
    headers: dict | None = None,
    body_obj: dict | None = None,
    timeout: float = 15.0,
) -> tuple[int, dict[str, str], bytes]:
    hdrs = dict(headers or {})
    data = None
    if body_obj is not None:
        data = json.dumps(body_obj).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def wait_ready(base_url: str, retries: int = 40) -> None:
    for _ in range(retries):
        try:
            st, _, body = http_req(f"{base_url}/api/v1/ready", timeout=3.0)
            if st == 200 and json.loads(body).get("database") == "connected":
                return
        except Exception:
            pass
        time.sleep(1.5)
    raise RuntimeError(f"Service did not become ready at {base_url}/api/v1/ready")


def mint_ci_jwt(pg_url: str, email: str, full_name: str, role: str, jwt_secret: str) -> str:
    os.environ["JWT_SECRET_KEY"] = jwt_secret
    from backend.app.auth_jwt import create_access_token
    import uuid

    eng = create_engine(pg_url, pool_pre_ping=True)
    with eng.begin() as conn:
        row = conn.execute(
            text("SELECT id FROM users WHERE email = :em"), {"em": email.lower()}
        ).fetchone()
        if row:
            uid = row[0]
            conn.execute(
                text("UPDATE users SET role = :r, is_verified = true, is_active = true WHERE id = :id"),
                {"r": role, "id": uid},
            )
        else:
            uid = f"usr_{uuid.uuid4().hex[:12]}"
            conn.execute(
                text(
                    "INSERT INTO users (id, email, full_name, role, is_verified, is_active, created_at) "
                    "VALUES (:id, :em, :fn, :r, true, true, NOW())"
                ),
                {"id": uid, "em": email.lower(), "fn": full_name, "r": role},
            )
    eng.dispose()
    return create_access_token({"sub": uid, "email": email.lower(), "role": role})


async def validate_compose_nginx_stack() -> None:
    base = os.getenv("ROVANA_CI_BASE_URL", "http://127.0.0.1").rstrip("/")
    ws_base = base.replace("https://", "wss://").replace("http://", "ws://")
    pg_url = os.environ["ROVANA_CI_POSTGRES_URL"]
    jwt_secret = os.environ["JWT_SECRET_KEY"]
    compose_project = os.environ["ROVANA_CI_COMPOSE_PROJECT"]
    env_file = os.environ["ROVANA_CI_ENV_FILE"]

    if not any(h in base for h in ("http://127.0.0.1", "http://localhost")):
        raise RuntimeError(f"Refusing non-local CI target base URL: {base}")

    wait_ready(base)

    # 1. Nginx HTTP, security headers, PWA assets & API production gating
    st, hdrs, _ = http_req(f"{base}/")
    assert_true(st == 200, f"Frontend root via Nginx failed: {st}")
    csp = hdrs.get("content-security-policy", "")
    assert_true("'unsafe-eval'" not in csp, f"CSP leaked unsafe-eval: {csp}")
    assert_true(hdrs.get("x-frame-options") == "DENY", "Missing X-Frame-Options")

    st_sw, hdrs_sw, _ = http_req(f"{base}/sw.js")
    assert_true(st_sw == 200 and "no-cache" in hdrs_sw.get("cache-control", ""), "/sw.js cache header failed")

    st_h, _, _ = http_req(f"{base}/api/v1/health")
    st_r, hdrs_r, _ = http_req(f"{base}/api/v1/ready")
    st_docs, _, _ = http_req(f"{base}/docs")
    assert_true(st_h == 200 and st_r == 200, "Health/readiness via Nginx failed")
    assert_true("no-store" in hdrs_r.get("cache-control", ""), "/api/ missing no-store")
    assert_true(st_docs != 200, "/docs should not serve Swagger UI in production mode")

    # 2. OTP delivery fail-closed check (without live SMTP server) & Nginx rate-limit 429 check
    send_statuses = []
    for i in range(6):
        st, _, _ = http_req(
            f"{base}/api/v1/auth/send-code",
            method="POST",
            body_obj={"email": f"ci_rl_{i}@ci.test", "full_name": "CI RL", "verification_type": "login"},
        )
        send_statuses.append(st)
    assert_true(
        send_statuses[0] == 503 and 429 in send_statuses,
        f"OTP fail-closed + Nginx rate limit check expected initial 503 and 429 on burst, got {send_statuses}",
    )

    adm_tok = mint_ci_jwt(pg_url, "ci_admin@example.test", "CI Admin", "admin", jwt_secret)
    drv_tok = mint_ci_jwt(pg_url, "ci_driver@example.test", "CI Driver", "driver", jwt_secret)
    pax_tok = mint_ci_jwt(pg_url, "ci_pax1@example.test", "CI Pax 1", "commuter", jwt_secret)
    pax2_tok = mint_ci_jwt(pg_url, "ci_pax2@example.test", "CI Pax 2", "commuter", jwt_secret)

    # 3. Full API + Nginx WebSocket flow
    st_drv, _, drv_b = http_req(
        f"{base}/api/v1/drivers",
        method="POST",
        headers={"Authorization": f"Bearer {drv_tok}"},
        body_obj={"license_number": "CI-DL-7C01", "license_expiry": "2030-01-01T00:00:00Z", "experience_years": 6, "home_city": "Mumbai"},
    )
    assert_true(st_drv == 201, f"Create driver failed: {st_drv} {drv_b}")
    drv_id = json.loads(drv_b)["id"]
    st_veh, _, veh_b = http_req(
        f"{base}/api/v1/vehicles",
        method="POST",
        headers={"Authorization": f"Bearer {drv_tok}"},
        body_obj={"category": "Sedan", "make_model": "CI Ciaz", "plate_number": "MH01CI7C", "color": "White", "fuel_type": "Petrol", "total_seat_capacity": 5, "passenger_seat_capacity": 2, "luggage_capacity": 4, "wheelchair_accessible": False},
    )
    assert_true(st_veh == 201, f"Create vehicle failed: {st_veh} {veh_b}")
    veh_id = json.loads(veh_b)["id"]

    st_ar1, _, _ = http_req(f"{base}/api/v1/admin/fleet/drivers/{drv_id}/review", method="POST", headers={"Authorization": f"Bearer {adm_tok}"}, body_obj={"decision": "approve", "reason": "CI approve"})
    st_ar2, _, _ = http_req(f"{base}/api/v1/admin/fleet/vehicles/{veh_id}/review", method="POST", headers={"Authorization": f"Bearer {adm_tok}"}, body_obj={"decision": "approve", "reason": "CI approve"})
    assert_true(st_ar1 == 200 and st_ar2 == 200, f"Admin fleet approvals failed: {(st_ar1, st_ar2)}")

    dep_iso = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    st_tr, _, tr_b = http_req(
        f"{base}/api/v1/driver-trips",
        method="POST",
        headers={"Authorization": f"Bearer {drv_tok}"},
        body_obj={"vehicle_id": veh_id, "origin_location_id": "csmt", "destination_location_id": "airport_t2", "waypoint_location_ids": ["dadar"], "scheduled_departure_at": dep_iso, "seat_capacity": 2},
    )
    assert_true(st_tr == 201, f"Publish trip failed: {st_tr} {tr_b}")
    trip_id = json.loads(tr_b)["id"]

    st_r1, _, rr1 = http_req(f"{base}/api/v1/ride-requests", method="POST", headers={"Authorization": f"Bearer {pax_tok}"}, body_obj={"pickup_location_id": "csmt", "drop_location_id": "airport_t2", "departure_at": dep_iso, "time_window_mins": 30, "seat_count": 1})
    st_r2, _, rr2 = http_req(f"{base}/api/v1/ride-requests", method="POST", headers={"Authorization": f"Bearer {pax2_tok}"}, body_obj={"pickup_location_id": "csmt", "drop_location_id": "airport_t2", "departure_at": dep_iso, "time_window_mins": 30, "seat_count": 1})
    assert_true(st_r1 == 201 and st_r2 == 201, f"Ride request creation failed: {(st_r1, st_r2)}")
    st_m1, _, m1 = http_req(f"{base}/api/v1/match-offers/run", method="POST", headers={"Authorization": f"Bearer {pax_tok}"}, body_obj={"request_id": json.loads(rr1)["id"]})
    st_m2, _, m2 = http_req(f"{base}/api/v1/match-offers/run", method="POST", headers={"Authorization": f"Bearer {pax2_tok}"}, body_obj={"request_id": json.loads(rr2)["id"]})
    assert_true(st_m1 == 200 and st_m2 == 200, f"Matching failed: {(st_m1, st_m2)}")

    st_b1, _, bk1_b = http_req(f"{base}/api/v1/match-offers/{json.loads(m1)['offers'][0]['id']}/accept", method="POST", headers={"Authorization": f"Bearer {pax_tok}"})
    st_b2, _, bk2_b = http_req(f"{base}/api/v1/match-offers/{json.loads(m2)['offers'][0]['id']}/accept", method="POST", headers={"Authorization": f"Bearer {pax2_tok}"})
    assert_true(st_b1 == 201 and st_b2 == 201, "Bookings through Nginx failed")
    # Verify cancellation flow for pax2 cleanly before trip starts
    bk2_id = json.loads(bk2_b)["id"]
    st_can, _, _ = http_req(f"{base}/api/v1/bookings/{bk2_id}/cancel", method="POST", headers={"Authorization": f"Bearer {pax2_tok}"}, body_obj={"reason": "CI cancel test"})
    assert_true(st_can == 200, f"Cancel booking failed: {st_can}")

    http_req(f"{base}/api/v1/driver-trips/{trip_id}/start", method="POST", headers={"Authorization": f"Bearer {drv_tok}"})
    http_req(f"{base}/api/v1/trips/{trip_id}/tracking/start", method="POST", headers={"Authorization": f"Bearer {drv_tok}"})

    # Disallowed WS origin through real Nginx
    rejected = False
    try:
        async with websockets.connect(f"{ws_base}/api/v1/trips/{trip_id}/tracking/ws", origin="https://evil.example"):
            pass
    except Exception:
        rejected = True
    assert_true(rejected, "Nginx + FastAPI failed to reject disallowed WS Origin")

    # Permitted WS origin + GPS progress + deviation + recovery + notification check + backend restart resync + trip completion
    async with websockets.connect(f"{ws_base}/api/v1/trips/{trip_id}/tracking/ws", origin="http://localhost") as pax_ws:
        await pax_ws.send(json.dumps({"type": "auth", "token": pax_tok}))
        snap = json.loads(await asyncio.wait_for(pax_ws.recv(), timeout=5.0))
        assert_true(snap["type"] == "tracking.snapshot", "Expected initial WS snapshot through Nginx")

        now_dt = datetime.now(timezone.utc)
        gps_points = [
            (19.0178, 72.8478, -35),  # On route (Dadar)
            (19.0210, 72.8520, -29),  # Deviation step 1
            (19.0240, 72.8535, -23),  # Deviation step 2
            (19.0270, 72.8550, -17),  # Confirmed sustained deviation
            (19.0310, 72.8522, -11),  # Recovery step 1
            (19.0350, 72.8536, -5),   # Recovered on planned route
        ]
        seen_types = set()
        for lat, lon, offset_s in gps_points:
            time.sleep(2.15)  # Honor backend 2s anti-flood cooldown cleanly
            st_gps, _, body_gps = http_req(
                f"{base}/api/v1/trips/{trip_id}/tracking/location",
                method="POST",
                headers={"Authorization": f"Bearer {drv_tok}"},
                body_obj={"latitude": lat, "longitude": lon, "accuracy_m": 10.0, "speed_mps": 11.0, "recorded_at": (now_dt + timedelta(seconds=offset_s)).isoformat()},
            )
            assert_true(st_gps == 200, f"GPS location ingest via Nginx failed ({st_gps}): {body_gps}")
            # Drain all immediate WS broadcasts emitted for this update
            while True:
                try:
                    msg = json.loads(await asyncio.wait_for(pax_ws.recv(), timeout=0.6))
                    seen_types.add(msg.get("type"))
                    if msg.get("route_progress"):
                        assert_true(msg["route_progress"]["completion_pct"] >= 0, "Invalid completion_pct")
                except asyncio.TimeoutError:
                    break
        assert_true(
            "tracking.route_deviation" in seen_types and "tracking.route_recovered" in seen_types,
            f"Expected deviation & recovery WS events via Nginx, saw {seen_types}",
        )

    # Confirm passenger received notifications via Nginx REST endpoint
    st_notif, _, notif_b = http_req(f"{base}/api/v1/notifications", headers={"Authorization": f"Bearer {pax_tok}"})
    assert_true(st_notif == 200 and len(json.loads(notif_b)) >= 1, "Notifications missing via Nginx REST")

    # Restart backend container & re-verify WS recovery through Nginx + PostgreSQL state persistence
    subprocess.run(
        ["docker", "compose", "--project-name", compose_project, "--env-file", env_file, "restart", "backend"],
        check=True,
        timeout=60,
    )
    wait_ready(base)

    async with websockets.connect(f"{ws_base}/api/v1/trips/{trip_id}/tracking/ws", origin="http://localhost") as pax_ws2:
        await pax_ws2.send(json.dumps({"type": "auth", "token": pax_tok}))
        resync = json.loads(await asyncio.wait_for(pax_ws2.recv(), timeout=5.0))
        assert_true(resync["route_progress"]["completion_pct"] > 0, "PostgreSQL + WS resync lost progress after backend restart")
        http_req(f"{base}/api/v1/driver-trips/{trip_id}/complete", method="POST", headers={"Authorization": f"Bearer {drv_tok}"})
        term = None
        for _ in range(5):
            cand = json.loads(await asyncio.wait_for(pax_ws2.recv(), timeout=5.0))
            if cand.get("type") == "tracking.terminated":
                term = cand
                break
        assert_true(term is not None, "Expected tracking.terminated event via Nginx")

    print("[CI STACK PASS] Full Nginx + Next Standalone + Uvicorn + PostgreSQL + WebSocket E2E verified.")


if __name__ == "__main__":
    asyncio.run(validate_compose_nginx_stack())
