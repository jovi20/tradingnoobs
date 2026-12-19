"""Stage 2 Finhub position research links and post-market execution checks.

Revision ID: g3b4c5d6e7f8
Revises: f2a3b4c5d6e7
"""
from alembic import op
import sqlalchemy as sa

revision = 'g3b4c5d6e7f8'
down_revision = 'f2a3b4c5d6e7'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'position_research_links',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('public_id', sa.String(36), nullable=False, unique=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('trading_position_id', sa.Integer(), sa.ForeignKey('trading_positions.id'), nullable=False),
        sa.Column('position_event_id', sa.Integer(), sa.ForeignKey('position_events.id'), nullable=True),
        sa.Column('source_system', sa.String(20), nullable=False, server_default='FINHUB'),
        sa.Column('brief_id', sa.String(80), nullable=False),
        sa.Column('brief_date', sa.String(10), nullable=False),
        sa.Column('coverage_date', sa.String(10), nullable=True),
        sa.Column('source_revision', sa.String(64), nullable=True),
        sa.Column('brief_title', sa.String(300), nullable=False),
        sa.Column('archive_url', sa.String(500), nullable=False),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('excerpt', sa.Text(), nullable=False),
        sa.Column('locator', sa.String(160), nullable=False, server_default=''),
        sa.Column('personal_plan', sa.Text(), nullable=False, server_default=''),
        sa.Column('timing_status', sa.String(32), nullable=False, server_default='UNKNOWN_TIMING'),
        sa.Column('is_plan_retroactive', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('target_trade_time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('linked_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("source_system = 'FINHUB'", name='ck_research_link_source_system'),
        sa.CheckConstraint(
            "timing_status IN ('AVAILABLE_BEFORE_TRADE', 'RETROACTIVE', 'UNKNOWN_TIMING')",
            name='ck_research_link_timing_status',
        ),
    )
    op.create_index('ix_research_links_user_position', 'position_research_links', ['user_id', 'trading_position_id', 'created_at'])
    op.create_index('ix_research_links_user_brief', 'position_research_links', ['user_id', 'brief_id', 'created_at'])

    op.create_table(
        'research_execution_checks',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('public_id', sa.String(36), nullable=False, unique=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('source_system', sa.String(20), nullable=False, server_default='FINHUB'),
        sa.Column('brief_id', sa.String(80), nullable=False),
        sa.Column('brief_date', sa.String(10), nullable=False),
        sa.Column('coverage_date', sa.String(10), nullable=True),
        sa.Column('source_revision', sa.String(64), nullable=True),
        sa.Column('subject_label', sa.String(80), nullable=False, server_default=''),
        sa.Column('excerpt', sa.Text(), nullable=False),
        sa.Column('personal_plan', sa.Text(), nullable=False, server_default=''),
        sa.Column('plan_timing', sa.String(32), nullable=False, server_default='POST_HOC'),
        sa.Column('execution_status', sa.String(32), nullable=False),
        sa.Column('reflection_note', sa.Text(), nullable=False, server_default=''),
        sa.Column('next_improvement', sa.Text(), nullable=False, server_default=''),
        sa.Column('linked_position_public_ids', sa.JSON(), nullable=False),
        sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("source_system = 'FINHUB'", name='ck_exec_check_source_system'),
        sa.CheckConstraint("plan_timing IN ('PRE_TRADE', 'POST_HOC')", name='ck_exec_check_plan_timing'),
        sa.CheckConstraint(
            "execution_status IN ('FOLLOWED', 'NO_ACTION_PLANNED', 'DEVIATED', 'ADJUSTED_WITH_REASON', 'MISSED_EXECUTION', 'INSUFFICIENT_EVIDENCE')",
            name='ck_exec_check_execution_status',
        ),
    )
    op.create_index('ix_exec_checks_user_brief', 'research_execution_checks', ['user_id', 'brief_id', 'checked_at'])


def downgrade():
    op.drop_index('ix_exec_checks_user_brief', table_name='research_execution_checks')
    op.drop_table('research_execution_checks')
    op.drop_index('ix_research_links_user_brief', table_name='position_research_links')
    op.drop_index('ix_research_links_user_position', table_name='position_research_links')
    op.drop_table('position_research_links')
