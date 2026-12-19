"""Decision export tests: completeness (including withdrawn & price evaluations), stable sha256, owner isolation, no network."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import socket
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base, get_db
from main import create_app
from models import (
    DecisionImpulse,
    DecisionPriceEvaluation,
    User,
)
from services.auth_service import get_current_user
from services import decision_journal_service, decision_read_service


def test_export_includes_all_versions_withdrawn_evaluations_stable_sha256_isolated_and_offline(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'export.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    with sessions() as db:
        owner = User(
            email="exp-owner@example.com",
            email_normalized="exp-owner@example.com",
            hashed_password="test",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="Asia/Shanghai",
        )
        other = User(
            email="exp-other@example.com",
            email_normalized="exp-other@example.com",
            hashed_password="test",
            status="ACTIVE",
            is_active=True,
            role="user",
            timezone="UTC",
        )
        db.add_all([owner, other])
        db.commit()
        db.refresh(owner)
        db.refresh(other)

    app = create_app("JOURNAL_BASELINE")
    actor = {"user": owner}

    def override_db():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: actor["user"]

    t1 = datetime(2026, 7, 22, 10, 0, tzinfo=timezone.utc)
    t2 = t1 + timedelta(hours=3)
    with TestClient(app) as client:
        with patch.object(decision_journal_service, "utc_now", return_value=t1), patch.object(
            decision_read_service, "utc_now", return_value=t1
        ):
            # Create impulse + revise + withdraw + manual price + revision + withdraw + weekly + improvement.
            imp = client.post(
                "/api/decisions/impulses",
                json={
                    "contrarian_answer": "WOULD_NOT_BUY",
                    "symbol": "NVDA",
                    "market": "US",
                    "intended_action": "BUY",
                    "trigger_type": "SURGE_CHASE",
                    "trigger_note": "中文备注：暴涨追入",
                    "seen_price": {"price": "123.45678901", "currency": "USD", "source": "IBKR"},
                    "backfill": {"occurred_at": "2026-07-20T10:00:00", "reason": "收盘补记"},
                },
                headers={"Idempotency-Key": "ex-1"},
            ).json()
            assert client.post(
                f"/api/decisions/impulses/{imp['public_id']}/revisions",
                json={"expected_version": 1, "reason": "修订原因", "intent_note": "补充"},
                headers={"Idempotency-Key": "ex-2"},
            ).status_code == 201
            mp1 = client.post(
                f"/api/decisions/impulses/{imp['public_id']}/manual-prices",
                json={
                    "kind": "PRICE_OBSERVATION",
                    "observed_date": "2026-07-22",
                    "price": "120.50000000",
                    "currency": "USD",
                    "source_note": "手动查价",
                },
                headers={"Idempotency-Key": "ex-3"},
            ).json()
            assert client.post(
                f"/api/decisions/manual-prices/{mp1['public_id']}/withdraw",
                json={"reason": "填错日期"},
                headers={"Idempotency-Key": "ex-4"},
            ).status_code == 201
            assert client.post(
                f"/api/decisions/impulses/{imp['public_id']}/withdraw",
                json={"expected_version": 2, "reason": "重复记录"},
                headers={"Idempotency-Key": "ex-5"},
            ).status_code == 201
            assert client.post(
                "/api/decisions/weekly",
                json={
                    "week_start": "2026-07-20",
                    "mode": "FULL",
                    "went_well": "管住手",
                    "recurring_issue": "看盘太频繁",
                    "improvement": {"action": "REPLACE", "text": "每天只看一次盘"},
                },
                headers={"Idempotency-Key": "ex-6"},
            ).status_code == 201

            # Seed a system price evaluation (export MUST include it even when capability is disabled!).
            with sessions() as db:
                imp_row = db.query(DecisionImpulse).filter_by(public_id=imp["public_id"]).one()
                db.add(
                    DecisionPriceEvaluation(
                        user_id=owner.id,
                        impulse_id=imp_row.id,
                        impulse_version_no=1,
                        kind="BETTER_PRICE",
                        result="TOUCHED",
                        reason_code="",
                        algorithm="touch.v1",
                        evaluation_snapshot={"provider": "dpe_yahoo", "used_bars": [{"close": "119.0"}]},
                        inputs_hash="export-eval-hash",
                        job_run_public_id="job-export-1",
                    )
                )
                db.commit()

            # Seed foreign user's impulse so we verify isolation.
            actor["user"] = other
            other_imp = client.post(
                "/api/decisions/impulses",
                json={
                    "contrarian_answer": "UNSURE",
                    "symbol": "SECRET",
                    "market": "US",
                    "intended_action": "BUY",
                    "trigger_type": "NEWS",
                    "trigger_note": "OTHER_USER_SECRET_NOTE",
                },
                headers={"Idempotency-Key": "ex-other"},
            ).json()
            actor["user"] = owner

            # Block any outbound network connection while calling /export.
            with patch.object(
                socket,
                "create_connection",
                side_effect=AssertionError("Export must not make network calls"),
            ):
                exp1 = client.get("/api/decisions/export")
                assert exp1.status_code == 200, exp1.text
                data1 = exp1.json()

        with patch.object(decision_read_service, "utc_now", return_value=t2):
            exp2 = client.get("/api/decisions/export")
            assert exp2.status_code == 200, exp2.text
            data2 = exp2.json()

        assert data1["format"] == "decision-journal.v1"
        assert data1["timezone"] == "Asia/Shanghai"
        assert data1["counts"] == {
            "impulses": 1,
            "impulse_versions": 3,
            "trade_links": 0,
            "manual_prices": 2,
            "price_evaluations": 1,
            "weekly_checks": 1,
            "weekly_check_versions": 1,
            "improvements": 1,
            "improvement_versions": 1,
        }
        assert data1["impulses"][0]["versions"][-1]["status"] == "WITHDRAWN"
        assert data1["impulses"][0]["versions"][0]["seen_price"]["price"] == "123.45678901"
        assert data1["price_evaluations"][0]["algorithm"] == "touch.v1"
        assert "OTHER_USER_SECRET_NOTE" not in json.dumps(data1, ensure_ascii=False)
        assert other_imp["public_id"] not in json.dumps(data1, ensure_ascii=False)

        # Verify independent sha256 calculation and stability across different export timestamps.
        checked = {k: v for k, v in data1.items() if k not in ("exported_at", "sha256")}
        expected_sha = hashlib.sha256(
            json.dumps(checked, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        assert data1["sha256"] == expected_sha
        assert data1["exported_at"] != data2["exported_at"]
        assert data1["sha256"] == data2["sha256"]

    engine.dispose()
