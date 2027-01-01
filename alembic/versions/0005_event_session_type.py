"""Distinguish overnight camps from other items in the event itinerary."""

from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Give existing rows the SESSION type so their dates and details stay in place.
    op.add_column(
        "event_sessions",
        sa.Column("session_type", sa.String(16), nullable=False, server_default="SESSION"),
    )
    op.create_check_constraint(
        "session_type_valid", "event_sessions", "session_type IN ('SESSION', 'CAMPING')"
    )


def downgrade() -> None:
    # Remove the rule that uses session_type before removing the column.
    op.drop_constraint(op.f("ck_event_sessions_session_type_valid"), "event_sessions", type_="check")
    op.drop_column("event_sessions", "session_type")
