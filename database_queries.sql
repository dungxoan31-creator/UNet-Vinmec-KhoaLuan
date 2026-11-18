-- SQLite read-only examples. Bind :facility_id to an AUTHORIZED facility.
-- These queries do not grant access: the application/operator must enforce scope.
-- Open operational databases in read-only mode; never print identity hashes/tokens.

-- 1. Directory patients and their examinations, including patients without studies.
SELECT p.id AS directory_id, p.patient_code, s.id AS study_id, s.visit_no,
       s.study_date, s.status
FROM patient_directory AS p
LEFT JOIN studies AS s ON s.patient_directory_id = p.id AND s.facility_id = p.facility_id
WHERE p.facility_id = :facility_id
ORDER BY p.patient_code, s.study_date DESC;

-- 2. Examinations, Visit numbers, and assigned doctors.
SELECT s.id AS study_id, s.visit_no, s.legacy_visit_code,
       s.study_date, s.status, u.full_name AS assigned_doctor
FROM studies AS s
LEFT JOIN users AS u ON u.id = s.assignee_id AND u.facility_id = s.facility_id
WHERE s.facility_id = :facility_id
ORDER BY s.study_date DESC, s.id;

-- 3. Left/right images; do not expose server raw_path or assume one image per side.
SELECT s.visit_no, i.id AS image_id, i.laterality,
       i.width, i.height, i.quality_status, i.pixel_spacing_mm, i.calibration_source
FROM studies AS s
JOIN images AS i ON i.study_id = s.id
WHERE s.facility_id = :facility_id
ORDER BY s.id, i.laterality, i.created_at, i.id;

-- 4. Latest prediction and latest physician review independently.
-- A review can reference an OLDER prediction or no prediction (manual review).
WITH predictions_ranked AS (
    SELECT p.*, row_number() OVER (PARTITION BY image_id ORDER BY created_at DESC, id DESC) AS rn
    FROM predictions AS p
), reviews_ranked AS (
    SELECT r.*, row_number() OVER (PARTITION BY image_id ORDER BY created_at DESC, id DESC) AS rn
    FROM reviews AS r
)
SELECT s.visit_no, i.id AS image_id, p.id AS latest_prediction_id, p.model_version,
       r.id AS latest_review_id, r.prediction_id AS reviewed_prediction_id,
       r.doctor_id, r.doctor_action, r.is_official_ground_truth
FROM studies AS s
JOIN images AS i ON i.study_id = s.id
LEFT JOIN predictions_ranked AS p ON p.image_id = i.id AND p.rn = 1
LEFT JOIN reviews_ranked AS r ON r.image_id = i.id AND r.rn = 1
WHERE s.facility_id = :facility_id
ORDER BY s.id, i.id;

-- 5. Saved review measurements and clinician-recorded O-RADS.
-- NULL physical measurements remain unknown; never replace them with zero.
WITH latest_review AS (
    SELECT r.*, row_number() OVER (PARTITION BY image_id ORDER BY created_at DESC, id DESC) AS rn
    FROM reviews AS r
)
SELECT s.visit_no, i.id AS image_id, i.laterality, r.id AS review_id,
       r.max_diameter_mm, r.ortho_diameter_mm, r.total_area_cm2,
       CASE WHEN json_valid(r.hitl_feedback) THEN
           coalesce(json_extract(r.hitl_feedback, '$.orads'),
                    json_extract(r.hitl_feedback, '$.orads_score')) END AS orads,
       CASE WHEN json_valid(r.hitl_feedback) THEN
           json_extract(r.hitl_feedback, '$.measurement_context.calibration_source') END AS review_calibration_source
FROM studies AS s
JOIN images AS i ON i.study_id = s.id
LEFT JOIN latest_review AS r ON r.image_id = i.id AND r.rn = 1
WHERE s.facility_id = :facility_id
ORDER BY s.id, i.id;

-- 6. Examinations without images.
SELECT s.id, s.visit_no, s.study_date, s.status
FROM studies AS s
WHERE s.facility_id = :facility_id
  AND NOT EXISTS (SELECT 1 FROM images AS i WHERE i.study_id = s.id);

-- 7. Images missing a prediction, review, or both. Manual review need not have AI.
SELECT s.visit_no, i.id AS image_id, i.laterality,
       NOT EXISTS (SELECT 1 FROM predictions AS p WHERE p.image_id = i.id) AS no_prediction,
       NOT EXISTS (SELECT 1 FROM reviews AS r WHERE r.image_id = i.id) AS no_review
FROM studies AS s
JOIN images AS i ON i.study_id = s.id
WHERE s.facility_id = :facility_id
  AND (NOT EXISTS (SELECT 1 FROM predictions AS p WHERE p.image_id = i.id)
       OR NOT EXISTS (SELECT 1 FROM reviews AS r WHERE r.image_id = i.id));

-- 8. Schema relationships and integrity metadata; no clinical rows returned.
PRAGMA foreign_key_list(studies);
PRAGMA foreign_key_list(images);
PRAGMA foreign_key_list(predictions);
PRAGMA foreign_key_list(reviews);
PRAGMA foreign_key_check;

-- 9. Duplicate business identifiers within the authorized facility.
-- Global uniqueness checks require a separately authorized cross-facility context.
SELECT 'patient_code' AS identifier_type, patient_code AS identifier, count(*) AS copies
FROM patient_directory WHERE facility_id = :facility_id AND nullif(patient_code, '') IS NOT NULL
GROUP BY patient_code HAVING count(*) > 1
UNION ALL
SELECT 'visit_no', visit_no, count(*) FROM studies
WHERE facility_id = :facility_id AND nullif(visit_no, '') IS NOT NULL
GROUP BY visit_no HAVING count(*) > 1
UNION ALL
SELECT 'legacy_visit_code', legacy_visit_code, count(*) FROM studies
WHERE facility_id = :facility_id AND nullif(legacy_visit_code, '') IS NOT NULL
GROUP BY legacy_visit_code HAVING count(*) > 1;
