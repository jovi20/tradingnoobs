"""Idempotency tests covering all 14 independent decision scopes, replay, conflicts, and 404 isolation."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base, get_db
from main import create_app
from models import (
    DecisionImpulse,
    DecisionImpulseVersion,
    DecisionManualPrice,
    IdempotencyKey,
    ImprovementItem,
    ImprovementItemVersion,
    User,
    WeeklyCheck,
    WeeklyCheckVersion,
)
from services.auth_service import get_current_user
from services import decision_journal_service, decision_read_service


@pytest.fixture
def env(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'idem.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with sessions() as db:
        u1 = User(
            email="u1@example.com",
            email_normalized="u1@example.com",
            hashed_password="test",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="UTC",
        )
        u2 = User(
            email="u2@example.com",
            email_normalized="u2@example.com",
            hashed_password="test",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="UTC",
        )
        db.add_all([u1, u2])
        db.commit()
        db.refresh(u1)
        db.refresh(u2)

    app = create_app("JOURNAL_BASELINE")
    current_actor = {"user": u1}

    def override_db():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: current_actor["user"]
    with TestClient(app) as client:
        yield client, sessions, u1, u2, current_actor
    engine.dispose()


def _impulse_body(**overrides):
    data = {
        "contrarian_answer": "UNSURE",
        "symbol": "TSLA",
        "market": "US",
        "intended_action": "BUY",
        "trigger_type": "NEWS",
    }
    data.update(overrides)
    return data


def test_all_14_scopes_replay_independently_and_survive_later_state_changes(env):
    client, sessions, u1, u2, current_actor = env
    now = datetime(2026, 7, 22, 12, 0, tzinfo=timezone.utc)  # Wednesday of 2026-07-20 week

    with patch.object(decision_journal_service, "utc_now", return_value=now), patch.object(
        decision_read_service, "utc_now", return_value=now
    ):
        # Missing Idempotency-Key -> 422, no rows written.
        r_missing = client.post("/api/decisions/impulses", json=_impulse_body())
        assert r_missing.status_code == 422
        assert r_missing.json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"
        with sessions() as db:
            assert db.query(IdempotencyKey).count() == 0
            assert db.query(DecisionImpulse).count() == 0

        # 1. decision.impulse.create.v1
        create_body = _impulse_body(
            backfill={"occurred_at": "2026-07-10T10:00:00Z", "reason": "overdue seed"}
        )
        r1 = client.post("/api/decisions/impulses", json=create_body, headers={"Idempotency-Key": "k-imp-create"})
        assert r1.status_code == 201, r1.text
        imp = r1.json()
        assert client.post("/api/decisions/impulses", json=create_body, headers={"Idempotency-Key": "k-imp-create"}).json() == imp
        # Same key with different body -> 409 IDEMPOTENCY_KEY_REUSED
        r_reused = client.post(
            "/api/decisions/impulses",
            json=_impulse_body(symbol="AAPL"),
            headers={"Idempotency-Key": "k-imp-create"},
        )
        assert r_reused.status_code == 409
        assert r_reused.json()["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"

        # 2. decision.impulse.revise.v1
        rev_body = {"expected_version": 1, "reason": "fix note", "trigger_note": "updated"}
        r2 = client.post(
            f"/api/decisions/impulses/{imp['public_id']}/revisions",
            json=rev_body,
            headers={"Idempotency-Key": "k-shared-body"},
        )
        assert r2.status_code == 201, r2.text
        assert r2.json()["current"]["version_no"] == 2
        assert client.post(
            f"/api/decisions/impulses/{imp['public_id']}/revisions",
            json=rev_body,
            headers={"Idempotency-Key": "k-shared-body"},
        ).json() == r2.json()

        # 3. decision.impulse.review.v1
        review_body = {"expected_version": 2, "outcome": "ABANDONED"}
        r3 = client.post(
            f"/api/decisions/impulses/{imp['public_id']}/reviews",
            json=review_body,
            headers={"Idempotency-Key": "k-imp-review"},
        )
        assert r3.status_code == 201, r3.text
        assert r3.json()["current"]["version_no"] == 3
        # Replaying r2 after version moved to 3 still returns r2 (NOT VERSION_CONFLICT)!
        assert client.post(
            f"/api/decisions/impulses/{imp['public_id']}/revisions",
            json=rev_body,
            headers={"Idempotency-Key": "k-shared-body"},
        ).json() == r2.json()
        assert client.post(
            f"/api/decisions/impulses/{imp['public_id']}/reviews",
            json=review_body,
            headers={"Idempotency-Key": "k-imp-review"},
        ).json() == r3.json()

        # 4. decision.impulse.withdraw.v1 — SAME key & SAME shape as revise does NOT cross-replay!
        wd_body = {"expected_version": 3, "reason": "done testing"}
        r4 = client.post(
            f"/api/decisions/impulses/{imp['public_id']}/withdraw",
            json=wd_body,
            headers={"Idempotency-Key": "k-shared-body"},
        )
        assert r4.status_code == 201, r4.text
        assert r4.json()["current"]["status"] == "WITHDRAWN"
        assert client.post(
            f"/api/decisions/impulses/{imp['public_id']}/withdraw",
            json=wd_body,
            headers={"Idempotency-Key": "k-shared-body"},
        ).json() == r4.json()

        # Test exact same key AND exact same body on revisions vs withdraw on a fresh impulse!
        imp2 = client.post("/api/decisions/impulses", json=_impulse_body(), headers={"Idempotency-Key": "k-imp2"}).json()
        same_body = {"expected_version": 1, "reason": "same exact payload"}
        res_rev = client.post(
            f"/api/decisions/impulses/{imp2['public_id']}/revisions",
            json=same_body,
            headers={"Idempotency-Key": "cross-endpoint-key"},
        )
        assert res_rev.status_code == 201
        res_wd = client.post(
            f"/api/decisions/impulses/{imp2['public_id']}/withdraw",
            json={"expected_version": 2, "reason": "same exact payload"},
            headers={"Idempotency-Key": "cross-endpoint-key"},
        )
        assert res_wd.status_code == 201
        assert res_wd.json()["current"]["status"] == "WITHDRAWN"
        # Replaying revise still returns v2 (OPEN), NOT v3 (WITHDRAWN)!
        assert client.post(
            f"/api/decisions/impulses/{imp2['public_id']}/revisions",
            json=same_body,
            headers={"Idempotency-Key": "cross-endpoint-key"},
        ).json()["current"]["status"] == "OPEN"

        # 5. decision.impulse.archive-overdue.v1
        overdue_imp = client.post(
            "/api/decisions/impulses",
            json=_impulse_body(
                backfill={"occurred_at": "2026-07-10T10:00:00Z", "reason": "overdue"}
            ),
            headers={"Idempotency-Key": "k-overdue-imp"},
        ).json()
        arch_body = {"week_start": "2026-07-20"}
        r5 = client.post(
            "/api/decisions/impulses/archive-overdue",
            json=arch_body,
            headers={"Idempotency-Key": "k-arch"},
        )
        assert r5.status_code == 200, r5.text
        assert r5.json()["archived_count"] == 1
        assert client.post(
            "/api/decisions/impulses/archive-overdue",
            json=arch_body,
            headers={"Idempotency-Key": "k-arch"},
        ).json() == r5.json()

        # 6, 7, 8. Manual prices create / revise / withdraw
        mp_body = {
            "kind": "PRICE_OBSERVATION",
            "observed_date": "2026-07-22",
            "price": "200.00",
            "currency": "USD",
            "source_note": "Broker",
        }
        r6 = client.post(
            f"/api/decisions/impulses/{overdue_imp['public_id']}/manual-prices",
            json=mp_body,
            headers={"Idempotency-Key": "k-mp-create"},
        )
        assert r6.status_code == 201, r6.text
        mp1 = r6.json()
        assert client.post(
            f"/api/decisions/impulses/{overdue_imp['public_id']}/manual-prices",
            json=mp_body,
            headers={"Idempotency-Key": "k-mp-create"},
        ).json() == mp1

        mp_rev_body = mp_body | {"price": "205.00", "reason": "fix"}
        r7 = client.post(
            f"/api/decisions/manual-prices/{mp1['public_id']}/revisions",
            json=mp_rev_body,
            headers={"Idempotency-Key": "k-mp-rev"},
        )
        assert r7.status_code == 201, r7.text
        mp2 = r7.json()
        assert client.post(
            f"/api/decisions/manual-prices/{mp1['public_id']}/revisions",
            json=mp_rev_body,
            headers={"Idempotency-Key": "k-mp-rev"},
        ).json() == mp2

        mp_wd_body = {"reason": "remove"}
        r8 = client.post(
            f"/api/decisions/manual-prices/{mp2['public_id']}/withdraw",
            json=mp_wd_body,
            headers={"Idempotency-Key": "k-mp-wd"},
        )
        assert r8.status_code == 201, r8.text
        assert client.post(
            f"/api/decisions/manual-prices/{mp2['public_id']}/withdraw",
            json=mp_wd_body,
            headers={"Idempotency-Key": "k-mp-wd"},
        ).json() == r8.json()

        # 9, 10, 11, 12. Weekly check create / revise / withdraw / restore
        wk_body = {
            "week_start": "2026-07-20",
            "mode": "FULL",
            "went_well": "Followed process",
            "recurring_issue": "None",
            "improvement": {"action": "REPLACE", "text": "Wait 24h before buying"},
        }
        r9 = client.post("/api/decisions/weekly", json=wk_body, headers={"Idempotency-Key": "k-wk-create"})
        assert r9.status_code == 201, r9.text
        wk = r9.json()
        assert client.post("/api/decisions/weekly", json=wk_body, headers={"Idempotency-Key": "k-wk-create"}).json() == wk
        imp_item_id = wk["current"]["improvement_public_id"]

        wk_rev_body = {
            "expected_version": 1,
            "mode": "FULL",
            "went_well": "Updated reflection",
            "recurring_issue": "None",
            "improvement": {"action": "KEEP"},
            "reason": "Refine notes",
        }
        r10 = client.post(
            f"/api/decisions/weekly/{wk['public_id']}/revisions",
            json=wk_rev_body,
            headers={"Idempotency-Key": "k-wk-rev"},
        )
        assert r10.status_code == 201, r10.text
        assert client.post(
            f"/api/decisions/weekly/{wk['public_id']}/revisions",
            json=wk_rev_body,
            headers={"Idempotency-Key": "k-wk-rev"},
        ).json() == r10.json()

        wk_wd_body = {"expected_version": 2, "reason": "Withdraw test"}
        r11 = client.post(
            f"/api/decisions/weekly/{wk['public_id']}/withdraw",
            json=wk_wd_body,
            headers={"Idempotency-Key": "k-wk-wd-restore-shared"},
        )
        assert r11.status_code == 201, r11.text
        assert client.post(
            f"/api/decisions/weekly/{wk['public_id']}/withdraw",
            json=wk_wd_body,
            headers={"Idempotency-Key": "k-wk-wd-restore-shared"},
        ).json() == r11.json()

        wk_restore_body = {"expected_version": 3, "reason": "Restore test"}
        r12 = client.post(
            f"/api/decisions/weekly/{wk['public_id']}/restore",
            json=wk_restore_body,
            headers={"Idempotency-Key": "k-wk-wd-restore-shared"},
        )
        assert r12.status_code == 201, r12.text
        assert r12.json()["current"]["status"] == "COMPLETED"
        assert client.post(
            f"/api/decisions/weekly/{wk['public_id']}/restore",
            json=wk_restore_body,
            headers={"Idempotency-Key": "k-wk-wd-restore-shared"},
        ).json() == r12.json()

        # 13, 14. Improvement revise / withdraw
        impr_rev_body = {"expected_version": 1, "text": "Wait 24h and write contrarian answer", "reason": "Clarify"}
        r13 = client.post(
            f"/api/decisions/improvements/{imp_item_id}/revisions",
            json=impr_rev_body,
            headers={"Idempotency-Key": "k-impr-rev"},
        )
        assert r13.status_code == 201, r13.text
        assert client.post(
            f"/api/decisions/improvements/{imp_item_id}/revisions",
            json=impr_rev_body,
            headers={"Idempotency-Key": "k-impr-rev"},
        ).json() == r13.json()

        impr_wd_body = {"expected_version": 2, "reason": "No longer relevant"}
        r14 = client.post(
            f"/api/decisions/improvements/{imp_item_id}/withdraw",
            json=impr_wd_body,
            headers={"Idempotency-Key": "k-impr-wd"},
        )
        assert r14.status_code == 201, r14.text
        assert client.post(
            f"/api/decisions/improvements/{imp_item_id}/withdraw",
            json=impr_wd_body,
            headers={"Idempotency-Key": "k-impr-wd"},
        ).json() == r14.json()

        # Verify all 14 distinct scopes exist in idempotency_keys and are permanent (expires_at IS NULL).
        with sessions() as db:
            keys = db.query(IdempotencyKey).filter_by(user_id=u1.id).all()
            scopes = {row.scope for row in keys}
            assert scopes == {
                "decision.impulse.create.v1",
                "decision.impulse.revise.v1",
                "decision.impulse.review.v1",
                "decision.impulse.withdraw.v1",
                "decision.impulse.archive-overdue.v1",
                "decision.manual-price.create.v1",
                "decision.manual-price.revise.v1",
                "decision.manual-price.withdraw.v1",
                "decision.weekly-check.create.v1",
                "decision.weekly-check.revise.v1",
                "decision.weekly-check.withdraw.v1",
                "decision.weekly-check.restore.v1",
                "decision.improvement.revise.v1",
                "decision.improvement.withdraw.v1",
            }
            assert all(row.expires_at is None for row in keys)

        # Different user using the EXACT same key succeeds independently.
        current_actor["user"] = u2
        r_u2 = client.post(
            "/api/decisions/impulses",
            json=_impulse_body(symbol="MSFT"),
            headers={"Idempotency-Key": "k-imp-create"},
        )
        assert r_u2.status_code == 201, r_u2.text
        assert r_u2.json()["public_id"] != imp["public_id"]

        # 404 on unknown/foreign resource writes ZERO idempotency keys.
        with sessions() as db:
            u2_keys_before = db.query(IdempotencyKey).filter_by(user_id=u2.id).count()
        r_404 = client.post(
            f"/api/decisions/impulses/{imp['public_id']}/withdraw",
            json={"expected_version": 1, "reason": "steal"},
            headers={"Idempotency-Key": "k-404-should-not-persist"},
        )
        assert r_404.status_code == 404
        with sessions() as db:
            assert db.query(IdempotencyKey).filter_by(user_id=u2.id).count() == u2_keys_before
