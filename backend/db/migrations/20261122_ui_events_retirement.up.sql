-- SQLite only. Stop all application workers and preserve a consistent backup first.
-- This migration intentionally aborts if any telemetry rows remain.
-- It is offline-only and is not run by application startup.
BEGIN IMMEDIATE;
CREATE TEMP TABLE ui_events_retirement_guard (empty_table INTEGER CHECK (empty_table = 1));
INSERT INTO ui_events_retirement_guard
SELECT NOT EXISTS (SELECT 1 FROM ui_events);
DROP TABLE ui_events;
DROP TABLE ui_events_retirement_guard;
COMMIT;
