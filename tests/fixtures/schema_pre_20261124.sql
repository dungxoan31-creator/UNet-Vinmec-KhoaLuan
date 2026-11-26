-- Schema (DDL only, no data) of the operational SQLite database before the 2026-11-24
-- normalization. Used by tests/test_schema_normalization_20261124.py as the legacy shape.
CREATE TABLE "active_learning_queue" (
	review_id VARCHAR(36) NOT NULL, 
	sample JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (review_id), 
	FOREIGN KEY(review_id) REFERENCES reviews (id) ON DELETE CASCADE
);
CREATE TABLE audit_logs (
	id INTEGER NOT NULL, 
	entity_name VARCHAR(50) NOT NULL, 
	entity_id VARCHAR(36) NOT NULL, 
	action_type VARCHAR(50) NOT NULL, 
	actor_id VARCHAR(64) NOT NULL, 
	details JSON, 
	timestamp DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE auth_rate_limits (
	subject_key VARCHAR(64) NOT NULL, 
	window_started_at DATETIME NOT NULL, 
	attempt_count INTEGER NOT NULL, 
	PRIMARY KEY (subject_key)
);
CREATE TABLE case_leases (
	study_id VARCHAR(36) NOT NULL, 
	owner_user_id VARCHAR(36) NOT NULL, 
	tab_id VARCHAR(128) NOT NULL, 
	page_instance_id VARCHAR(128) NOT NULL, 
	token_hash VARCHAR(64) NOT NULL, 
	acquired_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	PRIMARY KEY (study_id), 
	FOREIGN KEY(study_id) REFERENCES studies (id) ON DELETE CASCADE, 
	FOREIGN KEY(owner_user_id) REFERENCES users (id) ON DELETE CASCADE, 
	UNIQUE (token_hash)
);
CREATE TABLE facilities (
	id VARCHAR(36) NOT NULL, 
	facility_code VARCHAR(32) NOT NULL, 
	name VARCHAR(128) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	config JSON, 
	created_at DATETIME, 
	PRIMARY KEY (id)
);
CREATE TABLE hitl_events (
	id VARCHAR(36) NOT NULL, 
	event_id VARCHAR(36) NOT NULL, 
	session_id VARCHAR(36) NOT NULL, 
	task_id VARCHAR(36) NOT NULL, 
	image_id VARCHAR(36) NOT NULL, 
	prediction_id VARCHAR(36), 
	seq INTEGER NOT NULL, 
	event_type VARCHAR(50) NOT NULL, 
	client_utc VARCHAR(50) NOT NULL, 
	elapsed_ms FLOAT NOT NULL, 
	session_elapsed_ms FLOAT NOT NULL, 
	payload_hash VARCHAR(64) NOT NULL, 
	payload JSON, 
	actor_id VARCHAR(64) NOT NULL, 
	received_at DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_session_task_seq UNIQUE (session_id, task_id, seq), 
	CONSTRAINT ck_hitl_events_event_type CHECK (event_type IN ('CLEAR_MASK', 'CONFIRM_ACK', 'CONFIRM_ATTEMPT', 'CONFIRM_SUCCEEDED', 'CORRECTION_START', 'EDIT_COMMITTED', 'EXPORT_FAILED', 'EXPORT_SUCCEEDED', 'INFERENCE_END', 'INFERENCE_FAILED', 'INFERENCE_START', 'PAUSE', 'PREDICTION_VIEWED', 'REDO', 'RESET_AI', 'RESUME', 'SAVE_FAILED', 'SESSION_ABORTED', 'SESSION_START', 'UNDO')), 
	CONSTRAINT fk_hitl_events_image FOREIGN KEY(image_id) REFERENCES images (id), 
	CONSTRAINT fk_hitl_events_prediction_image FOREIGN KEY(prediction_id, image_id) REFERENCES predictions (id, image_id), 
	FOREIGN KEY(session_id) REFERENCES hitl_sessions (id)
);
CREATE TABLE hitl_sessions (
	id VARCHAR(36) NOT NULL, 
	study_id VARCHAR(36) NOT NULL, 
	actor_id VARCHAR(64) NOT NULL, 
	participant_code VARCHAR(64) NOT NULL, 
	participant_role VARCHAR(30) NOT NULL, 
	data_origin VARCHAR(30) NOT NULL, 
	status VARCHAR(30) NOT NULL, 
	review_batch_id VARCHAR(36), 
	created_at DATETIME, 
	completed_at DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_hitl_sessions_participant_role CHECK (participant_role IN ('clinician', 'technical_tester')), 
	CONSTRAINT ck_hitl_sessions_data_origin CHECK (data_origin IN ('demo', 'live', 'technical_fixture')), 
	CONSTRAINT ck_hitl_sessions_status CHECK (status IS NOT NULL AND status IN ('ABORTED', 'ACTIVE', 'COMPLETED', 'INCOMPLETE', 'IN_PROGRESS')), 
	FOREIGN KEY(study_id) REFERENCES studies (id), 
	FOREIGN KEY(review_batch_id) REFERENCES review_batches (id)
);
CREATE TABLE "images" (
	id VARCHAR(36) NOT NULL, 
	study_id VARCHAR(36) NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	laterality VARCHAR(1), 
	raw_path VARCHAR(500) NOT NULL, 
	source_content_sha256 VARCHAR(64), 
	upload_idempotency_key_digest VARCHAR(64), 
	upload_idempotency_request_digest VARCHAR(64), 
	quality_status VARCHAR(24) DEFAULT 'PENDING_REVIEW' NOT NULL, 
	quality_reason VARCHAR(240), 
	replaces_image_id VARCHAR(36), 
	width INTEGER, 
	height INTEGER, 
	pixel_spacing_mm FLOAT, 
	calibration_source VARCHAR(16), 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_images_quality_status CHECK (quality_status IN ('PENDING_REVIEW', 'ACCEPTED', 'NEEDS_REUPLOAD', 'REJECTED')), 
	CONSTRAINT ck_images_laterality_lr CHECK (laterality IS NULL OR laterality IN ('R', 'L')), 
	CONSTRAINT uq_study_source_content_sha256 UNIQUE (study_id, source_content_sha256), 
	FOREIGN KEY(replaces_image_id) REFERENCES images (id), 
	FOREIGN KEY(study_id) REFERENCES studies (id)
);
CREATE TABLE manual_mask_drafts (
	id VARCHAR(36) NOT NULL, 
	request_id VARCHAR(36) NOT NULL, 
	study_id VARCHAR(36) NOT NULL, 
	image_id VARCHAR(36) NOT NULL, 
	revision INTEGER NOT NULL, 
	expected_revision INTEGER NOT NULL, 
	actor_user_id VARCHAR(36) NOT NULL, 
	provenance VARCHAR(32) NOT NULL, 
	mask_rle JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_manual_mask_drafts_study_image_revision UNIQUE (study_id, image_id, revision), 
	CONSTRAINT uq_manual_mask_drafts_request_id UNIQUE (request_id), 
	CONSTRAINT ck_manual_mask_drafts_revision_positive CHECK (revision >= 1), 
	CONSTRAINT ck_manual_mask_drafts_expected_revision_nonnegative CHECK (expected_revision >= 0), 
	CONSTRAINT ck_manual_mask_drafts_manual_only CHECK (provenance = 'MANUAL_NO_AI'), 
	FOREIGN KEY(study_id) REFERENCES studies (id), 
	FOREIGN KEY(image_id) REFERENCES images (id), 
	FOREIGN KEY(actor_user_id) REFERENCES users (id)
);
CREATE TABLE notifications (
	id VARCHAR(36) NOT NULL, 
	recipient_id VARCHAR(36) NOT NULL, 
	facility_id VARCHAR(36), 
	study_id VARCHAR(36), 
	event_type VARCHAR(50) NOT NULL, 
	title VARCHAR(255) NOT NULL, 
	message TEXT NOT NULL, 
	is_read BOOLEAN NOT NULL, 
	read_at DATETIME, 
	created_at DATETIME NOT NULL, 
	dedup_key VARCHAR(128), 
	PRIMARY KEY (id), 
	FOREIGN KEY(recipient_id) REFERENCES users (id), 
	FOREIGN KEY(facility_id) REFERENCES facilities (id), 
	FOREIGN KEY(study_id) REFERENCES studies (id)
);
CREATE TABLE patient_directory (
	id VARCHAR(36) NOT NULL, 
	facility_id VARCHAR(36) NOT NULL, 
	display_name VARCHAR(120) NOT NULL, 
	birth_year INTEGER, 
	version INTEGER DEFAULT '1' NOT NULL, 
	is_active BOOLEAN DEFAULT 'true' NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, patient_code VARCHAR(32), birth_date VARCHAR(10), nationality VARCHAR(60), phone VARCHAR(13), gender VARCHAR(10) NOT NULL DEFAULT 'female', national_id_hmac VARCHAR(64), received_by_id VARCHAR(36) REFERENCES users(id), 
	PRIMARY KEY (id), 
	FOREIGN KEY(facility_id) REFERENCES facilities (id)
);
CREATE TABLE patients (
	id VARCHAR(36) NOT NULL, 
	anonymized_pid VARCHAR(64) NOT NULL, 
	source_pid_hmac VARCHAR(64), 
	pid_hmac_key_id VARCHAR(64), 
	age_bucket VARCHAR(20), 
	menopausal_status VARCHAR(20), 
	created_at DATETIME, legacy_source_pid_hmac VARCHAR(64), pid_hmac_scope_version INTEGER NOT NULL DEFAULT 0, facility_id VARCHAR(36) REFERENCES facilities(id), 
	PRIMARY KEY (id), 
	UNIQUE (anonymized_pid), 
	UNIQUE (source_pid_hmac)
);
CREATE TABLE pending_file_deletions (
	id VARCHAR(36) NOT NULL, 
	relative_path VARCHAR(500) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
);
CREATE TABLE pending_google_identity_links (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	google_subject VARCHAR(255) NOT NULL, 
	email VARCHAR(254) NOT NULL, 
	status VARCHAR(16) DEFAULT 'PENDING' NOT NULL, 
	created_at DATETIME NOT NULL, 
	reviewed_at DATETIME, 
	reviewed_by_user_id VARCHAR(36), 
	PRIMARY KEY (id), 
	CONSTRAINT uq_pending_google_identity_subject UNIQUE (google_subject), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(reviewed_by_user_id) REFERENCES users (id)
);
CREATE TABLE predictions (
	id VARCHAR(36) NOT NULL, 
	image_id VARCHAR(36) NOT NULL, 
	model_version VARCHAR(100), 
	inference_time_ms INTEGER, 
	confidence_score FLOAT, 
	iqa_score FLOAT, 
	raw_mask_rle JSON NOT NULL, 
	measurements JSON NOT NULL, 
	provenance_json JSON, 
	uncertainty_map_png BLOB, 
	idempotency_key_digest VARCHAR(64), 
	idempotency_request_digest VARCHAR(64), 
	response_extras_json JSON, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_prediction_id_image UNIQUE (id, image_id), 
	FOREIGN KEY(image_id) REFERENCES images (id)
);
CREATE TABLE region_assignment_batches (
	request_id VARCHAR(36) NOT NULL, 
	study_id VARCHAR(36) NOT NULL, 
	image_id VARCHAR(36) NOT NULL, 
	review_id VARCHAR(36) NOT NULL, 
	actor_id VARCHAR(64) NOT NULL, 
	request_hash VARCHAR(64) NOT NULL, 
	review_revision INTEGER NOT NULL, 
	response_json JSON NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (request_id), 
	FOREIGN KEY(study_id) REFERENCES studies (id) ON DELETE CASCADE, 
	FOREIGN KEY(image_id) REFERENCES images (id) ON DELETE CASCADE, 
	FOREIGN KEY(review_id) REFERENCES reviews (id) ON DELETE CASCADE
);
CREATE TABLE region_caliper_events (
	request_id VARCHAR(36) NOT NULL, 
	assignment_request_id VARCHAR(36) NOT NULL, 
	study_id VARCHAR(36) NOT NULL, 
	image_id VARCHAR(36) NOT NULL, 
	review_id VARCHAR(36) NOT NULL, 
	region_id VARCHAR(36) NOT NULL, 
	review_revision INTEGER NOT NULL, 
	mask_sha256 VARCHAR(64) NOT NULL, 
	label VARCHAR(2) NOT NULL, 
	measurement_revision INTEGER NOT NULL, 
	coordinate_space VARCHAR(40) NOT NULL, 
	points_json JSON NOT NULL, 
	source_width INTEGER NOT NULL, 
	source_height INTEGER NOT NULL, 
	diameter_px FLOAT NOT NULL, 
	diameter_mm FLOAT, 
	pixel_spacing_mm FLOAT, 
	calibration_source VARCHAR(16) NOT NULL, 
	calibration_hash VARCHAR(64) NOT NULL, 
	actor_id VARCHAR(64) NOT NULL, 
	request_hash VARCHAR(64) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (request_id), 
	CONSTRAINT ck_region_caliper_label CHECK (label IN ('D1', 'D2')), 
	CONSTRAINT ck_region_caliper_revision CHECK (measurement_revision >= 1), 
	CONSTRAINT ck_region_caliper_calibration_source CHECK (calibration_source IN ('NONE', 'UNKNOWN', 'MANUAL', 'DICOM')), 
	CONSTRAINT uq_region_caliper_snapshot_revision UNIQUE (assignment_request_id, region_id, label, measurement_revision), 
	FOREIGN KEY(assignment_request_id) REFERENCES region_assignment_batches (request_id) ON DELETE CASCADE, 
	FOREIGN KEY(study_id) REFERENCES studies (id) ON DELETE CASCADE, 
	FOREIGN KEY(image_id) REFERENCES images (id) ON DELETE CASCADE, 
	FOREIGN KEY(review_id) REFERENCES reviews (id) ON DELETE CASCADE
);
CREATE TABLE review_batches (
	id VARCHAR(36) NOT NULL, 
	request_id VARCHAR(36) NOT NULL, 
	actor_id VARCHAR(64) NOT NULL, 
	study_id VARCHAR(36) NOT NULL, 
	request_hash VARCHAR(64) NOT NULL, 
	response_json JSON NOT NULL, 
	created_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(study_id) REFERENCES studies (id)
);
CREATE TABLE reviews (
	id VARCHAR(36) NOT NULL, 
	image_id VARCHAR(36) NOT NULL, 
	prediction_id VARCHAR(36), 
	doctor_id VARCHAR(64), 
	doctor_action VARCHAR(30), 
	verified_mask_rle JSON NOT NULL, 
	max_diameter_mm FLOAT, 
	ortho_diameter_mm FLOAT, 
	total_area_cm2 FLOAT, 
	lesion_type VARCHAR(100), 
	clinical_notes TEXT, 
	time_spent_seconds INTEGER, 
	hitl_feedback JSON, 
	is_official_ground_truth BOOLEAN, 
	created_at DATETIME, ground_truth_confirmed_by VARCHAR(36) REFERENCES users(id), ground_truth_confirmed_at DATETIME, ground_truth_mask_sha256 VARCHAR(64), 
	PRIMARY KEY (id), 
	CONSTRAINT ck_reviews_doctor_action CHECK (doctor_action IS NOT NULL AND doctor_action IN ('ACCEPTED_RAW', 'MODIFIED', 'REJECTED_ALL')), 
	CONSTRAINT fk_reviews_prediction_image FOREIGN KEY(prediction_id, image_id) REFERENCES predictions (id, image_id), 
	FOREIGN KEY(image_id) REFERENCES images (id)
);
CREATE TABLE "studies" (
	id VARCHAR(36) NOT NULL, 
	patient_id VARCHAR(36), 
	visit_no VARCHAR(6), 
	idempotency_key_digest VARCHAR(64), 
	idempotency_request_digest VARCHAR(64), 
	study_date VARCHAR(20) NOT NULL, 
	report_status VARCHAR(30) NOT NULL, 
	device_vendor VARCHAR(50), 
	probe_type VARCHAR(50), 
	ovary_side VARCHAR(10) NOT NULL, 
	contralateral_status VARCHAR(30) NOT NULL, 
	clinical_indication TEXT, 
	review_revision INTEGER NOT NULL, 
	facility_id VARCHAR(36), 
	assignee_id VARCHAR(36), 
	created_at DATETIME, patient_directory_id VARCHAR(36) REFERENCES patient_directory(id), patient_age VARCHAR(20), is_demo BOOLEAN NOT NULL DEFAULT false, menopausal_status VARCHAR(10), legacy_visit_id VARCHAR(36), legacy_visit_code VARCHAR(32), legacy_visit_created_at TIMESTAMP, visit_updated_at TIMESTAMP, status VARCHAR(30) NOT NULL DEFAULT 'WAITING' CONSTRAINT ck_studies_exam_status CHECK (status IN ('COMPLETED', 'IN_PROGRESS', 'WAITING')), 
	PRIMARY KEY (id), 
	CONSTRAINT ck_studies_status CHECK (report_status IS NOT NULL AND report_status IN ('ANALYZED', 'APPROVED', 'LOCKED', 'PARTIALLY_REVIEWED', 'PENDING', 'REVIEWED', 'SIGNED_PRELIM')), 
	CONSTRAINT ck_studies_ovary_side CHECK (ovary_side IS NOT NULL AND ovary_side IN ('BOTH', 'LEFT', 'RIGHT', 'UNKNOWN')), 
	CONSTRAINT ck_studies_contralateral_status CHECK (contralateral_status IS NOT NULL AND contralateral_status IN ('NORMAL', 'NOT_VISUALIZED', 'SURGICALLY_ABSENT', 'SUSPECTED', 'UNKNOWN')), 
	FOREIGN KEY(patient_id) REFERENCES patients (id), 
	FOREIGN KEY(facility_id) REFERENCES facilities (id), 
	FOREIGN KEY(assignee_id) REFERENCES users (id)
);
CREATE TABLE user_role_grants (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	role VARCHAR(20) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_user_role_grants_user_role UNIQUE (user_id, role), 
	CONSTRAINT ck_user_role_grants_canonical_role CHECK (role IN ('ADMIN', 'DOCTOR')), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
);
CREATE TABLE users (
	id VARCHAR(36) NOT NULL, 
	username VARCHAR(50) NOT NULL, 
	email VARCHAR(254), 
	email_verified BOOLEAN DEFAULT '0' NOT NULL, 
	password_hash VARCHAR(255), 
	full_name VARCHAR(100) NOT NULL, 
	role VARCHAR(20), 
	department VARCHAR(100), 
	title VARCHAR(50), 
	hospital VARCHAR(100), 
	facility_id VARCHAR(36), 
	avatar VARCHAR(255), 
	is_active BOOLEAN, 
	must_change_password BOOLEAN NOT NULL, 
	token_version INTEGER, 
	tokens_revoked_at DATETIME, 
	created_at DATETIME, is_global_admin BOOLEAN DEFAULT 0, google_subject VARCHAR(255), 
	PRIMARY KEY (id), 
	UNIQUE (username), 
	FOREIGN KEY(facility_id) REFERENCES facilities (id)
);
CREATE TABLE visit_number_sequences (
	id INTEGER NOT NULL, 
	next_value INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_visit_number_sequence_singleton CHECK (id = 1), 
	CONSTRAINT ck_visit_number_sequence_range CHECK (next_value BETWEEN 1 AND 1000000)
);
CREATE INDEX ix_audit_logs_entity_history ON audit_logs (entity_name, entity_id, timestamp, id);
CREATE INDEX ix_auth_rate_limits_window ON auth_rate_limits (window_started_at);
CREATE INDEX ix_case_leases_expires_at ON case_leases (expires_at);
CREATE UNIQUE INDEX ix_facilities_facility_code ON facilities (facility_code);
CREATE UNIQUE INDEX ix_hitl_events_event_id ON hitl_events (event_id);
CREATE INDEX ix_hitl_events_session_id ON hitl_events (session_id);
CREATE INDEX ix_hitl_events_task_id ON hitl_events (task_id);
CREATE INDEX ix_hitl_sessions_study_id ON hitl_sessions (study_id);
CREATE INDEX ix_images_replaces_image_id ON images (replaces_image_id);
CREATE UNIQUE INDEX ix_notifications_dedup_key ON notifications (dedup_key);
CREATE INDEX ix_notifications_recipient_id ON notifications (recipient_id);
CREATE INDEX ix_patient_directory_facility_id ON patient_directory (facility_id);
CREATE UNIQUE INDEX ix_patient_directory_patient_code ON patient_directory (patient_code);
CREATE INDEX ix_pending_file_deletions_relative_path ON pending_file_deletions (relative_path);
CREATE INDEX ix_pending_google_identity_links_user_id ON pending_google_identity_links (user_id);
CREATE INDEX ix_predictions_image_created ON predictions(image_id, created_at);
CREATE INDEX ix_region_assignment_batches_image_id ON region_assignment_batches (image_id);
CREATE INDEX ix_region_assignment_batches_study_id ON region_assignment_batches (study_id);
CREATE INDEX ix_region_caliper_latest ON region_caliper_events (study_id, image_id, assignment_request_id, region_id, label, measurement_revision);
CREATE UNIQUE INDEX ix_review_batches_request_id ON review_batches (request_id);
CREATE INDEX ix_reviews_image_created ON reviews(image_id, created_at);
CREATE INDEX ix_studies_facility_assignee_status ON studies (facility_id, assignee_id, status);
CREATE INDEX ix_studies_facility_status_created ON studies (facility_id, status, created_at);
CREATE INDEX ix_users_created_at ON users(created_at);
CREATE INDEX ix_users_department ON users(department);
CREATE INDEX ix_users_facility_id ON users(facility_id);
CREATE INDEX ix_users_full_name ON users(full_name);
CREATE INDEX ix_users_is_active ON users(is_active);
CREATE INDEX ix_users_role ON users(role);
CREATE UNIQUE INDEX uq_images_upload_idempotency_key_digest ON images (upload_idempotency_key_digest);
CREATE UNIQUE INDEX uq_patient_facility_legacy_source_pid_hmac ON patients(facility_id, legacy_source_pid_hmac);
CREATE UNIQUE INDEX uq_patient_facility_source_pid_hmac ON patients(facility_id, source_pid_hmac);
CREATE UNIQUE INDEX uq_predictions_idempotency_key_digest ON predictions (idempotency_key_digest);
CREATE UNIQUE INDEX uq_studies_idempotency_key_digest ON studies (idempotency_key_digest);
CREATE UNIQUE INDEX uq_studies_legacy_visit_code ON studies(legacy_visit_code);
CREATE UNIQUE INDEX uq_studies_visit_no ON studies (visit_no);
CREATE UNIQUE INDEX uq_user_role_grants_admin ON user_role_grants (role) WHERE role = 'ADMIN';
CREATE UNIQUE INDEX uq_users_email_lower ON users(lower(email)) WHERE email IS NOT NULL;
CREATE UNIQUE INDEX uq_users_google_subject ON users(google_subject) WHERE google_subject IS NOT NULL;
CREATE TRIGGER trg_audit_logs_no_delete BEFORE DELETE ON audit_logs BEGIN SELECT RAISE(ABORT, 'Audit log is append-only and immutable; DELETE is forbidden.'); END;
CREATE TRIGGER trg_audit_logs_no_update BEFORE UPDATE ON audit_logs BEGIN SELECT RAISE(ABORT, 'Audit log is append-only and immutable; UPDATE is forbidden.'); END;
CREATE TRIGGER trg_hitl_event_study_match_insert BEFORE INSERT ON hitl_events WHEN NOT EXISTS (SELECT 1 FROM hitl_sessions AS session JOIN images AS image ON image.study_id = session.study_id WHERE session.id = NEW.session_id AND image.id = NEW.image_id) BEGIN SELECT RAISE(ABORT, 'HITL image must belong to the session study'); END;
CREATE TRIGGER trg_hitl_event_study_match_update BEFORE UPDATE OF session_id, image_id ON hitl_events WHEN NOT EXISTS (SELECT 1 FROM hitl_sessions AS session JOIN images AS image ON image.study_id = session.study_id WHERE session.id = NEW.session_id AND image.id = NEW.image_id) BEGIN SELECT RAISE(ABORT, 'HITL image must belong to the session study'); END;
CREATE TRIGGER trg_hitl_events_event_type_insert BEFORE INSERT ON hitl_events WHEN NEW.event_type IS NULL OR NEW.event_type NOT IN ('CLEAR_MASK', 'CONFIRM_ACK', 'CONFIRM_ATTEMPT', 'CONFIRM_SUCCEEDED', 'CORRECTION_START', 'EDIT_COMMITTED', 'EXPORT_FAILED', 'EXPORT_SUCCEEDED', 'INFERENCE_END', 'INFERENCE_FAILED', 'INFERENCE_START', 'PAUSE', 'PREDICTION_VIEWED', 'REDO', 'RESET_AI', 'RESUME', 'SAVE_FAILED', 'SESSION_ABORTED', 'SESSION_START', 'UNDO') BEGIN SELECT RAISE(ABORT, 'HITL event type is not supported'); END;
CREATE TRIGGER trg_hitl_events_event_type_update BEFORE UPDATE OF event_type ON hitl_events WHEN NEW.event_type IS NULL OR NEW.event_type NOT IN ('CLEAR_MASK', 'CONFIRM_ACK', 'CONFIRM_ATTEMPT', 'CONFIRM_SUCCEEDED', 'CORRECTION_START', 'EDIT_COMMITTED', 'EXPORT_FAILED', 'EXPORT_SUCCEEDED', 'INFERENCE_END', 'INFERENCE_FAILED', 'INFERENCE_START', 'PAUSE', 'PREDICTION_VIEWED', 'REDO', 'RESET_AI', 'RESUME', 'SAVE_FAILED', 'SESSION_ABORTED', 'SESSION_START', 'UNDO') BEGIN SELECT RAISE(ABORT, 'HITL event type is not supported'); END;
CREATE TRIGGER trg_hitl_image_study_guard BEFORE UPDATE OF study_id ON images WHEN EXISTS (SELECT 1 FROM hitl_events AS event JOIN hitl_sessions AS session ON session.id = event.session_id WHERE event.image_id = OLD.id AND session.study_id <> NEW.study_id) BEGIN SELECT RAISE(ABORT, 'HITL image study is referenced by events'); END;
CREATE TRIGGER trg_hitl_session_study_guard BEFORE UPDATE OF study_id ON hitl_sessions WHEN EXISTS (SELECT 1 FROM hitl_events AS event JOIN images AS image ON image.id = event.image_id WHERE event.session_id = OLD.id AND image.study_id <> NEW.study_id) BEGIN SELECT RAISE(ABORT, 'HITL session study is referenced by events'); END;
CREATE TRIGGER trg_hitl_sessions_domain_insert BEFORE INSERT ON hitl_sessions WHEN NEW.participant_role IS NULL OR NEW.participant_role NOT IN ('clinician', 'technical_tester') OR NEW.data_origin IS NULL OR NEW.data_origin NOT IN ('demo', 'live', 'technical_fixture') OR NEW.status IS NULL OR NEW.status NOT IN ('ABORTED', 'ACTIVE', 'COMPLETED', 'INCOMPLETE', 'IN_PROGRESS') BEGIN SELECT RAISE(ABORT, 'HITL session domain value is not supported'); END;
CREATE TRIGGER trg_hitl_sessions_domain_update BEFORE UPDATE OF participant_role, data_origin, status ON hitl_sessions WHEN NEW.participant_role IS NULL OR NEW.participant_role NOT IN ('clinician', 'technical_tester') OR NEW.data_origin IS NULL OR NEW.data_origin NOT IN ('demo', 'live', 'technical_fixture') OR NEW.status IS NULL OR NEW.status NOT IN ('ABORTED', 'ACTIVE', 'COMPLETED', 'INCOMPLETE', 'IN_PROGRESS') BEGIN SELECT RAISE(ABORT, 'HITL session domain value is not supported'); END;
CREATE TRIGGER trg_images_laterality_insert BEFORE INSERT ON images WHEN NEW.laterality IS NOT NULL AND NEW.laterality NOT IN ('R', 'L') BEGIN SELECT RAISE(ABORT, 'image laterality must be R or L'); END;
CREATE TRIGGER trg_images_laterality_update BEFORE UPDATE OF laterality ON images WHEN NEW.laterality IS NOT NULL AND NEW.laterality NOT IN ('R', 'L') BEGIN SELECT RAISE(ABORT, 'image laterality must be R or L'); END;
CREATE TRIGGER trg_manual_mask_drafts_no_delete BEFORE DELETE ON manual_mask_drafts BEGIN SELECT RAISE(ABORT, 'manual mask drafts are append-only'); END;
CREATE TRIGGER trg_manual_mask_drafts_no_replace BEFORE INSERT ON manual_mask_drafts WHEN EXISTS (SELECT 1 FROM manual_mask_drafts WHERE id = NEW.id OR request_id = NEW.request_id OR (study_id = NEW.study_id AND image_id = NEW.image_id AND revision = NEW.revision)) BEGIN SELECT RAISE(ABORT, 'manual mask drafts are append-only'); END;
CREATE TRIGGER trg_manual_mask_drafts_no_update BEFORE UPDATE ON manual_mask_drafts BEGIN SELECT RAISE(ABORT, 'manual mask drafts are append-only'); END;
CREATE TRIGGER trg_reviews_doctor_action_insert BEFORE INSERT ON reviews WHEN NEW.doctor_action IS NULL OR NEW.doctor_action NOT IN ('ACCEPTED_RAW', 'MODIFIED', 'REJECTED_ALL') BEGIN SELECT RAISE(ABORT, 'review doctor_action is not supported'); END;
CREATE TRIGGER trg_reviews_doctor_action_update BEFORE UPDATE OF doctor_action ON reviews WHEN NEW.doctor_action IS NULL OR NEW.doctor_action NOT IN ('ACCEPTED_RAW', 'MODIFIED', 'REJECTED_ALL') BEGIN SELECT RAISE(ABORT, 'review doctor_action is not supported'); END;
CREATE TRIGGER trg_studies_domain_insert BEFORE INSERT ON studies WHEN NEW.ovary_side IS NULL OR NEW.ovary_side NOT IN ('BOTH', 'LEFT', 'RIGHT', 'UNKNOWN') OR NEW.contralateral_status IS NULL OR NEW.contralateral_status NOT IN ('NORMAL', 'NOT_VISUALIZED', 'SURGICALLY_ABSENT', 'SUSPECTED', 'UNKNOWN') OR NEW.status IS NULL OR NEW.status NOT IN ('COMPLETED', 'IN_PROGRESS', 'WAITING') OR NEW.report_status IS NULL OR NEW.report_status NOT IN ('ANALYZED', 'APPROVED', 'LOCKED', 'PARTIALLY_REVIEWED', 'PENDING', 'REVIEWED', 'SIGNED_PRELIM') BEGIN SELECT RAISE(ABORT, 'study domain value is not supported'); END;
CREATE TRIGGER trg_studies_domain_update BEFORE UPDATE OF ovary_side, contralateral_status, status, report_status ON studies WHEN NEW.ovary_side IS NULL OR NEW.ovary_side NOT IN ('BOTH', 'LEFT', 'RIGHT', 'UNKNOWN') OR NEW.contralateral_status IS NULL OR NEW.contralateral_status NOT IN ('NORMAL', 'NOT_VISUALIZED', 'SURGICALLY_ABSENT', 'SUSPECTED', 'UNKNOWN') OR NEW.status IS NULL OR NEW.status NOT IN ('COMPLETED', 'IN_PROGRESS', 'WAITING') OR NEW.report_status IS NULL OR NEW.report_status NOT IN ('ANALYZED', 'APPROVED', 'LOCKED', 'PARTIALLY_REVIEWED', 'PENDING', 'REVIEWED', 'SIGNED_PRELIM') BEGIN SELECT RAISE(ABORT, 'study domain value is not supported'); END;
CREATE VIEW ban_danh_gia AS
SELECT
    r.id AS ma_danh_gia,
    r.image_id AS ma_anh,
    i.study_id AS ma_ca,
    i.laterality AS ben_buong_trung,
    r.prediction_id AS ma_du_doan,
    r.doctor_id AS ma_bac_si,
    r.doctor_action AS hanh_dong_bac_si,
    r.lesion_type AS loai_ton_thuong,
    r.max_diameter_mm AS duong_kinh_lon_nhat_mm,
    r.ortho_diameter_mm AS duong_kinh_vuong_goc_mm,
    r.total_area_cm2 AS dien_tich_cm2,
    r.clinical_notes AS ghi_chu_lam_sang,
    r.time_spent_seconds AS thoi_gian_thuc_hien_giay,
    r.is_official_ground_truth AS la_ground_truth_chinh_thuc,
    s.facility_id AS ma_co_so,
    r.created_at AS thoi_diem_tao
FROM reviews r
JOIN images i ON i.id = r.image_id
JOIN studies s ON s.id = i.study_id;
CREATE VIEW benh_nhan AS
SELECT
    d.id AS ma_ho_so,
    d.patient_code AS ma_benh_nhan,
    d.display_name AS ho_ten,
    d.birth_year AS nam_sinh,
    d.gender AS gioi_tinh,
    d.is_active AS dang_hoat_dong,
    d.facility_id AS ma_co_so,
    f.name AS co_so,
    (SELECT COUNT(*) FROM studies s WHERE s.patient_directory_id = d.id) AS so_lan_kham,
    d.created_at AS thoi_diem_tao
FROM patient_directory d
LEFT JOIN facilities f ON f.id = d.facility_id;
CREATE VIEW ca_khao_sat AS
SELECT
    s.id AS ma_ca,
    s.patient_directory_id AS ma_ho_so,
    d.display_name AS ho_ten,
    s.patient_id AS ma_benh_nhan_an_danh,
    s.visit_no AS so_luot_kham,
    s.study_date AS ngay_kham,
    s.status AS trang_thai_kham,
    s.report_status AS trang_thai_bao_cao,
    s.ovary_side AS ben_buong_trung,
    s.clinical_indication AS chi_dinh_lam_sang,
    s.assignee_id AS ma_bac_si_phu_trach,
    u.full_name AS bac_si_phu_trach,
    s.facility_id AS ma_co_so,
    s.is_demo AS la_ca_demo,
    (SELECT COUNT(*) FROM images i WHERE i.study_id = s.id) AS so_anh,
    s.created_at AS thoi_diem_tao
FROM studies s
LEFT JOIN patient_directory d ON d.id = s.patient_directory_id
LEFT JOIN users u ON u.id = s.assignee_id;
CREATE VIEW hinh_anh AS
SELECT
    i.id AS ma_anh,
    i.study_id AS ma_ca,
    i.raw_path AS duong_dan_tep,
    i.filename AS ten_tep,
    i.laterality AS ben_buong_trung,
    i.quality_status AS trang_thai_chat_luong,
    i.width AS chieu_rong,
    i.height AS chieu_cao,
    i.pixel_spacing_mm AS ty_le_diem_anh_mm,
    i.calibration_source AS nguon_hieu_chuan,
    s.facility_id AS ma_co_so,
    i.created_at AS thoi_diem_tao
FROM images i
JOIN studies s ON s.id = i.study_id;
CREATE VIEW ket_qua_ai AS
SELECT
    p.id AS ma_du_doan,
    p.image_id AS ma_anh,
    i.study_id AS ma_ca,
    i.laterality AS ben_buong_trung,
    p.model_version AS phien_ban_mo_hinh,
    p.confidence_score AS do_tin_cay,
    p.iqa_score AS diem_chat_luong_anh,
    p.inference_time_ms AS thoi_gian_suy_luan_ms,
    s.facility_id AS ma_co_so,
    p.created_at AS thoi_diem_tao
FROM predictions p
JOIN images i ON i.id = p.image_id
JOIN studies s ON s.id = i.study_id;
CREATE VIEW nhat_ky_kiem_toan AS
SELECT
    a.id AS ma_nhat_ky,
    a.timestamp AS thoi_gian_ghi_nhan,
    a.action_type AS loai_hanh_dong,
    a.entity_name AS ten_thuc_the,
    a.entity_id AS ma_thuc_the,
    a.actor_id AS ma_nguoi_thao_tac,
    u.full_name AS nguoi_thao_tac,
    u.facility_id AS ma_co_so,
    a.details AS chi_tiet_json
FROM audit_logs a
LEFT JOIN users u ON u.id = (
    SELECT x.id FROM users x WHERE x.username = a.actor_id OR x.id = a.actor_id LIMIT 1
);
