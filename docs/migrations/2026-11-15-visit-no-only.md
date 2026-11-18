# Visit No is the public case identifier

`studies.visit_no` replaces the separate `study_code`. Keep the internal
`studies.id` and all foreign keys unchanged. The API no longer accepts or returns
`study_code`; search and sorting use `visit_no`. Existing six-digit numbers are
preserved, and new numbers continue to be issued by the server.

Startup migrates existing databases transactionally by preserving the previous
demo classification in `studies.is_demo` and dropping `study_code`. Repeated
startup is safe. SQLite views are preserved, including the `ca_khao_sat` view
that already exposes Visit No. The migration stops if a schema object still
references the retired column.

Applied to `data/demo_workspace/ovarian_ai.db` on 2026-11-15 after a trial on a
copy. All 95 cases, 45 demo classifications, Visit numbers, table row counts and
foreign keys were preserved; SQLite integrity checks passed.

Backup: `backups/before-visit-no-only-20261115T100513486180Z.db`.

For another deployment, back up the database and stop the previous server before
starting the updated application. Deploy backend and frontend together. To roll
back, stop the server, restore the pre-migration database with SQLite's backup API
(including its old codes), and deploy the previous application version. Preserve
any writes made after migration before restoring a backup.
