-- SQLite only. Stop all application workers and take a consistent backup first (Connection.backup()).
-- Retires region_cdss_assessments: no router, service or UI writes it. Aborts if any row remains.
-- Offline-only; not run by application startup.
BEGIN IMMEDIATE;
CREATE TEMP TABLE region_cdss_retirement_guard (empty_table INTEGER CHECK (empty_table = 1));
INSERT INTO region_cdss_retirement_guard
SELECT NOT EXISTS (SELECT 1 FROM region_cdss_assessments);
DROP TABLE region_cdss_assessments;
DROP TABLE region_cdss_retirement_guard;
COMMIT;
