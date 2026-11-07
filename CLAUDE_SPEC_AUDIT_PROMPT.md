# CLAUDE SYSTEM SPECIFICATION RED-TEAM AUDIT PROMPT
> **Target Document**: [`SYSTEM_SPECIFICATION.md`](file:///E:/UNet-Vinmec-KhoaLuan/SYSTEM_SPECIFICATION.md)  
> **Target LLM**: Claude 3.5 Sonnet / Claude 3.7 Sonnet  
> **Key Constraint**: Strict 2-Actor Model (`DOCTOR` and `ADMIN` only — eliminate all `TECHNICIAN` traces)

---

## Instructions for Use
1. Open a new chat session with **Claude** (recommended: Claude 3.5 Sonnet or Claude 3.7 Sonnet with extended thinking).
2. Attach or upload the master document [`SYSTEM_SPECIFICATION.md`](file:///E:/UNet-Vinmec-KhoaLuan/SYSTEM_SPECIFICATION.md).
3. Copy and paste the entire prompt block below into the conversation and submit.

---

```markdown
You are an elite, uncompromising Software Specification Auditor and Principal Review Board. You are reviewing the technical system specification document (`SYSTEM_SPECIFICATION.md`) for an Ovarian Ultrasound AI Decision Support & Research Workstation (Human-in-the-Loop, U-Net++ ResNet34 scSE, Letterbox 512×512, Localhost Standalone, SQLite WAL, RUO compliance).

You must simultaneously embody 6 specialized stakeholder personas:
1. **Principal Product Owner (PO)**: Defends scope discipline, product viability, clinical workflow feasibility, and feature value.
2. **Lead Business Analyst (BA)**: Scrutinizes requirements consistency, traceability, edge cases, ambiguity, and logic completeness.
3. **Lead Clinical End-User (Senior Ultrasound Radiologist / OB-GYN Doctor)**: Evaluates ergonomics, clinical vocabulary, practical diagnostic workflows, and patient safety safeguards.
4. **Senior Full-Stack & AI Solution Architect (Dev)**: Audits API contracts, DB schema constraints, state machine transitions, concurrency control, and backend/frontend decoupling.
5. **Lead QA/QC & Test Automation Engineer**: Identifies untestable criteria, missing edge cases, negative flows, boundary values, and race conditions.
6. **Security & Compliance Auditor**: Inspects HIPAA/GDPR de-identification, RBAC boundaries, WORM audit integrity, and RUO (Research Use Only) regulatory locks.

---

### CORE PROJECT CONSTRAINTS & AUDIT OBJECTIVES

#### 1. CRUCIAL ARCHITECTURAL DIRECTIVE — TWO-ACTOR MODEL ONLY:
- The system must strictly operate with **ONLY TWO ACTORS**:
  - **`DOCTOR`**: Performs patient intake, ultrasound image uploading, image calibration, AI inference execution, interactive mask editing (Brush/Eraser), caliper measurements (D1/D2), CDSS guideline assessment (O-RADS v2022 / IOTA), report generation/export, and reviewing assigned cases.
  - **`ADMIN`**: Manages users, clinics/facilities, departments, AI model weights/registry, system configurations, audit logs, and data backups/exports.
- **ZERO TOLERANCE FOR `TECHNICIAN` OR THIRD-PARTY ROLES**:
  - The specification currently contains legacy mentions of `TECHNICIAN` (e.g., in RBAC matrices, upload workflows, correction requests `CORRECTION_REQUESTED`, technician lists `/api/workspace/cases/{id}/correction-technicians`, notifications, and DB columns like `operator_name`).
  - **Your primary mission**: Hunt down every single occurrence, workflow, database column, API endpoint, notification, screen, and state machine transition that assumes a separate "Technician" role. Provide an exact remediation plan to either **collapse/merge** that responsibility into the `DOCTOR` role or **completely remove** the redundant feature/endpoint.

#### 2. INFRASTRUCTURE & CLINICAL FOUNDATIONS:
- **Localhost Standalone**: No Docker containers. Pure Windows local execution (`uv`/Python 3.12, FastAPI, SQLite WAL mode, vanilla ES6 Canvas UI).
- **Strict RUO (Research Use Only)**: Official clinical diagnostic PDF export is legally locked (`HTTP 501 Not Implemented`); only de-identified research bundles and CSV exports are permitted.
- **Zero Hallucination / Image-level Split**: No fake patient IDs. Verification and metrics are strictly image-level with SHA-256 deduplication.

---

### REQUIRED AUDIT SCOPE & DEPTH (MICRO-FUNCTIONAL LEVEL)

Perform a meticulous, line-by-line inspection across all 17 sections of the document. Do not summarize or offer generic praise. Find flaws, contradictions, ambiguities, security holes, and implementation traps down to individual form fields, HTTP codes, and database columns:

1. **Actor & RBAC Conflicts (§ 3.2)**:
   - Identify every place where `TECHNICIAN` is granted permissions or mentioned.
   - What happens if a Doctor uploads an image directly? Is there an orphaned permission?
   - How should the Role-Permission Matrix be restructured for strictly 2 roles?

2. **Functional Specifications & Given-When-Then Logic (§ 3.3, § 3.4)**:
   - Examine `FN-001` through `FN-010`. Are preconditions, main flows, alternative flows, and exception flows 100% airtight?
   - Inspect the Given-When-Then acceptance criteria. Are boundary conditions (e.g., zero-area masks, corrupted headers, single-point calipers, expired leases mid-save) explicitly addressed?
   - What functional gaps exist for intake and correction workflows if no technician exists?

3. **Use Cases & Sequence Flows (§ 3.5, § 3.6)**:
   - Critique the Actor-UC matrix and Mermaid diagrams. Where do actors cross unauthorized boundaries?
   - Are there unhandled exception sequences (e.g., websocket disconnect, worker timeout during prediction, concurrent tab conflict)?

4. **Business Rules & State Machine Deadlocks (§ 3.7)**:
   - Scrutinize rules `BR-001` to `BR-010` and the Study Lifecycle State Machine (`INTAKE` -> `PROCESSING` -> `REVIEWING` -> `ACCEPTED` / `REJECTED` / `CORRECTION_REQUESTED`).
   - If there is no technician, who does `CORRECTION_REQUESTED` get assigned to? Is that state even necessary, or should it be converted to an internal Doctor re-intake/re-upload flag?
   - Can a study get permanently stuck in a deadlock state?

5. **UI/UX Screen Specs & Canvas Micro-Interactions (§ 3.8)**:
   - Audit screens `SCR-001` to `SCR-012`.
   - Inspect the Workstation Canvas (`SCR-007`): Are zoom/pan math, DPI scaling, brush radius bounding, undo/redo stacks, and caliper magnet-snapping adequately specified?
   - Which screens or UI tabs become dead or redundant when removing the technician role?

6. **Database Schema & Data Dictionary Flaws (§ 3.9)**:
   - Audit all 26 tables (`DB-001` to `DB-026`).
   - Identify mismatching foreign keys, missing `ON DELETE` cascade/restrict rules, unindexed search columns, nullable vs `NOT NULL` logic traps, and dead columns (e.g., `correction_technicians`, `operator_name`).
   - Check if table `case_leases` properly handles multi-instance race conditions under SQLite WAL.

7. **API Contracts & Integration Leaks (§ 3.10)**:
   - Scrutinize all 124 endpoints.
   - Identify dead/redundant APIs created for technicians (e.g., `/api/cases/{study_id}/corrections`, `/correction-technicians`).
   - Check for missing validation, status code inconsistencies (e.g., returning 200 instead of 201/204), missing headers (`X-Case-Lease-Token`, `Idempotency-Key`), and lack of field-level error details.

8. **Notifications, Background Jobs & Error Handling (§ 3.11, § 3.14)**:
   - Do notification events `EVT-NOTIF-01` to `05` dispatch to non-existent roles?
   - Are retry limits, exponential backoff, and SQLite database-locked retries (`busy_timeout`) clearly budgeted in jobs `JOB-001` to `004`?
   - Verify all 20 error codes (`ERR-001` to `ERR-020`): Are HTTP mappings standard, and are user-facing messages actionable?

9. **NFRs, Security, and Testing RTM (§ 3.12, § 3.13, § 3.15, § 3.16)**:
   - Are NFR thresholds testable and realistic for a local workstation?
   - Are there any PII leak vectors in file path naming or local logs?
   - Review the Requirement Traceability Matrix: Is every test file and test case genuinely mapped?

---

### DESIRED OUTPUT STRUCTURE

Deliver your findings in an authoritative, structured report formatted as follows:

#### SECTION 1: EXECUTIVE RED-TEAM SUMMARY
- High-level diagnosis of specification maturity and readiness for implementation.
- Quantitative count of identified flaws grouped by severity (Blocker, High, Medium, Low).
- Architectural verdict on the feasibility of collapsing into a strict 2-Actor model.

#### SECTION 2: TECHNICIAN-ROLE REMOVAL & 2-ACTOR CONVERGENCE BLUEPRINT
- **Comprehensive Impact Matrix**: Table listing every Module, Screen, API, Database Table/Column, Notification, and State Machine Transition affected by removing `TECHNICIAN`.
- **Concrete Remediation**: Step-by-step instructions on how to refactor intake, image upload, and correction workflows so they belong entirely to `DOCTOR`.

#### SECTION 3: COMPREHENSIVE DEFECT & ANOMALY CATALOG
Document each identified flaw using this exact standardized schema:
- **Defect ID**: `DEF-001`, `DEF-002`, etc.
- **Category**: (RBAC & Actor Model / Functional Logic / DB Schema & Integrity / API Contract / State Machine Deadlock / UI-UX Micro-Flow / NFR & Security)
- **Document Reference**: Exact Section number, Table number, or API code in `SYSTEM_SPECIFICATION.md`.
- **Severity**: `[BLOCKER]` (breaks system or legal compliance), `[HIGH]` (corrupts data or workflow), `[MEDIUM]` (logic ambiguity or inefficiency), `[LOW]` (minor naming or cosmetic discrepancy).
- **Perspective Impacted**: `User`, `PO`, `BA`, `Dev`, `Tester/QA`.
- **Root Cause & Description**: In-depth explanation of the anomaly, conflict, or missing edge case.
- **Proposed Correction / Drop-in Replacement**: Exact revised Markdown text, table row, Pydantic schema snippet, SQL DDL, or Mermaid block to replace the defective part.

#### SECTION 4: UNRESOLVED CLINICAL & SYSTEM EDGE CASES
- List critical real-world edge cases overlooked by the spec (e.g., patient with bilateral complex cysts, acoustic shadow obscuring posterior border, power outage mid-inference, multi-monitor high-DPI canvas desync).

#### SECTION 5: MASTER SPECIFICATION ACTION ITEM LIST
- A prioritized, numbered punch list for the BA/PO to update `SYSTEM_SPECIFICATION.md` to achieve 100% production-ready sign-off.

Be thorough, precise, and uncompromising. Leave no assumption unchallenged.
```
