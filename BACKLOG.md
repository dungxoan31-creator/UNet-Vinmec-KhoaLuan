# Backlog

<!-- generated from docs/backlog.yaml by backlog_register.py — do not edit -->

## Open

### P1
- BL-001 [feature] Add a maintained compromised/common-password blocklist to all new password flows; the auth core length policy does not satisfy this SRS requirement. Source: plans/261108-1424-auth-backend-hardening/reports/from-code-reviewer-to-planner-red-team-r1-plan-review-report.md (RT-03).  (plans/261108-1424-auth-backend-hardening/reports/from-code-reviewer-to-planner-red-team-r1-plan-review-report.md)
- BL-002 [feature] Implement admin invitation with verified email for every new clinical account and migrate active no-email bootstrap accounts before production; current core plan keeps legacy compatibility. Source: plans/261108-1424-auth-backend-hardening/reports/from-code-reviewer-to-planner-red-team-r1-plan-review-report.md (RT-02).  (plans/261108-1424-auth-backend-hardening/reports/from-code-reviewer-to-planner-red-team-r1-plan-review-report.md)
- BL-003 [feature] Replace non-durable FastAPI background email tasks with a durable outbox/worker and provider status tracking before production; this is required to avoid lost verification/reset mail after process restart. Source: plans/261108-1424-auth-backend-hardening/reports/from-code-reviewer-to-planner-red-team-r1-plan-review-report.md (RT-01).  (plans/261108-1424-auth-backend-hardening/reports/from-code-reviewer-to-planner-red-team-r1-plan-review-report.md)
