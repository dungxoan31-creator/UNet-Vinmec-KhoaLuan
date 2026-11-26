-- SQLite only. Restores the retired empty table after the matching up migration.
BEGIN IMMEDIATE;
CREATE TABLE region_cdss_assessments (
    request_id VARCHAR(36) NOT NULL,
    assignment_request_id VARCHAR(36) NOT NULL,
    study_id VARCHAR(36) NOT NULL,
    image_id VARCHAR(36) NOT NULL,
    review_id VARCHAR(36) NOT NULL,
    region_id VARCHAR(36) NOT NULL,
    review_revision INTEGER NOT NULL,
    mask_sha256 VARCHAR(64) NOT NULL,
    assessment_revision INTEGER NOT NULL,
    vision_findings_json JSON NOT NULL,
    patient_context_json JSON NOT NULL,
    source_caliper_event_id VARCHAR(36),
    source_caliper_revision INTEGER,
    result_json JSON NOT NULL,
    actor_id VARCHAR(64) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (request_id),
    CONSTRAINT ck_region_cdss_revision CHECK (assessment_revision >= 1),
    CONSTRAINT uq_region_cdss_snapshot_revision UNIQUE (assignment_request_id, region_id, assessment_revision),
    FOREIGN KEY(assignment_request_id) REFERENCES region_assignment_batches (request_id) ON DELETE CASCADE,
    FOREIGN KEY(study_id) REFERENCES studies (id) ON DELETE CASCADE,
    FOREIGN KEY(image_id) REFERENCES images (id) ON DELETE CASCADE,
    FOREIGN KEY(review_id) REFERENCES reviews (id) ON DELETE CASCADE,
    FOREIGN KEY(source_caliper_event_id) REFERENCES region_caliper_events (request_id) ON DELETE SET NULL
);
CREATE INDEX ix_region_cdss_history ON region_cdss_assessments (study_id, image_id, region_id, assessment_revision);
COMMIT;
