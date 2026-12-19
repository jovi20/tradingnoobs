"""PJ-002 append-only manual account valuations.

Revision ID: f2a3b4c5d6e7
Revises: e1f2a3b4c5d6
"""
from alembic import op
import sqlalchemy as sa

revision = 'f2a3b4c5d6e7'
down_revision = 'e1f2a3b4c5d6'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'account_valuation_snapshots',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('public_id', sa.String(36), nullable=False, unique=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('account_id', sa.Integer(), nullable=False),
        sa.Column('amount', sa.Numeric(20, 8).with_variant(sa.String(32), 'sqlite'), nullable=False),
        sa.Column('currency', sa.String(8), nullable=False),
        sa.Column('as_of', sa.DateTime(timezone=True), nullable=False),
        sa.Column('source', sa.String(20), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('revision_of_id', sa.Integer(), nullable=True),
        sa.Column('revision_reason', sa.Text(), nullable=False),
        sa.Column('request_id', sa.String(100), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('id', 'account_id', 'user_id', name='uq_valuation_owner_graph'),
        sa.UniqueConstraint('revision_of_id', name='uq_valuation_revision'),
        sa.ForeignKeyConstraint(['account_id', 'user_id'], ['trading_accounts.id', 'trading_accounts.user_id'], name='fk_valuation_account_owner'),
        sa.ForeignKeyConstraint(['revision_of_id', 'account_id', 'user_id'], ['account_valuation_snapshots.id', 'account_valuation_snapshots.account_id', 'account_valuation_snapshots.user_id'], name='fk_valuation_revision_owner'),
        sa.CheckConstraint("currency IN ('USD', 'HKD', 'USDT')", name='ck_valuation_currency'),
        sa.CheckConstraint("source = 'MANUAL'", name='ck_valuation_source'),
        sa.CheckConstraint('CAST(amount AS NUMERIC) BETWEEN -999999999999.99999999 AND 999999999999.99999999', name='ck_valuation_amount'),
        sa.CheckConstraint('revision_of_id IS NULL OR length(trim(revision_reason)) > 0', name='ck_valuation_revision_reason'),
    )
    op.create_index('ix_valuation_account_time', 'account_valuation_snapshots', ['account_id', 'as_of', 'id'])
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("""CREATE FUNCTION reject_valuation_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Account valuation snapshots are append-only'; END; $$""")
        op.execute('CREATE TRIGGER valuation_append_only BEFORE UPDATE OR DELETE ON account_valuation_snapshots FOR EACH ROW EXECUTE FUNCTION reject_valuation_mutation()')
    else:
        for action in ('UPDATE', 'DELETE'):
            op.execute(f"CREATE TRIGGER valuation_no_{action.lower()} BEFORE {action} ON account_valuation_snapshots BEGIN SELECT RAISE(ABORT, 'Account valuation snapshots are append-only'); END")


def downgrade():
    op.drop_table('account_valuation_snapshots')
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('DROP FUNCTION reject_valuation_mutation()')
