# Decision Register

---
id: DEC-dungxoan31-1
status: active
date: 2026-11-08
actor: "user:dungxoan31@gmail.com"
ts: "2026-11-08T05:11:13.718235+00:00"
affects: "tests/email_registration_e2e.js || tests/gmail_e2e_mailbox.js || package.json"
---

## DEC-dungxoan31-1 — Read live auth E2E messages from Gmail API

The user selected a dedicated Gmail test inbox for registration and password-reset messages. Use Gmail API with gmail.readonly for inbox retrieval; outbound test messages still use the existing SMTP transport with dedicated nonproduction settings and explicit opt-in.

---
id: DEC-dungxoan31-2
status: active
date: 2026-11-10
actor: "user:dungxoan31@gmail.com"
ts: "2026-11-10T02:19:03.110523+00:00"
affects: "backend/app/routers/corrections.py || backend/services/correction_access.py || tests/test_correction_workflow.py || tests/test_audit_remediation_regression.py"
---

## DEC-dungxoan31-2 — Retire legacy technician-assisted correction API

The strict two-actor rule in .agents/rules/strict_medical_ai.md assigns clinical work to DOCTOR and forbids technician/intermediate roles. The existing correction router explicitly assigns work to technicians, its tests model technicians as SENIOR/TK, and repository search found no frontend caller. Keep role boundaries intact: return explicit HTTP 410 from the legacy assignment routes with guidance to use the doctor viewer mask editor; preserve authentication and existing correction records.
