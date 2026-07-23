-- schema/create_readonly_role.sql
-- Run once, manually, as a superuser/admin on the DB.
-- This is the DB-level safety net behind the SQL validator.

CREATE ROLE readonly_user WITH LOGIN PASSWORD 'change_this_password';

GRANT CONNECT ON DATABASE insightsql TO readonly_user;
GRANT USAGE ON SCHEMA public TO readonly_user;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO readonly_user;

-- Ensures any tables created LATER (e.g. after a schema change) also
-- stay read-only for this role, without re-running grants manually.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO readonly_user;