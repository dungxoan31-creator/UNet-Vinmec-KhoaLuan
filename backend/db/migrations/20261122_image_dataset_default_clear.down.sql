-- SQLite only. Restores the defaults held at backup time: is_empty_mask = 0 on pre-cutover images and
-- dataset_split = 'TRAIN' on the 12 app-uploaded images listed below.
-- The id list is a snapshot of backups/retirement_20261122_gate: regenerate it from the final pre-cutover
-- backup (the live database keeps receiving uploads). The verified backup is the authoritative rollback.
-- Run after 20261122_image_dataset_columns_retirement.down.sql (columns must exist).
BEGIN IMMEDIATE;
-- Images uploaded after the ORM stopped writing is_empty_mask (2026-11-22) keep NULL; restore 0 only up to the
-- last row that held it in the snapshot (2026-11-23 live copy). Regenerate the bound with the id list below.
UPDATE images SET is_empty_mask = 0 WHERE created_at <= '2026-11-22 04:35:26.105744';
UPDATE images SET dataset_split = 'TRAIN'
WHERE id IN (
    '010071da-7ca6-4f6b-b6ee-a37032d687e9',
    '2da1d3bb-c2e3-4230-a4a1-1d99110bc253',
    '45d36e73-22d3-4657-9618-c14efa565d71',
    '4a9bf230-b3b9-4148-865f-ef16bd31c484',
    '4b77e7ca-8a61-4baa-b8d1-ba5b59c21dfa',
    '5357b156-37c1-44fd-88f8-2450f5416ace',
    '67702ed1-3737-4590-9d1b-5063e2ace9d3',
    '6e920908-744b-459d-9734-a2ce26051bbb',
    '9b87daeb-9d2a-4a25-88aa-0cf73cae641f',
    '9f122bee-adba-4990-a771-0f57373cc2c2',
    'ac48ffb4-f896-4eac-a29e-89bdeed27f9f',
    'b4e67573-09d0-47dc-b8e2-3c33aceb5862'
);
COMMIT;
