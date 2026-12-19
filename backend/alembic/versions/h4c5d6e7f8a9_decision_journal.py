"""PJ-006 slice 1 append-only decision journal tables and triggers.

Revision ID: h4c5d6e7f8a9
Revises: g3b4c5d6e7f8
"""
from alembic import op
import sqlalchemy as sa

revision = "h4c5d6e7f8a9"
down_revision = "g3b4c5d6e7f8"
branch_labels = None
depends_on = None

DECISION_TABLES = (
    "decision_impulses",
    "decision_impulse_versions",
    "decision_impulse_trade_links",
    "decision_price_evaluations",
    "decision_manual_prices",
    "weekly_checks",
    "improvement_items",
    "improvement_item_versions",
    "weekly_check_versions",
)


def _amount_type():
    return sa.Numeric(20, 8).with_variant(sa.String(32), "sqlite")


def upgrade():
    op.create_table(
        "decision_impulses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(36), nullable=False, unique=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("entry_mode", sa.String(10), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("backfill_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("contrarian_answer", sa.String(16), nullable=False),
        sa.Column("request_id", sa.String(100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("id", "user_id", name="uq_decision_impulses_owner_graph"),
        sa.CheckConstraint(
            "entry_mode IN ('LIVE', 'BACKFILL')",
            name="ck_decision_impulses_entry_mode",
        ),
        sa.CheckConstraint(
            "entry_mode = 'LIVE' OR length(trim(backfill_reason)) > 0",
            name="ck_decision_impulses_backfill_reason",
        ),
        sa.CheckConstraint(
            "contrarian_answer IN ('WOULD_BUY', 'WOULD_NOT_BUY', 'UNSURE')",
            name="ck_decision_impulses_contrarian_answer",
        ),
    )
    op.create_index(
        "ix_decision_impulses_user_occurred",
        "decision_impulses",
        ["user_id", "occurred_at"],
    )

    op.create_table(
        "decision_impulse_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(36), nullable=False, unique=True),
        sa.Column("impulse_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("change_kind", sa.String(24), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("symbol", sa.String(32), nullable=False),
        sa.Column("market", sa.String(10), nullable=False),
        sa.Column("intended_action", sa.String(12), nullable=False),
        sa.Column("trigger_type", sa.String(16), nullable=False),
        sa.Column("trigger_note", sa.String(500), nullable=False, server_default=""),
        sa.Column("intent_note", sa.String(500), nullable=False, server_default=""),
        sa.Column("seen_price", _amount_type(), nullable=True),
        sa.Column("seen_price_currency", sa.String(8), nullable=True),
        sa.Column("seen_price_source", sa.String(120), nullable=False, server_default=""),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("review_judgement", sa.String(12), nullable=True),
        sa.Column("review_note", sa.String(1000), nullable=False, server_default=""),
        sa.Column("pending_link_note", sa.String(300), nullable=False, server_default=""),
        sa.Column("request_id", sa.String(100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "id",
            "user_id",
            name="uq_decision_impulse_versions_owner_graph",
        ),
        sa.UniqueConstraint(
            "impulse_id",
            "version_no",
            name="uq_decision_impulse_versions_no",
        ),
        sa.ForeignKeyConstraint(
            ["impulse_id", "user_id"],
            ["decision_impulses.id", "decision_impulses.user_id"],
            name="fk_decision_impulse_versions_head_owner",
        ),
        sa.CheckConstraint("version_no >= 1", name="ck_decision_impulse_versions_no"),
        sa.CheckConstraint(
            "change_kind IN ('CREATE', 'REVISE', 'REVIEW', 'REVISE_REVIEW', "
            "'ARCHIVE_UNREVIEWED', 'WITHDRAW')",
            name="ck_decision_impulse_versions_change_kind",
        ),
        sa.CheckConstraint(
            "change_kind = 'CREATE' OR change_kind = 'REVIEW' "
            "OR length(trim(reason)) > 0",
            name="ck_decision_impulse_versions_reason",
        ),
        sa.CheckConstraint(
            "length(trim(symbol)) > 0",
            name="ck_decision_impulse_versions_symbol",
        ),
        sa.CheckConstraint(
            "market IN ('US', 'HK', 'CRYPTO', 'OTHER')",
            name="ck_decision_impulse_versions_market",
        ),
        sa.CheckConstraint(
            "intended_action IN ('BUY', 'ADD', 'SELL', 'REDUCE', 'SHORT', 'OTHER')",
            name="ck_decision_impulse_versions_intended_action",
        ),
        sa.CheckConstraint(
            "trigger_type IN ('SURGE_CHASE', 'DIP_BUY', 'PANIC_STOP', "
            "'SOCIAL_MEDIA', 'NEWS', 'OTHER')",
            name="ck_decision_impulse_versions_trigger_type",
        ),
        sa.CheckConstraint(
            "seen_price_currency IS NULL OR seen_price_currency IN ('USD', 'HKD', 'USDT')",
            name="ck_decision_impulse_versions_seen_price_currency",
        ),
        sa.CheckConstraint(
            "seen_price IS NULL OR ("
            "CAST(seen_price AS NUMERIC) > 0 "
            "AND seen_price_currency IS NOT NULL "
            "AND length(trim(seen_price_source)) > 0"
            ")",
            name="ck_decision_impulse_versions_seen_price",
        ),
        sa.CheckConstraint(
            "status IN ('OPEN', 'ABANDONED', 'EXECUTED', "
            "'EXECUTED_PENDING_LINK', 'ARCHIVED_UNREVIEWED', 'WITHDRAWN')",
            name="ck_decision_impulse_versions_status",
        ),
        sa.CheckConstraint(
            "review_judgement IS NULL OR review_judgement IN ('RIGHT', 'WRONG', 'UNCLEAR')",
            name="ck_decision_impulse_versions_review_judgement",
        ),
    )
    op.create_index(
        "ix_decision_impulse_versions_user_status",
        "decision_impulse_versions",
        ["user_id", "status"],
    )

    op.create_table(
        "decision_impulse_trade_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(36), nullable=False, unique=True),
        sa.Column("impulse_version_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("position_event_public_id", sa.String(36), nullable=False),
        sa.Column("trading_position_public_id", sa.String(36), nullable=False),
        sa.Column("account_public_id", sa.String(36), nullable=False),
        sa.Column("event_type_at_link", sa.String(20), nullable=False),
        sa.Column("event_time_at_link", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "impulse_version_id",
            "position_event_public_id",
            name="uq_decision_impulse_trade_links_version_event",
        ),
        sa.ForeignKeyConstraint(
            ["impulse_version_id", "user_id"],
            ["decision_impulse_versions.id", "decision_impulse_versions.user_id"],
            name="fk_decision_impulse_trade_links_version_owner",
        ),
        sa.CheckConstraint(
            "event_type_at_link IN ('OPEN', 'ADD', 'REDUCE', 'CLOSE')",
            name="ck_decision_impulse_trade_links_event_type",
        ),
    )
    op.create_index(
        "ix_decision_impulse_trade_links_user_version",
        "decision_impulse_trade_links",
        ["user_id", "impulse_version_id"],
    )

    op.create_table(
        "decision_price_evaluations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(36), nullable=False, unique=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("impulse_id", sa.Integer(), nullable=False),
        sa.Column("impulse_version_no", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("result", sa.String(12), nullable=False),
        sa.Column("reason_code", sa.String(32), nullable=False, server_default=""),
        sa.Column("algorithm", sa.String(16), nullable=False),
        sa.Column("evaluation_snapshot", sa.JSON(), nullable=False),
        sa.Column("inputs_hash", sa.String(64), nullable=False),
        sa.Column("job_run_public_id", sa.String(36), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "id",
            "user_id",
            name="uq_decision_price_evaluations_owner_graph",
        ),
        sa.UniqueConstraint(
            "impulse_id",
            "kind",
            "inputs_hash",
            name="uq_decision_price_evaluations_inputs",
        ),
        sa.ForeignKeyConstraint(
            ["impulse_id", "user_id"],
            ["decision_impulses.id", "decision_impulses.user_id"],
            name="fk_decision_price_evaluations_impulse_owner",
        ),
        sa.CheckConstraint(
            "impulse_version_no >= 1",
            name="ck_decision_price_evaluations_version_no",
        ),
        sa.CheckConstraint(
            "kind IN ('BETTER_PRICE', 'OUTCOME_7D', 'OUTCOME_30D')",
            name="ck_decision_price_evaluations_kind",
        ),
        sa.CheckConstraint(
            "result IN ('TOUCHED', 'NOT_TOUCHED', 'UP', 'DOWN', 'FLAT', 'UNKNOWN')",
            name="ck_decision_price_evaluations_result",
        ),
        sa.CheckConstraint(
            "algorithm IN ('touch.v1', 'outcome.v1')",
            name="ck_decision_price_evaluations_algorithm",
        ),
    )
    op.create_index(
        "ix_decision_price_evaluations_lookup",
        "decision_price_evaluations",
        ["user_id", "impulse_id", "kind", "id"],
    )

    op.create_table(
        "decision_manual_prices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(36), nullable=False, unique=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("impulse_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("observed_date", sa.Date(), nullable=False),
        sa.Column("price", _amount_type(), nullable=True),
        sa.Column("currency", sa.String(8), nullable=False),
        sa.Column("touch_result", sa.String(12), nullable=True),
        sa.Column("evaluation_id", sa.Integer(), nullable=True),
        sa.Column("source_note", sa.String(200), nullable=False),
        sa.Column("revision_of_id", sa.Integer(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("withdrawn", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("request_id", sa.String(100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "id",
            "user_id",
            name="uq_decision_manual_prices_owner_graph",
        ),
        sa.UniqueConstraint(
            "id",
            "impulse_id",
            "user_id",
            name="uq_decision_manual_prices_impulse_owner_graph",
        ),
        sa.UniqueConstraint(
            "revision_of_id",
            name="uq_decision_manual_prices_revision_of",
        ),
        sa.ForeignKeyConstraint(
            ["impulse_id", "user_id"],
            ["decision_impulses.id", "decision_impulses.user_id"],
            name="fk_decision_manual_prices_impulse_owner",
        ),
        sa.ForeignKeyConstraint(
            ["evaluation_id", "user_id"],
            ["decision_price_evaluations.id", "decision_price_evaluations.user_id"],
            name="fk_decision_manual_prices_evaluation_owner",
        ),
        sa.ForeignKeyConstraint(
            ["revision_of_id", "impulse_id", "user_id"],
            [
                "decision_manual_prices.id",
                "decision_manual_prices.impulse_id",
                "decision_manual_prices.user_id",
            ],
            name="fk_decision_manual_prices_revision_owner",
        ),
        sa.CheckConstraint(
            "kind IN ('PRICE_OBSERVATION', 'TOUCH_CONFIRMATION')",
            name="ck_decision_manual_prices_kind",
        ),
        sa.CheckConstraint(
            "currency IN ('USD', 'HKD', 'USDT')",
            name="ck_decision_manual_prices_currency",
        ),
        sa.CheckConstraint(
            "touch_result IS NULL OR touch_result IN ('TOUCHED', 'NOT_TOUCHED')",
            name="ck_decision_manual_prices_touch_result",
        ),
        sa.CheckConstraint(
            "length(trim(source_note)) > 0",
            name="ck_decision_manual_prices_source_note",
        ),
        sa.CheckConstraint(
            "price IS NULL OR CAST(price AS NUMERIC) > 0",
            name="ck_decision_manual_prices_price_positive",
        ),
        sa.CheckConstraint(
            "(kind = 'PRICE_OBSERVATION' AND price IS NOT NULL AND touch_result IS NULL) "
            "OR (kind = 'TOUCH_CONFIRMATION' AND touch_result IS NOT NULL)",
            name="ck_decision_manual_prices_kind_payload",
        ),
        sa.CheckConstraint(
            "revision_of_id IS NULL OR length(trim(reason)) > 0",
            name="ck_decision_manual_prices_reason",
        ),
        sa.CheckConstraint(
            "withdrawn = false OR revision_of_id IS NOT NULL",
            name="ck_decision_manual_prices_withdrawn",
        ),
    )
    op.create_index(
        "ix_decision_manual_prices_user_impulse",
        "decision_manual_prices",
        ["user_id", "impulse_id", "id"],
    )

    op.create_table(
        "weekly_checks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(36), nullable=False, unique=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("request_id", sa.String(100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("id", "user_id", name="uq_weekly_checks_owner_graph"),
        sa.UniqueConstraint("user_id", "week_start", name="uq_weekly_checks_user_week"),
        sa.CheckConstraint("ends_at > starts_at", name="ck_weekly_checks_bounds"),
    )
    op.create_index(
        "ix_weekly_checks_user_week_start",
        "weekly_checks",
        ["user_id", "week_start"],
    )

    op.create_table(
        "improvement_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(36), nullable=False, unique=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("origin_weekly_check_id", sa.Integer(), nullable=False),
        sa.Column("request_id", sa.String(100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("id", "user_id", name="uq_improvement_items_owner_graph"),
        sa.ForeignKeyConstraint(
            ["origin_weekly_check_id", "user_id"],
            ["weekly_checks.id", "weekly_checks.user_id"],
            name="fk_improvement_items_weekly_check_owner",
        ),
    )
    op.create_index(
        "ix_improvement_items_user_created",
        "improvement_items",
        ["user_id", "id"],
    )

    op.create_table(
        "improvement_item_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(36), nullable=False, unique=True),
        sa.Column("improvement_item_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("change_kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("text", sa.String(300), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("superseded_by_id", sa.Integer(), nullable=True),
        sa.Column("request_id", sa.String(100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "improvement_item_id",
            "version_no",
            name="uq_improvement_item_versions_no",
        ),
        sa.ForeignKeyConstraint(
            ["improvement_item_id", "user_id"],
            ["improvement_items.id", "improvement_items.user_id"],
            name="fk_improvement_item_versions_head_owner",
        ),
        sa.ForeignKeyConstraint(
            ["superseded_by_id", "user_id"],
            ["improvement_items.id", "improvement_items.user_id"],
            name="fk_improvement_item_versions_superseded_owner",
        ),
        sa.CheckConstraint("version_no >= 1", name="ck_improvement_item_versions_no"),
        sa.CheckConstraint(
            "change_kind IN ('CREATE', 'REVISE', 'SUPERSEDE', 'WITHDRAW')",
            name="ck_improvement_item_versions_change_kind",
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'SUPERSEDED', 'WITHDRAWN')",
            name="ck_improvement_item_versions_status",
        ),
        sa.CheckConstraint(
            "length(trim(text)) > 0",
            name="ck_improvement_item_versions_text",
        ),
        sa.CheckConstraint(
            "change_kind = 'CREATE' OR length(trim(reason)) > 0",
            name="ck_improvement_item_versions_reason",
        ),
        sa.CheckConstraint(
            "(status = 'SUPERSEDED' AND superseded_by_id IS NOT NULL) "
            "OR (status <> 'SUPERSEDED' AND superseded_by_id IS NULL)",
            name="ck_improvement_item_versions_superseded",
        ),
    )
    op.create_index(
        "ix_improvement_item_versions_user_status",
        "improvement_item_versions",
        ["user_id", "status"],
    )

    op.create_table(
        "weekly_check_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(36), nullable=False, unique=True),
        sa.Column("weekly_check_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("change_kind", sa.String(16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("completion_mode", sa.String(16), nullable=False),
        sa.Column("went_well", sa.String(1000), nullable=False, server_default=""),
        sa.Column("recurring_issue", sa.String(1000), nullable=False, server_default=""),
        sa.Column("improvement_id", sa.Integer(), nullable=True),
        sa.Column("summary_snapshot", sa.JSON(), nullable=False),
        sa.Column("request_id", sa.String(100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "weekly_check_id",
            "version_no",
            name="uq_weekly_check_versions_no",
        ),
        sa.ForeignKeyConstraint(
            ["weekly_check_id", "user_id"],
            ["weekly_checks.id", "weekly_checks.user_id"],
            name="fk_weekly_check_versions_head_owner",
        ),
        sa.ForeignKeyConstraint(
            ["improvement_id", "user_id"],
            ["improvement_items.id", "improvement_items.user_id"],
            name="fk_weekly_check_versions_improvement_owner",
        ),
        sa.CheckConstraint("version_no >= 1", name="ck_weekly_check_versions_no"),
        sa.CheckConstraint(
            "change_kind IN ('CREATE', 'REVISE', 'WITHDRAW', 'RESTORE')",
            name="ck_weekly_check_versions_change_kind",
        ),
        sa.CheckConstraint(
            "change_kind = 'CREATE' OR length(trim(reason)) > 0",
            name="ck_weekly_check_versions_reason",
        ),
        sa.CheckConstraint(
            "status IN ('COMPLETED', 'WITHDRAWN')",
            name="ck_weekly_check_versions_status",
        ),
        sa.CheckConstraint(
            "completion_mode IN ('FULL', 'QUICK_NO_CHANGE')",
            name="ck_weekly_check_versions_completion_mode",
        ),
    )
    op.create_index(
        "ix_weekly_check_versions_user_check",
        "weekly_check_versions",
        ["user_id", "weekly_check_id", "version_no"],
    )

    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """CREATE FUNCTION reject_decision_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'Decision journal records are append-only'; END; $$"""
        )
        for table in DECISION_TABLES:
            op.execute(
                f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION reject_decision_mutation()"
            )
    else:
        for table in DECISION_TABLES:
            for action in ("UPDATE", "DELETE"):
                op.execute(
                    f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} "
                    "BEGIN SELECT RAISE(ABORT, 'Decision journal records are append-only'); END"
                )


def downgrade():
    for table in reversed(DECISION_TABLES):
        op.drop_table(table)
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP FUNCTION reject_decision_mutation()")
