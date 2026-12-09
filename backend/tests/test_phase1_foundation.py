from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import AgentScope, hash_api_key
from app.db.seed import SEED_PRODUCTS, seed_catalog
from app.models.agent import AgentApiKey
from app.models.order import Order
from app.services.policy import evaluate_purchase_policy


ADMIN_HEADERS = {"X-Admin-Key": "test-admin-secret"}


def test_health_check_hides_secrets(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert body["stripe_test_mode_configured"] is True
    serialized = str(body)
    assert "sk_test_placeholder" not in serialized
    assert "test-admin-secret" not in serialized
    assert "test-pepper-secret" not in serialized


def test_admin_auth_required_for_agent_key_management(client: TestClient) -> None:
    resp_missing = client.get("/api/v1/admin/agent-keys")
    assert resp_missing.status_code == 401

    resp_wrong = client.get("/api/v1/admin/agent-keys", headers={"X-Admin-Key": "wrong"})
    assert resp_wrong.status_code == 401


def test_issue_inspect_update_and_revoke_zivva_key(client: TestClient, db_session: Session) -> None:
    create_resp = client.post(
        "/api/v1/admin/agent-keys",
        headers=ADMIN_HEADERS,
        json={
            "name": "Zivva Autonomous Test Runner",
            "agent_identifier": "zivva",
            "scopes": ["products:read", "cart:write", "orders:read"],
            "per_order_limit_cents": 15000,
            "daily_limit_cents": 50000,
            "allowed_categories": ["Electronics", "Office"],
            "require_approval_above_limit": True,
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    raw_key = created["api_key"]
    key_meta = created["key"]
    assert raw_key.startswith("zva_test_")
    assert "key_hash" not in key_meta
    assert key_meta["allowed_categories"] == ["electronics", "office"]

    # List keys never exposes plaintext or hash
    list_resp = client.get("/api/v1/admin/agent-keys", headers=ADMIN_HEADERS)
    assert list_resp.status_code == 200
    listed = list_resp.json()
    assert len(listed) == 1
    assert "key_hash" not in listed[0]
    assert raw_key not in str(listed)

    # Authenticate as Zivva using X-API-Key
    me_resp = client.get("/api/v1/agent/me", headers={"X-API-Key": raw_key})
    assert me_resp.status_code == 200
    me = me_resp.json()
    assert me["agent_identifier"] == "zivva"
    assert me["per_order_limit_cents"] == 15000
    assert me["daily_limit_cents"] == 50000
    assert me["spent_today_cents"] == 0
    assert me["remaining_daily_limit_cents"] == 50000
    assert me["allowed_categories"] == ["electronics", "office"]
    assert me["require_approval_above_limit"] is True

    # Authenticate using Authorization: Bearer fallback
    bearer_resp = client.get(
        "/api/v1/agent/me",
        headers={"Authorization": f"Bearer {raw_key}"},
    )
    assert bearer_resp.status_code == 200

    # Update limits via admin endpoint
    patch_resp = client.patch(
        f"/api/v1/admin/agent-keys/{key_meta['id']}",
        headers=ADMIN_HEADERS,
        json={"per_order_limit_cents": 20000},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["per_order_limit_cents"] == 20000

    # Revoke key and verify subsequent agent calls fail with 403
    del_resp = client.delete(
        f"/api/v1/admin/agent-keys/{key_meta['id']}",
        headers=ADMIN_HEADERS,
    )
    assert del_resp.status_code == 200

    revoked_me = client.get("/api/v1/agent/me", headers={"X-API-Key": raw_key})
    assert revoked_me.status_code == 403

    # Audit logs recorded creation, update, revocation, and denied call
    logs_resp = client.get("/api/v1/admin/audit-logs", headers=ADMIN_HEADERS)
    assert logs_resp.status_code == 200
    actions = {entry["action"] for entry in logs_resp.json()}
    assert "admin.agent_key.created" in actions
    assert "admin.agent_key.updated" in actions
    assert "admin.agent_key.revoked" in actions
    assert "auth.agent_key.revoked" in actions


def test_expired_and_invalid_agent_keys_rejected(
    client: TestClient,
    db_session: Session,
    test_settings: Settings,
) -> None:
    missing_resp = client.get("/api/v1/agent/me")
    assert missing_resp.status_code == 401

    invalid_resp = client.get("/api/v1/agent/me", headers={"X-API-Key": "zva_test_0000000000_bad"})
    assert invalid_resp.status_code == 401

    expired_raw = "zva_test_1122334455_expiredsecretvalue"
    expired_key = AgentApiKey(
        name="Expired Key",
        agent_identifier="zivva",
        key_prefix="zva_test_1122334455",
        key_hash=hash_api_key(expired_raw, test_settings.API_KEY_PEPPER),
        scopes=[AgentScope.PRODUCTS_READ.value],
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
    )
    db_session.add(expired_key)
    db_session.commit()

    expired_resp = client.get("/api/v1/agent/me", headers={"X-API-Key": expired_raw})
    assert expired_resp.status_code == 403


def test_policy_guardrails_limits_and_categories(
    db_session: Session,
    test_settings: Settings,
) -> None:
    key = AgentApiKey(
        name="Restricted Key",
        agent_identifier="zivva",
        key_prefix="zva_test_aabbccddee",
        key_hash=hash_api_key("zva_test_aabbccddee_secret", test_settings.API_KEY_PEPPER),
        per_order_limit_cents=10000,
        daily_limit_cents=15000,
        allowed_categories=["office"],
        require_approval_above_limit=False,
    )
    db_session.add(key)
    db_session.flush()

    # Valid order
    ok = evaluate_purchase_policy(
        db_session,
        key,
        order_total_cents=5000,
        item_categories=["office"],
    )
    assert ok.allowed is True
    assert ok.requires_approval is False

    # Disallowed category
    bad_cat = evaluate_purchase_policy(
        db_session,
        key,
        order_total_cents=5000,
        item_categories=["electronics"],
    )
    assert bad_cat.allowed is False
    assert bad_cat.requires_approval is False
    assert "electronics" in (bad_cat.reason or "")

    # Exceeds per-order limit with require_approval_above_limit=True
    key.require_approval_above_limit = True
    over_limit = evaluate_purchase_policy(
        db_session,
        key,
        order_total_cents=12000,
        item_categories=["office"],
    )
    assert over_limit.allowed is False
    assert over_limit.requires_approval is True

    # Existing confirmed order consumes daily limit
    db_session.add(
        Order(
            order_number="ORD-TEST-001",
            agent_key_id=key.id,
            status="confirmed",
            payment_status="paid",
            approval_status="not_required",
            subtotal_cents=9000,
            total_cents=9000,
        )
    )
    db_session.commit()

    over_daily = evaluate_purchase_policy(
        db_session,
        key,
        order_total_cents=7000,
        item_categories=["office"],
    )
    assert over_daily.allowed is False
    assert over_daily.requires_approval is True
    assert "daily limit" in (over_daily.reason or "").lower()


def test_seed_catalog_is_idempotent(db_session: Session) -> None:
    first = seed_catalog(db_session)
    assert first["created"] == len(SEED_PRODUCTS)
    assert first["skipped"] == 0

    second = seed_catalog(db_session)
    assert second["created"] == 0
    assert second["skipped"] == len(SEED_PRODUCTS)


def test_require_agent_scopes_enforces_least_privilege(
    client: TestClient,
    db_session: Session,
) -> None:
    from fastapi import Depends
    from app.core.deps import require_agent_scopes

    # Temporarily attach a scope-protected probe route to the test client's app
    @client.app.get("/api/v1/_test/orders-write-probe")
    def _probe(_agent=Depends(require_agent_scopes(AgentScope.ORDERS_WRITE))):
        return {"ok": True}

    read_only_resp = client.post(
        "/api/v1/admin/agent-keys",
        headers=ADMIN_HEADERS,
        json={
            "name": "Read Only Zivva",
            "scopes": ["products:read", "orders:read"],
        },
    )
    assert read_only_resp.status_code == 201
    read_only_key = read_only_resp.json()["api_key"]

    denied = client.get(
        "/api/v1/_test/orders-write-probe",
        headers={"X-API-Key": read_only_key},
    )
    assert denied.status_code == 403
    assert "orders:write" in denied.json()["detail"]

