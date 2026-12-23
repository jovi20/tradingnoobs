from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from config import FinhubFeedSettings
from database import Base, get_db
from main import create_app
from models import (
    AccountLedgerEntry,
    AssetMaster,
    PositionEvent,
    PositionEventType,
    TradeInstrument,
    TradeInstrumentType,
    TradingAccount,
    TradingPosition,
    TradingPositionSide,
    TradingPositionStatus,
)
from release_profile import ReleaseProfile
from services.auth_service import create_authenticated_session, create_user
from services.finhub_feed_service import clear_finhub_feed_cache


def _write_feed(root: Path, *, published_at: str | None) -> None:
    briefs_dir = root / "briefs"
    briefs_dir.mkdir(parents=True, exist_ok=True)
    brief = {
        "id": "2026-12-14-morning",
        "date": "2026-12-14",
        "coverage_date": "2026-12-11",
        "session": "morning",
        "type": "morning",
        "revision": 1,
        "label": "晨报",
        "title": "美股晨报｜甲守住支撑，乙暂不加仓",
        "summary": "甲守住支撑，乙暂不加仓。",
        "structured": True,
        "published_at": published_at,
        "archive_path": "/brief/2026-12-14-morning",
        "detail_path": "/feed/v1/briefs/2026-12-14-morning.json",
        "source_path": "brief/2026-12-14-morning.md",
        "content_sha256": "a" * 64,
        "call": {
            "claim": "甲守住支撑，乙暂不加仓。",
            "confidence": "medium",
            "confidence_label": "中",
            "basis": "溢价超限",
            "falsifier": "甲跌破支撑记未兑现",
            "verdict": "hit",
            "verdict_label": "兑现",
            "reviewed_at": "2026-12-15",
            "review": "甲收盘守住支撑，乙纪律单独核对。",
        },
    }
    index = {
        "schema_version": "finhub.feed.v1",
        "source_system": "FINHUB",
        "source_revision": "387dd9d",
        "generated_at": "2026-12-14T04:17:00Z",
        "archive_base_url": "https://finhub.101465.xyz",
        "counts": {
            "total": 1,
            "with_call": 1,
            "structured": 1,
            "pending_review": 0,
            "read_only": 0,
            "verdicts": {"hit": 1},
        },
        "briefs": [brief],
    }
    (root / "index.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")


class FinhubStage2ResearchTests(unittest.TestCase):
    def setUp(self):
        clear_finhub_feed_cache()
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        self.app = create_app(ReleaseProfile.JOURNAL_BASELINE)

        def override_get_db():
            db = self.SessionLocal()
            try:
                yield db
            finally:
                db.close()

        self.app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(self.app)

        with self.SessionLocal() as db:
            user = create_user(
                db,
                "private-owner@secret-domain.invalid",
                "StrongPassword123!",
                timezone_name="Asia/Shanghai",
            )
            account = TradingAccount(
                user_id=user.id,
                public_id="acct-secret-ibkr-999",
                name="IBKR_MAIN_SECRET_ACCOUNT",
                broker="IBKR_PRIVATE_BROKER",
                currency="USD",
                cash_balance=Decimal("100000"),
                is_active=True,
            )
            asset = AssetMaster(
                canonical_code="US:SKHY",
                display_symbol="SKHY",
                name="SKHY Test Asset",
                asset_type="STOCK",
                quote_currency="USD",
                country_code="US",
                status="ACTIVE",
                metadata_json={},
            )
            asset2 = AssetMaster(
                canonical_code="US:MU",
                display_symbol="MU",
                name="MU Test Asset",
                asset_type="STOCK",
                quote_currency="USD",
                country_code="US",
                status="ACTIVE",
                metadata_json={},
            )
            db.add_all([account, asset, asset2])
            db.flush()
            instrument = TradeInstrument(
                asset_id=asset.id,
                instrument_type=TradeInstrumentType.SPOT,
                display_name="SKHY",
                contract_symbol="SKHY",
                status="ACTIVE",
            )
            instrument2 = TradeInstrument(
                asset_id=asset2.id,
                instrument_type=TradeInstrumentType.SPOT,
                display_name="MU",
                contract_symbol="MU",
                status="ACTIVE",
            )
            db.add_all([instrument, instrument2])
            db.flush()

            past_trade = TradingPosition(
                user_id=user.id,
                account_id=account.id,
                instrument_id=instrument.id,
                side=TradingPositionSide.LONG,
                status=TradingPositionStatus.OPEN,
                base_currency="USD",
                cost_basis_method="FIFO",
                quantity_opened=Decimal("10"),
                quantity_closed=Decimal("0"),
                avg_open_price=Decimal("128.50"),
                total_fees=Decimal("1.25"),
                opened_at=datetime.now(timezone.utc) - timedelta(hours=3),
            )
            future_trade = TradingPosition(
                user_id=user.id,
                account_id=account.id,
                instrument_id=instrument2.id,
                side=TradingPositionSide.LONG,
                status=TradingPositionStatus.OPEN,
                base_currency="USD",
                cost_basis_method="FIFO",
                quantity_opened=Decimal("5"),
                quantity_closed=Decimal("0"),
                avg_open_price=Decimal("129.00"),
                total_fees=Decimal("1.00"),
                opened_at=datetime.now(timezone.utc) + timedelta(hours=2),
            )
            db.add_all([past_trade, future_trade])
            db.flush()

            past_event = PositionEvent(
                user_id=user.id,
                position_id=past_trade.id,
                account_id=account.id,
                instrument_id=instrument.id,
                event_type=PositionEventType.OPEN,
                event_time=past_trade.opened_at,
                sequence_no=1,
                quantity=Decimal("10"),
                price=Decimal("128.50"),
                currency="USD",
                fee_amount=Decimal("1.25"),
                reason="看到反弹忍不住加仓",
                invalidation_rule="溢价超过45%不追",
                planned_exit_rule="跌破支撑减仓",
                emotion="FOMO",
                confidence=2,
            )
            db.add(past_event)
            db.commit()

            self.past_pos_id = past_trade.public_id
            self.future_pos_id = future_trade.public_id
            self.past_event_id = past_event.public_id
            self.token = create_authenticated_session(db, user, "pytest")

        self.headers = {"Authorization": f"Bearer {self.token}"}

    def tearDown(self):
        clear_finhub_feed_cache()
        self.client.close()
        self.engine.dispose()

    def test_opening_scenario_links_timing_checks_and_desensitized_cross_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_feed(root, published_at="2026-12-14T07:00:00+08:00")
            settings = FinhubFeedSettings(finhub_feed_local_dir=str(root))
            with patch("services.finhub_feed_service.get_finhub_feed_settings", return_value=settings):
                # 1. Link excerpt to past trade -> honestly flagged RETROACTIVE & plan retroactive.
                r1 = self.client.post(
                    f"/api/research/positions/{self.past_pos_id}/links",
                    headers=self.headers,
                    json={
                        "brief_id": "2026-12-14-morning",
                        "position_event_public_id": self.past_event_id,
                        "excerpt": "乙暂不加仓（溢价超45%禁追线）",
                        "locator": "call.claim",
                        "personal_plan": "原计划不追高，但盘中手痒买入了",
                    },
                )
                self.assertEqual(r1.status_code, 201, r1.text)
                link = r1.json()
                self.assertEqual(link["timing_status"], "RETROACTIVE")
                self.assertTrue(link["is_plan_retroactive"])
                self.assertEqual(link["source_revision"], "387dd9d")

                # Duplicate link is idempotent and does not create a second row.
                r_dup = self.client.post(
                    f"/api/research/positions/{self.past_pos_id}/links",
                    headers=self.headers,
                    json={
                        "brief_id": "2026-12-14-morning",
                        "position_event_public_id": self.past_event_id,
                        "excerpt": "乙暂不加仓（溢价超45%禁追线）",
                        "locator": "call.claim",
                        "personal_plan": "原计划不追高，但盘中手痒买入了",
                    },
                )
                self.assertEqual(r_dup.status_code, 201)
                self.assertEqual(r_dup.json()["public_id"], link["public_id"])

                # 2. Link with published_at before future trade -> AVAILABLE_BEFORE_TRADE.
                r2 = self.client.post(
                    f"/api/research/positions/{self.future_pos_id}/links",
                    headers=self.headers,
                    json={
                        "brief_id": "2026-12-14-morning",
                        "excerpt": "甲守住支撑",
                        "personal_plan": "等收盘确认再行动",
                    },
                )
                self.assertEqual(r2.status_code, 201)
                self.assertEqual(r2.json()["timing_status"], "AVAILABLE_BEFORE_TRADE")
                self.assertFalse(r2.json()["is_plan_retroactive"])

                # 3. Create two post-market checks on same report (one DEVIATED traded, one NO_ACTION_PLANNED zero-trade).
                c1 = self.client.post(
                    "/api/research/checks",
                    headers=self.headers,
                    json={
                        "brief_id": "2026-12-14-morning",
                        "subject_label": "SKHY",
                        "excerpt": "乙暂不加仓",
                        "personal_plan": "溢价>45%坚决不买",
                        "plan_timing": "PRE_TRADE",
                        "execution_status": "DEVIATED",
                        "reflection_note": "甲兑现不代表乙加仓合规，情绪追高了。",
                        "next_improvement": "下一次加仓前先记录原限制条件发生了什么变化。",
                        "linked_position_public_ids": [self.past_pos_id],
                    },
                )
                self.assertEqual(c1.status_code, 201, c1.text)
                check_id = c1.json()["public_id"]

                c2 = self.client.post(
                    "/api/research/checks",
                    headers=self.headers,
                    json={
                        "brief_id": "2026-12-14-morning",
                        "subject_label": "MU",
                        "excerpt": "预计MU守住739，只观察",
                        "personal_plan": "只观察不操作",
                        "plan_timing": "PRE_TRADE",
                        "execution_status": "NO_ACTION_PLANNED",
                        "reflection_note": "严格按纪律零成交。",
                        "linked_position_public_ids": [],
                    },
                )
                self.assertEqual(c2.status_code, 201, c2.text)

                listed = self.client.get(
                    "/api/research/checks?brief_id=2026-12-14-morning",
                    headers=self.headers,
                )
                self.assertEqual(listed.status_code, 200)
                self.assertEqual(len(listed.json()), 2)

                # 4. Build desensitized cross-review preview: includes evidence, excludes account/broker/email.
                preview = self.client.post(
                    "/api/research/cross-review/preview",
                    headers=self.headers,
                    json={
                        "position_public_id": self.past_pos_id,
                        "check_public_id": check_id,
                    },
                )
                self.assertEqual(preview.status_code, 200, preview.text)
                body = preview.json()
                prompt = body["prompt_text"]
                self.assertIn("SKHY", prompt)
                self.assertIn("乙暂不加仓", prompt)
                self.assertIn("执行偏离", prompt)
                self.assertIn("Finhub 独立核对：兑现", prompt)
                for secret in (
                    "IBKR_MAIN_SECRET_ACCOUNT",
                    "IBKR_PRIVATE_BROKER",
                    "acct-secret-ibkr-999",
                    "private-owner@secret-domain.invalid",
                ):
                    self.assertNotIn(secret, prompt)

                # 5. Editing and deleting links/checks never creates ledger entries.
                self.assertEqual(
                    self.client.patch(
                        f"/api/research/links/{link['public_id']}",
                        headers=self.headers,
                        json={"personal_plan": "补记说明"},
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    self.client.delete(
                        f"/api/research/links/{link['public_id']}",
                        headers=self.headers,
                    ).status_code,
                    204,
                )
                with self.SessionLocal() as db:
                    self.assertEqual(db.query(AccountLedgerEntry).count(), 0)

    def test_missing_published_at_reports_unknown_timing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_feed(root, published_at=None)
            settings = FinhubFeedSettings(finhub_feed_local_dir=str(root))
            with patch("services.finhub_feed_service.get_finhub_feed_settings", return_value=settings):
                r = self.client.post(
                    f"/api/research/positions/{self.future_pos_id}/links",
                    headers=self.headers,
                    json={
                        "brief_id": "2026-12-14-morning",
                        "excerpt": "仅日期旧报告",
                    },
                )
                self.assertEqual(r.status_code, 201)
                self.assertEqual(r.json()["timing_status"], "UNKNOWN_TIMING")

    def test_post_hoc_check_and_link_accept_empty_and_null_optional_fields_and_clearing_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_feed(root, published_at="2026-12-14T07:00:00+08:00")
            settings = FinhubFeedSettings(finhub_feed_local_dir=str(root))
            with patch("services.finhub_feed_service.get_finhub_feed_settings", return_value=settings):
                # 1. POST_HOC check with explicit null optional fields (e.g. cached frontend) succeeds.
                c_null = self.client.post(
                    "/api/research/checks",
                    headers=self.headers,
                    json={
                        "brief_id": "2026-12-14-morning",
                        "subject_label": None,
                        "excerpt": "事后补记核对（null 可选字段）",
                        "personal_plan": None,
                        "plan_timing": "POST_HOC",
                        "execution_status": "NO_ACTION_PLANNED",
                        "reflection_note": None,
                        "next_improvement": None,
                        "linked_position_public_ids": None,
                    },
                )
                self.assertEqual(c_null.status_code, 201, c_null.text)
                body_null = c_null.json()
                self.assertEqual(body_null["plan_timing"], "POST_HOC")
                self.assertEqual(body_null["subject_label"], "")
                self.assertEqual(body_null["personal_plan"], "")
                self.assertEqual(body_null["reflection_note"], "")
                self.assertEqual(body_null["next_improvement"], "")
                self.assertEqual(body_null["linked_position_public_ids"], [])

                # 2. POST_HOC check with empty-string optional fields succeeds.
                c_empty = self.client.post(
                    "/api/research/checks",
                    headers=self.headers,
                    json={
                        "brief_id": "2026-12-14-morning",
                        "subject_label": "",
                        "excerpt": "事后补记核对（空串可选字段）",
                        "personal_plan": "",
                        "plan_timing": "POST_HOC",
                        "execution_status": "FOLLOWED",
                        "reflection_note": "",
                        "next_improvement": "",
                        "linked_position_public_ids": [],
                    },
                )
                self.assertEqual(c_empty.status_code, 201, c_empty.text)
                check_id = c_empty.json()["public_id"]

                # 3. Length limits still enforced with safe 422 loc.
                c_too_long = self.client.post(
                    "/api/research/checks",
                    headers=self.headers,
                    json={
                        "brief_id": "2026-12-14-morning",
                        "subject_label": "X" * 81,
                        "excerpt": "超长主题",
                        "plan_timing": "POST_HOC",
                        "execution_status": "FOLLOWED",
                    },
                )
                self.assertEqual(c_too_long.status_code, 422)
                self.assertEqual(c_too_long.json()["detail"][0]["loc"], ["body", "subject_label"])

                # 4. Populate, partially update (preserving omitted fields), then clear via "" and explicit null.
                p_fill = self.client.patch(
                    f"/api/research/checks/{check_id}",
                    headers=self.headers,
                    json={
                        "subject_label": "MU",
                        "personal_plan": "原定计划",
                        "reflection_note": "自检说明",
                        "next_improvement": "下一次规则",
                    },
                )
                self.assertEqual(p_fill.status_code, 200, p_fill.text)
                self.assertEqual(p_fill.json()["subject_label"], "MU")
                self.assertEqual(p_fill.json()["personal_plan"], "原定计划")

                p_partial = self.client.patch(
                    f"/api/research/checks/{check_id}",
                    headers=self.headers,
                    json={"subject_label": "SKHY"},
                )
                self.assertEqual(p_partial.status_code, 200, p_partial.text)
                self.assertEqual(p_partial.json()["subject_label"], "SKHY")
                self.assertEqual(p_partial.json()["personal_plan"], "原定计划")
                self.assertEqual(p_partial.json()["reflection_note"], "自检说明")
                self.assertEqual(p_partial.json()["next_improvement"], "下一次规则")

                p_clear_empty = self.client.patch(
                    f"/api/research/checks/{check_id}",
                    headers=self.headers,
                    json={
                        "subject_label": "",
                        "personal_plan": "",
                        "reflection_note": "",
                        "next_improvement": "",
                    },
                )
                self.assertEqual(p_clear_empty.status_code, 200, p_clear_empty.text)
                self.assertEqual(p_clear_empty.json()["subject_label"], "")
                self.assertEqual(p_clear_empty.json()["personal_plan"], "")
                self.assertEqual(p_clear_empty.json()["reflection_note"], "")
                self.assertEqual(p_clear_empty.json()["next_improvement"], "")

                self.client.patch(
                    f"/api/research/checks/{check_id}",
                    headers=self.headers,
                    json={"personal_plan": "临时计划", "reflection_note": "临时说明"},
                )
                p_clear_null = self.client.patch(
                    f"/api/research/checks/{check_id}",
                    headers=self.headers,
                    json={"personal_plan": None, "reflection_note": None},
                )
                self.assertEqual(p_clear_null.status_code, 200, p_clear_null.text)
                self.assertEqual(p_clear_null.json()["personal_plan"], "")
                self.assertEqual(p_clear_null.json()["reflection_note"], "")

                # 5. Position research link accepts explicit null and "" for locator & personal_plan.
                l_null = self.client.post(
                    f"/api/research/positions/{self.past_pos_id}/links",
                    headers=self.headers,
                    json={
                        "brief_id": "2026-12-14-morning",
                        "excerpt": "手写摘录（null 可选字段）",
                        "locator": None,
                        "personal_plan": None,
                    },
                )
                self.assertEqual(l_null.status_code, 201, l_null.text)
                self.assertEqual(l_null.json()["locator"], "")
                self.assertEqual(l_null.json()["personal_plan"], "")
                self.assertFalse(l_null.json()["is_plan_retroactive"])

                l_empty = self.client.post(
                    f"/api/research/positions/{self.past_pos_id}/links",
                    headers=self.headers,
                    json={
                        "brief_id": "2026-12-14-morning",
                        "excerpt": "手写摘录（空串可选字段）",
                        "locator": "",
                        "personal_plan": "",
                    },
                )
                self.assertEqual(l_empty.status_code, 201, l_empty.text)
                link_id = l_empty.json()["public_id"]

                # 6. Clearing personal_plan via "" or null clears text and resets is_plan_retroactive.
                lp_set = self.client.patch(
                    f"/api/research/links/{link_id}",
                    headers=self.headers,
                    json={"locator": "call.claim", "personal_plan": "事后补录计划"},
                )
                self.assertEqual(lp_set.status_code, 200, lp_set.text)
                self.assertEqual(lp_set.json()["personal_plan"], "事后补录计划")
                self.assertTrue(lp_set.json()["is_plan_retroactive"])

                lp_omit = self.client.patch(
                    f"/api/research/links/{link_id}",
                    headers=self.headers,
                    json={"excerpt": "更新摘录但保留计划"},
                )
                self.assertEqual(lp_omit.status_code, 200, lp_omit.text)
                self.assertEqual(lp_omit.json()["personal_plan"], "事后补录计划")
                self.assertEqual(lp_omit.json()["locator"], "call.claim")

                lp_clear_empty = self.client.patch(
                    f"/api/research/links/{link_id}",
                    headers=self.headers,
                    json={"personal_plan": "", "locator": ""},
                )
                self.assertEqual(lp_clear_empty.status_code, 200, lp_clear_empty.text)
                self.assertEqual(lp_clear_empty.json()["personal_plan"], "")
                self.assertEqual(lp_clear_empty.json()["locator"], "")
                self.assertFalse(lp_clear_empty.json()["is_plan_retroactive"])

                self.client.patch(
                    f"/api/research/links/{link_id}",
                    headers=self.headers,
                    json={"personal_plan": "再次补录"},
                )
                lp_clear_null = self.client.patch(
                    f"/api/research/links/{link_id}",
                    headers=self.headers,
                    json={"personal_plan": None},
                )
                self.assertEqual(lp_clear_null.status_code, 200, lp_clear_null.text)
                self.assertEqual(lp_clear_null.json()["personal_plan"], "")
                self.assertFalse(lp_clear_null.json()["is_plan_retroactive"])


if __name__ == "__main__":
    unittest.main()
