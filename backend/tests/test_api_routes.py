"""End-to-end Phase 4 FastAPI router tests covering auth, RBAC, all 3 inputs, alerts, analytics, and admin."""

from __future__ import annotations

from datetime import timedelta
import json
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from backend.app.config import get_settings
from backend.app.database import build_engine, get_db
from backend.app.main import create_app
from backend.app.security import create_access_token


def _make_client(tmp_path) -> tuple[TestClient, Any]:
    db_file = tmp_path / "phase4_api.db"
    test_engine = build_engine(f"sqlite:///{db_file.as_posix()}")
    TestingSession = sessionmaker(
        bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    app = create_app(engine_override=test_engine, session_factory=TestingSession)

    def _override_get_db():
        with TestingSession() as db:
            yield db

    app.dependency_overrides[get_db] = _override_get_db
    return TestClient(app), TestingSession


def _auth_header(client: TestClient, username: str, password: str) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_auth_rbac_and_hidden_domain_guards(tmp_path) -> None:
    settings = get_settings()
    client, _S = _make_client(tmp_path)

    with client:
        # Unauthenticated access blocked across protected endpoints
        assert client.get("/api/v1/alerts").status_code == 401
        assert client.get("/api/v1/events").status_code == 401
        assert client.get("/api/v1/analytics/overview").status_code == 401
        assert client.post("/api/v1/score/manual", json={"fraud_domain": "card", "payload": {}}).status_code == 401

        # Bad password rejected
        bad_login = client.post(
            "/api/v1/auth/login",
            json={"username": settings.demo_admin_username, "password": "wrong-password"},
        )
        assert bad_login.status_code == 401

        admin_hdr = _auth_header(client, settings.demo_admin_username, settings.demo_admin_password)
        analyst_hdr = _auth_header(client, settings.demo_analyst_username, settings.demo_analyst_password)

        me = client.get("/api/v1/auth/me", headers=analyst_hdr)
        assert me.status_code == 200
        assert me.json()["role"] == "analyst"

        # Analysts cannot create users, edit settings, list users, or view audit logs
        reg_forbidden = client.post(
            "/api/v1/auth/register",
            headers=analyst_hdr,
            json={
                "username": "new_analyst",
                "email": "new@fraudshield.local",
                "full_name": "New Analyst",
                "password": "StrongPassword!123",
                "role": "analyst",
            },
        )
        assert reg_forbidden.status_code == 403
        assert client.get("/api/v1/users", headers=analyst_hdr).status_code == 403
        assert client.get("/api/v1/audit-logs", headers=analyst_hdr).status_code == 403
        assert (
            client.put(
                "/api/v1/settings/thresholds/card",
                headers=analyst_hdr,
                json={"review_threshold": 0.5, "block_threshold": 0.8, "rule_weight": 0.0},
            ).status_code
            == 403
        )

        # Admin creates a new analyst and conflict check rejects duplicates
        created = client.post(
            "/api/v1/auth/register",
            headers=admin_hdr,
            json={
                "username": "junior_analyst",
                "email": "junior@fraudshield.local",
                "full_name": "Junior Analyst",
                "password": "StrongPassword!123",
                "role": "analyst",
            },
        )
        assert created.status_code == 201
        dup = client.post(
            "/api/v1/auth/register",
            headers=admin_hdr,
            json={
                "username": "junior_analyst",
                "email": "junior@fraudshield.local",
                "full_name": "Junior Analyst",
                "password": "StrongPassword!123",
                "role": "analyst",
            },
        )
        assert dup.status_code == 409

        # Hidden domains rejected on scoring routes and omitted from /domains
        domains_res = client.get("/api/v1/domains")
        domain_ids = {d["domain_id"] for d in domains_res.json()["domains"]}
        assert domain_ids == {"card", "bank_transfer", "account_takeover"}

        for hidden in ("ecommerce", "custom"):
            r = client.post(
                "/api/v1/score/manual",
                headers=analyst_hdr,
                json={"fraud_domain": hidden, "payload": {"amount": 100}},
            )
            assert r.status_code == 400


def test_all_three_scoring_inputs_and_csv_security(tmp_path) -> None:
    settings = get_settings()
    client, _S = _make_client(tmp_path)

    with client:
        analyst_hdr = _auth_header(client, settings.demo_analyst_username, settings.demo_analyst_password)

        # 1A. Manual scoring - Card (main product, SHAP top 3)
        card_res = client.post(
            "/api/v1/score/manual",
            headers=analyst_hdr,
            json={
                "fraud_domain": "card",
                "payload": {
                    "cc_num": "4532015112830366",
                    "trans_date_trans_time": "2026-12-30T02:14:00Z",
                    "amt": 1240.5,
                    "category": "shopping_net",
                    "city": "Chicago",
                    "state": "IL",
                    "lat": 41.88,
                    "long": -87.63,
                    "merch_lat": 25.76,
                    "merch_long": -80.19,
                    "customer_age": 31,
                },
            },
        )
        assert card_res.status_code == 201, card_res.text
        card_evt = card_res.json()
        assert card_evt["entity_masked"] == "****-****-****-0366"
        assert "cc_num" not in card_evt["raw_attributes_json"]
        assert 1 <= len(card_evt["top_reasons_json"]) <= 3
        assert all("SHAP" in r["detail"] for r in card_evt["top_reasons_json"])

        # 1B. Manual scoring - Bank Transfer (experimental)
        bt_res = client.post(
            "/api/v1/score/manual",
            headers=analyst_hdr,
            json={
                "fraud_domain": "bank_transfer",
                "payload": {
                    "origin_account": "C1231006815",
                    "event_time": "2026-12-30T14:20:00Z",
                    "amount": 181000.0,
                    "transfer_type": "TRANSFER",
                    "oldbalance_org": 181000.0,
                    "dest_account": "C1666544295",
                    "oldbalance_dest": 0.0,
                },
            },
        )
        assert bt_res.status_code == 201, bt_res.text
        assert bt_res.json()["risk_level"] == "Block"
        assert all("SHAP" in r["detail"] for r in bt_res.json()["top_reasons_json"])

        # 1C. Manual scoring - Account Takeover (rules-only, no ML)
        ato_res = client.post(
            "/api/v1/score/manual",
            headers=analyst_hdr,
            json={
                "fraud_domain": "account_takeover",
                "payload": {
                    "user_id": "analyst@fintech.io",
                    "timestamp": "2026-12-30T03:00:00Z",
                    "country": "Germany",
                    "device_type": "Desktop",
                    "operating_system": "Linux",
                    "browser": "Firefox",
                    "login_success": 0,
                    "failed_attempts": 6,
                    "vpn_used": 1,
                    "new_device": 1,
                },
            },
        )
        assert ato_res.status_code == 201, ato_res.text
        ato_evt = ato_res.json()
        assert ato_evt["ml_probability"] == 0.0
        assert ato_evt["model_version"] == "rules-account_takeover-v1.0.0"
        assert ato_evt["risk_level"] == "Block"
        assert ato_evt["entity_masked"] == "an***@fintech.io"

        # Invalid amount returns 422
        invalid_manual = client.post(
            "/api/v1/score/manual",
            headers=analyst_hdr,
            json={"fraud_domain": "card", "payload": {"cc_num": "4532015112830366", "amt": -50}},
        )
        assert invalid_manual.status_code == 422

        # 2A. CSV upload rejects missing required columns clearly
        bad_cols = client.post(
            "/api/v1/score/upload",
            headers=analyst_hdr,
            data={"fraud_domain": "card"},
            files={"file": ("missing.csv", b"foo,bar\n1,2\n", "text/csv")},
        )
        assert bad_cols.status_code == 422
        assert bad_cols.json()["detail"]["missing_columns"]

        # 2B. CSV upload with custom column mapping, 1 bad row, & formula-injection defense
        csv_body = (
            "card_col,ts_col,val_col,cat_col,city\n"
            "4111111111119999,2026-12-30T10:00:00Z,55.0,grocery_pos,=cmd|calc\n"
            "4111111111119999,2026-12-30T10:15:00Z,1250.0,shopping_net,Miami\n"
            "4111111111119999,2026-12-30T10:30:00Z,-12.0,shopping_net,Boston\n"
        ).encode("utf-8")
        mapping = json.dumps(
            {
                "cc_num": "card_col",
                "trans_date_trans_time": "ts_col",
                "amt": "val_col",
                "category": "cat_col",
            }
        )
        up_res = client.post(
            "/api/v1/score/upload",
            headers=analyst_hdr,
            data={"fraud_domain": "card", "column_mapping": mapping},
            files={"file": ("mapped_cards.csv", csv_body, "text/csv")},
        )
        assert up_res.status_code == 201, up_res.text
        up_data = up_res.json()
        assert up_data["batch"]["total_rows"] == 3
        assert up_data["batch"]["processed_rows"] == 2
        assert up_data["batch"]["error_rows"] == 1
        assert up_data["batch"]["errors_json"][0]["row"] == 3
        assert up_data["events_preview"][1]["engineered_features_json"]["tx_count_1h"] == 1.0

        dl_res = client.get(up_data["download_url"], headers=analyst_hdr)
        assert dl_res.status_code == 200
        assert "****-****-****-9999" in dl_res.text
        assert "4111111111119999" not in dl_res.text
        assert "'=cmd|calc" in dl_res.text

        # 3. Live feed replay endpoint + wrap behavior
        info_res = client.get("/api/v1/live-feed/replay-info", headers=analyst_hdr)
        assert info_res.status_code == 200
        info_map = {d["fraud_domain"]: d for d in info_res.json()["domains"]}
        assert info_map["card"]["replay_available"] is True
        total_card_replay = info_map["card"]["total_rows"]

        tick1 = client.post(
            "/api/v1/live-feed/tick",
            headers=analyst_hdr,
            json={"fraud_domain": "card", "batch_size": 3, "offset": 0},
        )
        assert tick1.status_code == 201, tick1.text
        assert len(tick1.json()["events"]) == 3
        assert tick1.json()["next_offset"] == 3
        assert tick1.json()["wrapped"] is False

        tick_wrap = client.post(
            "/api/v1/live-feed/tick",
            headers=analyst_hdr,
            json={"fraud_domain": "card", "batch_size": 4, "offset": total_card_replay - 2},
        )
        assert tick_wrap.status_code == 201
        assert len(tick_wrap.json()["events"]) == 4
        assert tick_wrap.json()["next_offset"] == 2
        assert tick_wrap.json()["wrapped"] is True


def test_alerts_history_analytics_models_and_admin_workflow(tmp_path) -> None:
    settings = get_settings()
    client, _S = _make_client(tmp_path)

    with client:
        admin_hdr = _auth_header(client, settings.demo_admin_username, settings.demo_admin_password)
        analyst_hdr = _auth_header(client, settings.demo_analyst_username, settings.demo_analyst_password)

        # Seed multiple domain events via manual & ATO rules
        ato = client.post(
            "/api/v1/score/manual",
            headers=analyst_hdr,
            json={
                "fraud_domain": "account_takeover",
                "payload": {
                    "user_id": "victim.user@corp.io",
                    "timestamp": "2026-12-30T01:10:00Z",
                    "country": "Russia",
                    "vpn_used": 1,
                    "new_device": 1,
                    "failed_attempts": 4,
                    "login_success": 0,
                },
            },
        )
        assert ato.status_code == 201
        ato_id = ato.json()["id"]

        live_bt = client.post(
            "/api/v1/live-feed/tick",
            headers=analyst_hdr,
            json={"fraud_domain": "bank_transfer", "batch_size": 5, "offset": 0},
        )
        assert live_bt.status_code == 201

        # Alerts queue contains our unreviewed Block event
        alerts_res = client.get("/api/v1/alerts?fraud_domain=account_takeover", headers=analyst_hdr)
        assert alerts_res.status_code == 200
        alert_ids = [a["id"] for a in alerts_res.json()["items"]]
        assert ato_id in alert_ids

        # Confirm fraud decision + note resolves alert & records reviewer
        dec_res = client.post(
            f"/api/v1/events/{ato_id}/decision",
            headers=analyst_hdr,
            json={"decision": "confirmed_fraud", "notes": "Verified credential stuffing alert."},
        )
        assert dec_res.status_code == 200
        assert dec_res.json()["analyst_status"] == "confirmed_fraud"
        assert dec_res.json()["reviewed_by_username"] == settings.demo_analyst_username

        alerts_after = client.get("/api/v1/alerts?fraud_domain=account_takeover", headers=analyst_hdr)
        assert ato_id not in [a["id"] for a in alerts_after.json()["items"]]

        # History search, filtering, and export (entity is masked to vi***@corp.io, raw PII absent)
        assert client.get("/api/v1/events?search=victim", headers=analyst_hdr).json()["total"] == 0
        hist_res = client.get("/api/v1/events?search=corp.io&analyst_status=confirmed_fraud", headers=analyst_hdr)
        assert hist_res.status_code == 200
        assert hist_res.json()["total"] == 1
        assert "victim" not in json.dumps(hist_res.json())

        exp_res = client.get("/api/v1/events/export?fraud_domain=account_takeover", headers=analyst_hdr)
        assert exp_res.status_code == 200
        assert "vi***@corp.io" in exp_res.text

        # Live Analytics reflects exact DB totals
        overview = client.get("/api/v1/analytics/overview", headers=analyst_hdr)
        assert overview.status_code == 200
        kpis = overview.json()["kpis"]
        assert kpis["total_events"] == 6
        assert kpis["confirmed_fraud_count"] == 1
        assert len(overview.json()["domain_breakdown"]) >= 2

        # Model performance includes calibrated ML runs + rules-only ATO summary
        models_res = client.get("/api/v1/models", headers=analyst_hdr)
        assert models_res.status_code == 200
        models_body = models_res.json()
        assert {m["fraud_domain"] for m in models_body["ml_models"]} == {"card", "bank_transfer"}
        assert {r["fraud_domain"] for r in models_body["rules_domains"]} == {"account_takeover"}
        card_model = next(m for m in models_body["ml_models"] if m["fraud_domain"] == "card")
        assert card_model["val_calibration"]["selected_method"] == "sigmoid"
        assert "test_money_impact" in card_model

        # Admin threshold update persists and takes effect immediately on scoring
        bad_thresh = client.put(
            "/api/v1/settings/thresholds/card",
            headers=admin_hdr,
            json={"review_threshold": 0.85, "block_threshold": 0.50, "rule_weight": 0.0},
        )
        assert bad_thresh.status_code == 422

        upd_thresh = client.put(
            "/api/v1/settings/thresholds/card",
            headers=admin_hdr,
            json={"review_threshold": 0.55, "block_threshold": 0.85, "rule_weight": 0.0},
        )
        assert upd_thresh.status_code == 200

        check_thresh = client.post(
            "/api/v1/score/manual",
            headers=analyst_hdr,
            json={
                "fraud_domain": "card",
                "payload": {
                    "cc_num": "4532015112830366",
                    "trans_date_trans_time": "2026-12-30T11:00:00Z",
                    "amt": 42.0,
                    "category": "grocery_pos",
                },
            },
        )
        assert check_thresh.status_code == 201
        assert check_thresh.json()["review_threshold_used"] == 0.55
        assert check_thresh.json()["block_threshold_used"] == 0.85

        # Admin user management prevents self-deactivation, toggles another user
        users_res = client.get("/api/v1/users", headers=admin_hdr).json()
        admin_user = next(u for u in users_res if u["username"] == settings.demo_admin_username)
        analyst_user = next(u for u in users_res if u["username"] == settings.demo_analyst_username)

        self_lock = client.patch(
            f"/api/v1/users/{admin_user['id']}",
            headers=admin_hdr,
            json={"is_active": False},
        )
        assert self_lock.status_code == 400

        disable_analyst = client.patch(
            f"/api/v1/users/{analyst_user['id']}",
            headers=admin_hdr,
            json={"is_active": False},
        )
        assert disable_analyst.status_code == 200
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"username": settings.demo_analyst_username, "password": settings.demo_analyst_password},
            ).status_code
            == 401
        )
        # Re-enable analyst cleanly
        assert (
            client.patch(
                f"/api/v1/users/{analyst_user['id']}",
                headers=admin_hdr,
                json={"is_active": True},
            ).status_code
            == 200
        )

        # Audit logs recorded critical operations
        logs_res = client.get("/api/v1/audit-logs?limit=50", headers=admin_hdr)
        assert logs_res.status_code == 200
        actions = {entry["action"] for entry in logs_res.json()["items"]}
        assert {
            "auth.login",
            "score.manual",
            "event.decision",
            "settings.threshold_update",
            "user.update",
        }.issubset(actions)


def test_login_wrong_password_rejected(tmp_path) -> None:
    settings = get_settings()
    client, _S = _make_client(tmp_path)
    with client:
        wrong_pw = client.post(
            "/api/v1/auth/login",
            json={"username": settings.demo_analyst_username, "password": "incorrect-password-999"},
        )
        assert wrong_pw.status_code == 401
        assert "access_token" not in wrong_pw.json()

        unknown_user = client.post(
            "/api/v1/auth/login",
            json={"username": "nonexistent_user", "password": "incorrect-password-999"},
        )
        assert unknown_user.status_code == 401


def test_login_rate_limiting_blocks_brute_force(tmp_path) -> None:
    settings = get_settings()
    client, _S = _make_client(tmp_path)
    with client:
        # Exceed configured max_failures (default 5)
        for _ in range(settings.login_rate_limit_max_failures):
            r = client.post(
                "/api/v1/auth/login",
                json={"username": settings.demo_analyst_username, "password": "wrong-attempt"},
            )
            assert r.status_code == 401

        blocked = client.post(
            "/api/v1/auth/login",
            json={"username": settings.demo_analyst_username, "password": settings.demo_analyst_password},
        )
        assert blocked.status_code == 429
        assert int(blocked.headers["Retry-After"]) >= 1

        # Verify audit trail logged brute-force lockout
        admin_hdr = _auth_header(client, settings.demo_admin_username, settings.demo_admin_password)
        logs = client.get("/api/v1/audit-logs?action=auth.rate_limited", headers=admin_hdr)
        assert logs.status_code == 200
        assert logs.json()["total"] >= 1


def test_expired_jwt_token_rejected(tmp_path) -> None:
    settings = get_settings()
    client, _S = _make_client(tmp_path)
    with client:
        expired_token = create_access_token(
            subject=settings.demo_analyst_username,
            role="analyst",
            expires_delta=timedelta(minutes=-5),
        )
        hdr = {"Authorization": f"Bearer {expired_token}"}
        assert client.get("/api/v1/auth/me", headers=hdr).status_code == 401
        assert client.get("/api/v1/events", headers=hdr).status_code == 401
        assert (
            client.post("/api/v1/score/manual", headers=hdr, json={"fraud_domain": "card", "payload": {}}).status_code
            == 401
        )


def test_analyst_blocked_from_all_admin_actions(tmp_path) -> None:
    settings = get_settings()
    client, _S = _make_client(tmp_path)
    with client:
        analyst_hdr = _auth_header(client, settings.demo_analyst_username, settings.demo_analyst_password)

        assert client.get("/api/v1/users", headers=analyst_hdr).status_code == 403
        assert (
            client.patch(
                "/api/v1/users/1",
                headers=analyst_hdr,
                json={"role": "analyst"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/auth/register",
                headers=analyst_hdr,
                json={
                    "username": "sneaky_admin",
                    "email": "sneaky@fraudshield.local",
                    "full_name": "Sneaky User",
                    "password": "StrongPassword!123",
                    "role": "admin",
                },
            ).status_code
            == 403
        )
        assert (
            client.put(
                "/api/v1/settings/thresholds/card",
                headers=analyst_hdr,
                json={"review_threshold": 0.4, "block_threshold": 0.8, "rule_weight": 0.0},
            ).status_code
            == 403
        )
        assert client.get("/api/v1/audit-logs", headers=analyst_hdr).status_code == 403


def test_oversized_or_malformed_csv_rejected(tmp_path, monkeypatch) -> None:
    import backend.app.routers.scoring as scoring_router

    settings = get_settings()
    client, _S = _make_client(tmp_path)
    with client:
        analyst_hdr = _auth_header(client, settings.demo_analyst_username, settings.demo_analyst_password)

        # 1. Empty upload
        empty_res = client.post(
            "/api/v1/score/upload",
            headers=analyst_hdr,
            data={"fraud_domain": "card"},
            files={"file": ("empty.csv", b"", "text/csv")},
        )
        assert empty_res.status_code == 400

        # 2. Binary / invalid UTF-8 bytes
        bad_bytes = client.post(
            "/api/v1/score/upload",
            headers=analyst_hdr,
            data={"fraud_domain": "card"},
            files={"file": ("corrupt.csv", b"\xff\xfe\x00\x80\x81", "text/csv")},
        )
        assert bad_bytes.status_code == 400

        # 3. Header-only CSV (0 data rows)
        header_only = client.post(
            "/api/v1/score/upload",
            headers=analyst_hdr,
            data={"fraud_domain": "card"},
            files={"file": ("header.csv", b"cc_num,trans_date_trans_time,amt,category\n", "text/csv")},
        )
        assert header_only.status_code == 400

        # 4. Missing required columns
        missing_cols = client.post(
            "/api/v1/score/upload",
            headers=analyst_hdr,
            data={"fraud_domain": "card"},
            files={"file": ("wrong_cols.csv", b"a,b\n1,2\n", "text/csv")},
        )
        assert missing_cols.status_code == 422

        # 5. Too many rows (> MAX_CSV_UPLOAD_ROWS)
        too_many_rows = (
            b"cc_num,trans_date_trans_time,amt,category\n"
            + b"4532015112830366,2026-12-30T10:00:00Z,10.0,grocery_pos\n" * 10_001
        )
        row_cap_res = client.post(
            "/api/v1/score/upload",
            headers=analyst_hdr,
            data={"fraud_domain": "card"},
            files={"file": ("too_many_rows.csv", too_many_rows, "text/csv")},
        )
        assert row_cap_res.status_code == 400

        # 6. Oversized byte payload (> MAX_CSV_UPLOAD_BYTES)
        monkeypatch.setattr(scoring_router, "MAX_CSV_UPLOAD_BYTES", 64)
        byte_cap_res = client.post(
            "/api/v1/score/upload",
            headers=analyst_hdr,
            data={"fraud_domain": "card"},
            files={
                "file": (
                    "oversized_bytes.csv",
                    b"cc_num,trans_date_trans_time,amt,category\n"
                    + b"4532015112830366,2026-12-30T10:00:00Z,10.0,grocery_pos\n" * 3,
                    "text/csv",
                )
            },
        )
        assert byte_cap_res.status_code == 413


def test_invalid_thresholds_rejected(tmp_path) -> None:
    settings = get_settings()
    client, _S = _make_client(tmp_path)
    with client:
        admin_hdr = _auth_header(client, settings.demo_admin_username, settings.demo_admin_password)

        for bad_body in [
            {"review_threshold": 0.80, "block_threshold": 0.80, "rule_weight": 0.0},
            {"review_threshold": 0.90, "block_threshold": 0.70, "rule_weight": 0.0},
            {"review_threshold": 0.0, "block_threshold": 0.75, "rule_weight": 0.0},
            {"review_threshold": 0.25, "block_threshold": 1.0, "rule_weight": 0.0},
            {"review_threshold": 0.25, "block_threshold": 0.75, "rule_weight": 1.5},
        ]:
            r = client.put("/api/v1/settings/thresholds/card", headers=admin_hdr, json=bad_body)
            assert r.status_code == 422

        hidden_res = client.put(
            "/api/v1/settings/thresholds/ecommerce",
            headers=admin_hdr,
            json={"review_threshold": 0.30, "block_threshold": 0.75, "rule_weight": 0.0},
        )
        assert hidden_res.status_code == 400
