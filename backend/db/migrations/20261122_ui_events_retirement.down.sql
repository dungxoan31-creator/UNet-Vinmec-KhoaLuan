-- SQLite only. Restores the retired empty telemetry schema after the matching up migration.
BEGIN IMMEDIATE;
CREATE TABLE ui_events (
    id VARCHAR(36) NOT NULL,
    case_id VARCHAR(36),
    user_id VARCHAR(64) NOT NULL,
    event_type VARCHAR(50) NOT NULL,
    payload_json JSON,
    t_ms FLOAT NOT NULL,
    created_at DATETIME,
    PRIMARY KEY (id),
    FOREIGN KEY(case_id) REFERENCES studies (id)
);
CREATE INDEX ix_ui_events_case_id ON ui_events (case_id);
CREATE INDEX ix_ui_events_user_id ON ui_events (user_id);
CREATE INDEX ix_ui_events_event_type ON ui_events (event_type);
CREATE INDEX ix_ui_events_t_ms ON ui_events (t_ms);
CREATE INDEX ix_ui_events_created_at ON ui_events (created_at);
COMMIT;
