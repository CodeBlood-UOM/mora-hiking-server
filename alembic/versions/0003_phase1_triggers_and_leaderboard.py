"""Add Phase 1 triggers and leaderboard view

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-16
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPDATED_AT_TABLES = ("users", "member_profiles", "memberships", "event_routes")


def upgrade() -> None:
    for table in UPDATED_AT_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_set_updated_at
            BEFORE UPDATE ON {table}
            FOR EACH ROW
            EXECUTE FUNCTION set_updated_at();
            """
        )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION enforce_max_two_hospitals_per_event()
        RETURNS TRIGGER AS $$
        DECLARE
            hospital_count INTEGER;
        BEGIN
            PERFORM pg_advisory_xact_lock(hashtext('hospital_contacts:' || NEW.event_id::text));
            SELECT COUNT(*) INTO hospital_count
            FROM hospital_contacts
            WHERE event_id = NEW.event_id;

            IF hospital_count > 2 THEN
                RAISE EXCEPTION 'An event cannot have more than 2 hospital contacts (event_id=%)', NEW.event_id;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_hospital_contacts_max_two
        AFTER INSERT OR UPDATE OF event_id ON hospital_contacts
        DEFERRABLE INITIALLY IMMEDIATE
        FOR EACH ROW
        EXECUTE FUNCTION enforce_max_two_hospitals_per_event();
        """
    )

    op.execute(
        """
        CREATE VIEW leaderboard AS
        SELECT
            u.user_id,
            u.full_name,
            SUM(pe.points_awarded) AS total_points,
            DENSE_RANK() OVER (ORDER BY SUM(pe.points_awarded) DESC) AS rank
        FROM users u
        JOIN achievements a ON a.user_id = u.user_id AND a.achievement_status = 'APPROVED'
        JOIN point_entries pe ON pe.achievement_id = a.achievement_id AND pe.entry_status = 'ACTIVE'
        GROUP BY u.user_id, u.full_name
        HAVING SUM(pe.points_awarded) > 0;
        """
    )


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS leaderboard;")
    op.execute("DROP TRIGGER IF EXISTS trg_hospital_contacts_max_two ON hospital_contacts;")
    op.execute("DROP FUNCTION IF EXISTS enforce_max_two_hospitals_per_event();")
    for table in reversed(UPDATED_AT_TABLES):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_set_updated_at ON {table};")
