-- Apply as the migration owner in a dedicated database after db-upgrade.
-- Provision reviewer_web separately. Use a non-owner role with no inherited grants.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO reviewer_web;
GRANT SELECT ON schema_migrations, accounts TO reviewer_web;
GRANT UPDATE (subject) ON accounts TO reviewer_web;
GRANT SELECT, INSERT, DELETE ON sessions TO reviewer_web;
GRANT SELECT, INSERT, UPDATE, DELETE ON limits, attempts TO reviewer_web;
GRANT SELECT, INSERT, UPDATE ON questions, grading_jobs TO reviewer_web;
GRANT SELECT, INSERT ON submissions TO reviewer_web;
