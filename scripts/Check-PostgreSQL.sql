-- Read-only inventory for the two local Mora Hiking project databases.
-- Run with psql, starting in the postgres database.
\set ON_ERROR_STOP on
\pset pager off
\pset footer off
BEGIN READ ONLY;
SELECT current_setting('server_version') AS "PostgreSQL version", inet_server_port() AS "Port";
SELECT EXISTS (SELECT FROM pg_database WHERE datname = 'mora_hiking_club') AS has_club,
       EXISTS (SELECT FROM pg_database WHERE datname = 'mora_hiking') AS has_prototype
\gset
SELECT project.name AS "Project database",
       CASE WHEN d.datname IS NULL THEN 'Missing' ELSE 'Found' END AS "Status"
FROM (VALUES ('mora_hiking_club'), ('mora_hiking')) AS project(name)
LEFT JOIN pg_database d ON d.datname = project.name;
COMMIT;

\if :has_prototype
\connect mora_hiking
BEGIN READ ONLY;
\qecho Prototype database - mora_hiking
SELECT schemaname AS "Schema", tablename AS "Table"
FROM pg_tables
WHERE schemaname NOT IN ('pg_catalog','information_schema') AND schemaname !~ '^pg_'
ORDER BY schemaname, tablename;
COMMIT;
\endif

\if :has_club
\connect mora_hiking_club
BEGIN READ ONLY;
\qecho Shared database - mora_hiking_club
WITH expected(name, phase) AS (
  VALUES
    ('users', 1),
    ('roles', 1),
    ('user_roles', 1),
    ('member_profiles', 1),
    ('membership_categories', 1),
    ('memberships', 1),
    ('membership_fees', 1),
    ('membership_payments', 1),
    ('notifications', 1),
    ('events', 1),
    ('event_routes', 1),
    ('event_participants', 1),
    ('event_contacts', 1),
    ('hospital_contacts', 1),
    ('gallery_albums', 1),
    ('media_items', 1),
    ('achievements', 1),
    ('point_rules', 1),
    ('achievement_evidence', 1),
    ('achievement_reviews', 1),
    ('point_entries', 1),
    ('password_reset_tokens', 2),
    ('membership_history', 2),
    ('membership_notification_rules', 2),
    ('event_payments', 2),
    ('participation_confirmation_requests', 2),
    ('event_sessions', 2),
    ('event_posts', 2),
    ('event_post_shares', 2),
    ('award_ceremonies', 2),
    ('award_categories', 2),
    ('award_nominations', 2),
    ('award_winners', 2),
    ('appreciation_tokens', 2),
    ('ceremony_schedule_items', 2),
    ('ceremony_invitations', 2),
    ('competitions', 2),
    ('competition_entries', 2),
    ('votes', 2),
    ('competition_results', 2),
    ('winner_announcements', 2),
    ('media_share_activities', 2)
), actual AS (
    SELECT relname::text AS name
    FROM pg_class
    WHERE relnamespace = 'public'::regnamespace
      AND relkind IN ('r','p')
      AND relname <> 'alembic_version'
)
SELECT coalesce(e.phase::text, '-') AS "Phase",
       coalesce(e.name,a.name) AS "Table",
       CASE WHEN a.name IS NULL THEN 'Missing'
            WHEN e.name IS NULL THEN 'Extra'
            ELSE 'Found' END AS "Status"
FROM expected e FULL JOIN actual a ON e.name = a.name
ORDER BY e.phase, coalesce(e.name,a.name);
SELECT count(*) FILTER (WHERE relkind IN ('r','p') AND relname <> 'alembic_version') AS "Public tables",
       count(*) FILTER (WHERE relkind = 'v' AND relname = 'leaderboard') AS "Leaderboard views"
FROM pg_class
WHERE relnamespace = 'public'::regnamespace;
\qecho Expected after Phase 1 - 21 tables and 1 leaderboard view.
\qecho Expected after Phase 2 - 42 tables and 1 leaderboard view.
COMMIT;
\endif
\qecho Check complete.
