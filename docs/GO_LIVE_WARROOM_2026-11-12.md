# War Room — Go-live readiness 2026-11-12

**Nguồn trạng thái duy nhất:** tài liệu này. Báo cáo, plan và comment khác là bằng chứng hoặc tham chiếu; chỉ đổi trạng thái ở đây sau khi kiểm tra được kết quả.

**Mốc:** hạn là ngày 12/11/2026, múi giờ Asia/Bangkok. Prompt chưa nêu giờ; theo lịch trong prompt, tạm hiểu hạn là cuối ngày 12/11 (23:59). Cập nhật lúc 19:09 ngày 10/11/2026 Bangkok, còn khoảng 52 giờ 50 phút.

**Đánh giá hiện tại: NO-GO.** Clean HEAD baseline has an import failure; root cause is localized and the dirty root resolves it, but the identity display contract differs and no clean integrated verification exists. Post-WR-026 full Python suite passed **1,748/1 skipped, 0 failed, 3 warnings** in 434.87s using disposable SQLite/media; `npm test` passed **196/196**, and JavaScript syntax check covered 60 modules (not static type analysis). WR-026 case/visit focus passed 15/15, targeted API/history-copy tests 1/1 each, patient-label tests 2/2, Ruff and diff check passed, and graphify update completed. Fresh doctor E2E reached the fail-closed inference 503 with no prediction IDs, then opened the manual viewer on synthetic data. A brush changed only its local draft; `manual_review=false` blocked persistence with a clear warning and no review API write. The workflow remains BLOCKED; assessment/report were not reached. Independent model-gate review found the checkpoint file hash matches, but the candidate-only manifest lacks independent-test and clinician evidence, so 503 is the expected readiness decision rather than a hash mismatch. WR-001's historical hook exit 1 remains unexplained, but current user hooks are active and fresh Edit/Stop probes show no warning; historical event/command/stderr remain unavailable, so no root cause or fix is claimed. T1 is DONE for docs-only reconciliation (88/88 dispositions and independent content/reference review); plan/phase receipt remains separate. T2 is DONE for five bounded P5 findings after independent review and fresh Python/Node focused reruns; official harness decision receipt/formal plan approval remains separate and pending. T3 WR-022–026 are fixed/retested in focused scopes, but mandatory clinical journeys and clean integration remain incomplete. No worktree has been merged and no task changes have been staged or committed.

## WAR ROOM STATUS — 20:42 Bangkok

- **Remaining time:** khoảng 51 giờ 17 phút tới mốc 23:59 ngày 12/11.
- **P0:** WR-004 identity/import candidate được reviewer độc lập chấp nhận trong phạm vi hẹp (8/8 focused tests), nhưng chưa tích hợp; WR-031 retired-route fix đã qua focused test ở root (4/4), chưa có clean integrated startup. Model/clinical evidence vẫn BLOCKED.
- **P1:** WR-030 đã hoàn tất candidate draft-only trong worktree riêng. Implementer báo API 7/7, service 7/7, frontend Node 5/5; Ruff, compileall, `git diff --check`, `graphify update .` đều pass. Independent review đang chạy; app startup/browser E2E chưa được chứng minh.
- **Ba task gốc:** T1/T2 DONE trong phạm vi đã ghi; T3 VERIFYING/INCOMPLETE, các mandatory journeys chưa hoàn tất.
- **Agents:** implementer WR-030 hoàn tất; reviewer độc lập đang rà soát candidate. WR-004 reviewer đã PASS focused scope.
- **Tích hợp:** 0 worktree merge, 0 commit, không stage. Giữ yêu cầu chỉ gộp sau khi cả ba task gốc hoàn tất.
- **Rủi ro cao nhất:** chưa có clean integrated startup/E2E cho hành trình AI → review → report; clinical deployment tiếp tục NO-GO.
- **Kế tiếp:** nhận kết quả independent review WR-030, xử lý finding nếu có; tiếp tục đóng T3 và các blocker clean-startup. Không coi focused tests là E2E hoặc clinical validation.

## WAR ROOM STATUS — 20:48 Bangkok

- **Remaining time:** khoảng 51 giờ 10 phút tới mốc 23:59 ngày 12/11.
- **P0:** WR-004 vẫn PASS ở phạm vi import/privacy candidate (worker + reviewer 8/8), chưa tích hợp; clean startup còn lỗi import correction đã nghỉ hưu (WR-031), root fix focused 4/4 nhưng chưa clean-integrated.
- **P1:** WR-030 independent review trả `REQUEST CHANGES`: stale local mask có thể bị ghi đè sau khi người dùng sửa tiếp; worktree biến mất trong lúc review nên rerun độc lập bị BLOCKED. Implementer được giao xác minh khả năng khôi phục trước khi sửa.
- **Ba task gốc:** T1/T2 DONE trong phạm vi đã ghi; T3 VERIFYING/INCOMPLETE.
- **Tích hợp:** 0 worktree merge, 0 commit, không stage; giữ nguyên yêu cầu chờ T1–T3 hoàn tất.
- **Rủi ro cao nhất:** WR-030 có đường mất bản nháp cục bộ; chưa có clean integrated startup hoặc E2E xuyên AI/review/report. Clinical deployment vẫn NO-GO.
- **Kế tiếp:** khôi phục hoặc tái tạo an toàn candidate WR-030, giữ bản nháp xung đột bất biến và thêm regression conflict → edit → recover; independent rerun sau khi worktree trở lại.

## WAR ROOM STATUS — 20:54 Bangkok

- **Remaining time:** khoảng 51 giờ 5 phút tới mốc 23:59 ngày 12/11.
- **WR-030:** xác nhận candidate cũ không thể khôi phục từ worktree/Git/stash. Đã tạo worktree mới `wr030-manual-mask-recovery` trên clean base `8f3f2ec`, branch `dungxoan31-creator/wr030-manual-mask-recovery`; Orca liệt kê workspace `in-progress`. Task spec yêu cầu giữ bản local sau stale conflict, regression conflict → edit → recover và kiểm tra enforcement append-only. Shell chưa trả task receipt/ID, nên chưa ghi ID hoặc tuyên bố worker đã hoàn tất khởi động.
- **P0:** WR-004 scoped candidate vẫn independent PASS 8/8 nhưng chưa tích hợp; clean startup còn bị WR-031 import cũ chặn. WR-031 root route 410 focused 4/4, chưa clean-integrated.
- **Ba task gốc:** T1/T2 DONE trong phạm vi đã ghi; T3 VERIFYING/INCOMPLETE. Không merge/commit/stage.
- **Rủi ro cao nhất:** WR-030 mất bản nháp cũ sau khi chỉnh tiếp là finding đang chờ sửa; AI/review/report E2E và clinical deployment vẫn NO-GO.

## Baseline được quan sát

- Repository: `E:/UNet-Vinmec-KhoaLuan`; branch `feat/calibration-volume-split`; HEAD `8f3f2ecde3d2ab380894f72b966e5f5d0e4a79a5`.
- Git status refreshed at 18:58: 231 compact entries (`git status --short`: 164 tracked changes, all unstaged; 67 collapsed untracked entries; 0 staged). `git status --porcelain=v1 --untracked-files=all` enumerates 2,002 individual untracked files (2,166 total detailed entries). HEAD remains `8f3f2ec`; no reset, cleanup, stage, or commit was performed.
- Orca hiện có một worktree hoạt động dùng chung; hai worktree cũ được Git đánh dấu `prunable`. Chưa xóa hoặc sửa metadata của chúng.
- Tech stack detector: Python (`pytest`, pip), JavaScript (`npm test`), CI GitHub Actions.
- `.agents/hooks.json` hiện bị xóa khỏi worktree; chưa có bằng chứng nối việc xóa này với sự kiện “Hook failed”. Codex `/hooks` xác nhận PostToolUse và Stop user hooks đang hoạt động từ `~/.codex/hooks.json`; controlled Edit/Stop probes không tái hiện lỗi lịch sử.
- Orca Run `run_22cbed05d611` hiện chỉ theo dõi worker P0 WR-004; War Room vẫn là nguồn trạng thái duy nhất cho ba task gốc. Worker đã gửi `worker_done/outcome=succeeded`; candidate-only fix và log nằm trong worktree sạch, đang chờ independent review. Không sửa root, stage, commit hay merge.
- Baseline clean HEAD đã chạy: Python collection fail exit 4 do thiếu `patient_display_id`; JS `npm test` 171/172 pass, E2E case CRUD fail cùng ImportError khi backend khởi động. Log: `artifacts/go_live_2026_11_12/baseline-collection-20261110.txt` và `baseline-js-20261110.log`. JS dùng `PYTHON` trỏ tới interpreter dự án hiện có vì helper mặc định `.venv` trong clean worktree chưa tồn tại; test dùng temp runtime/SQLite.

## Checkpoint 12:04 Bangkok (historical snapshot)

- P5 review vẫn **FAIL** tổng thể. Ba gap về upload CAS, review-save revision và region assignment context đã được vá/kiểm tra; replacement acknowledgement và prediction replay payload vẫn chỉ được review một phần.
- WR-007 độc lập PASS 4/4 với DB tạm. Giới hạn giữ nguyên: kiểm schema column names và row minima, không xác nhận types, constraints, indexes hay nội dung/audit đầy đủ.
- QA xác nhận query MIS vẫn giới hạn `limit * 3` trước khi lọc; regression pagination chưa có trong root. Bài test dashboard metric kề bên pass 1/1 nhưng không kiểm chứng pagination/export; sửa WR-008 đang được thực hiện.
- Hook: direct Windows command và no-tool `codex exec --ephemeral` smoke pass, nhưng live Orca Codex panes vẫn báo `Hook failed / hook exited with code 1` sau thao tác tool. Screenshot `artifacts/go_live_2026_11_12/wr01-hook-live-screen-after-edits-20261110.png` shows the warning immediately after two Edit results in one pane, consistent with (but not proof of) PostToolUse; it contains no event label or stderr. Impeccable PostToolUse remains a candidate by matcher/timing; direct payload simulations return 0, so the runtime cause remains unknown.
- WR-010 fail-closed khi đổi HMAC key đã qua independent review; nhóm identity/access trên DB/data tạm pass 37 test với một cảnh báo deprecation PyTorch hiện hữu.
- Clean candidate full suite lịch sử: 1,617 passed, 24 failed, 4 skipped; read-only triage phân loại 2 lỗi code thuộc candidate, 9 lỗi environment/fixture và 13 chưa đủ traceback để kết luận. Candidate worktree không còn; chưa chạy lại trên root hiện tại. Root CRUD E2E pass 1/1 với dữ liệu tạm; candidate browser E2E cũ thiếu `frontend/app/capabilities-modal.js`.
- WR-014 độc lập xác nhận CAS upload, replay và rollback. WR-015 qua 13 Node tests và hai lượt Playwright E2E liên tiếp; revisions `0,1,1,3`, page errors 0, blocked writes 0. Một lượt trước sửa test đã fail vì lease heartbeat bị tính thành write; harness đã loại lease-control khỏi bộ đếm clinical writes/clinical API assertion và hai lượt mới đều PASS.
- WR-016 độc lập chạy `tests/test_region_clinical.py`: 24 passed. Stale interleaving trả 409 và không thêm child/audit rows. Cạnh tranh hai request chờ row-lock chưa được ép trực tiếp; kết luận serialize là inference từ CAS cùng parent row.
- WR-017 root serializer test được thêm vào nhóm identity/access; nhóm 29 tests pass và independent serializer probe trên candidate pass. Không có raw legacy PID trong list/detail; chưa coi đây là clinical validation.
- Git status snapshot lúc 12:03 có 220 path khác HEAD (155 tracked unstaged, 65 untracked), 0 staged. Đây là snapshot lịch sử, được cập nhật ở trạng thái 12:14 bên dưới. Chưa gộp worktree hay commit; các test browser dùng runtime/DB tạm.
- Independent startup/import QA trên dirty root thu thập 33 test và chạy 34 focused tests pass; điều này không thay thế clean-HEAD hoặc full-suite verification.
- Hook failure tái xuất hiện sau thao tác trong hai pane Codex/Orca: một sau sửa tài liệu War Room, một sau sửa `tests/test_model_selection.py`. Live screenshot preserves the immediate-after-Edit sequence but has no stderr/event. Direct PostToolUse payload mô phỏng với `Edit` và `apply_patch` đều exit 0; chưa khớp được live failure.
- Security containment: một diagnostic agent đã in credential Orca tạm vào raw tool output; giá trị không được chép vào code, docs hoặc artifact. Agent được yêu cầu không dump env values nữa. Orca CLI help/status không nêu thao tác rotate/reissue hoặc hot reload; chưa đổi hook configuration để tránh gián đoạn ba task đang chạy.

## WAR ROOM STATUS — 20:02 Bangkok

- **Remaining time:** khoảng 51 giờ 57 phút tới mốc 23:59 ngày 12/11.
- **P0:** WR-004's latest candidate is independently accepted for the scoped identity-import/privacy fix: helper returns null for every patient identifier, serializer fallbacks are removed, and persisted SYN linkage remains unchanged. Worker and independent QA each passed the revised **8-test** suite on disposable storage. It is not integrated, and the clean candidate still lacks WR-031's retired-route fix. WR-009/011 still lack clean integration acceptance; model readiness remains BLOCKED for missing genuine evidence.
- **P1/P2:** no recount. WR-030 isolated draft persistence remains IN_PROGRESS; clean-startup and mandatory browser workflows are not integrated.
- **Active agents:** WR-004 candidate and independent review are complete for focused scope. WR-030 implementer is active; its latest tests pass and graphify update is running in its own worktree. WR-031 role audit is complete; no role set was restored. WR-013 candidate/review complete, not integrated.
- **Completed and integrated tasks:** 0 worktree merges/commits; hold integration until all three original tasks close.
- **Tests passed / running:** WR-004 worker and independent QA each passed **8/8** on disposable SQLite; QA run took 13.85s with one Torch warning and `git diff --check` passed. WR-030 latest author-reported service **7/7**, API **6/6**, Node **3/3**, Ruff and diff-check pass; graphify update is running; no independent QA or browser E2E yet. WR-031 root correction workflow **4/4** on temp SQLite. WR-013 independent candidate **7/7** with `--noconftest`; directory-symlink behavior unverified. Python 1,748 / Node 196 are historical suite results, not current integrated verification.
- **New regressions:** independent QA confirmed the unreachable positive display state was removed; current clean-head storage identifiers remain undisplayed.
- **External blockers:** no independent model evaluation/clinical sign-off; manual clinical review remains disabled; hook event telemetry and T2 official receipt/approval remain unavailable; root is dirty and overlapping identity edits persist.
- **Highest risk:** **NO-GO** for clinical deployment; AI→review→report remains unproven and candidate integration is pending.
- **Next actions:** independently review the completed WR-004 candidate; finish WR-030 graph update and independent verification; retain WR-031 retired-route behavior and WR-004 identity fix in final assembly; preserve the no-merge-until-three-original-tasks-close rule.

## WAR ROOM STATUS — 19:54 Bangkok (historical snapshot)

- **Remaining time:** khoảng 52 giờ 05 phút tới mốc 23:59 ngày 12/11.
- **P0:** WR-004 latest candidate is not accepted. Worker reported 8 focused tests passing, but independent reviewer rejected its positive digest-as-display fixture as unreachable under clean-head storage/migration; author follow-up 3 is in progress to return null for all non-SYN rows. WR-031 role audit confirmed technician assignment was intentionally retired; dirty root's 410 fail-closed fix passed 4/4 correction-workflow tests on temporary SQLite. The clean WR-004 candidate still lacks that root retirement change. WR-009/011 still need clean integration acceptance. Model readiness remains BLOCKED on missing genuine evidence.
- **P1/P2:** no new recount. WR-030 manual-mask draft persistence is actively implementing in its isolated worktree. Clean startup, auth integration, mandatory clinical journeys, and report consistency still lack integrated acceptance.
- **WR-030 update:** implementer reports RED→GREEN service tests **6/6**, focused API tests **4/4**, and a passing Node regression for stale local-vs-server draft revision. The route focus isolates the reviews router because clean base imports fail on WR-004/WR-031; integrated app/browser E2E remains BLOCKED. Independent QA and exact durable evidence are pending.
- **Active agents:** WR-004 author on follow-up 3; independent reviewer will re-review. WR-030 implementer is active. WR-031 role-contract audit is complete; no unauthorized role set was restored. WR-013 candidate/review complete, not integrated.
- **Completed and integrated tasks:** 0 worktree merges/commits. Preserve the user's instruction to integrate after all three original tasks close.
- **Tests passed / running:** WR-004 reported 8 focused passes on temp storage, but suite has an unreachable positive case and is not accepted. WR-031 dirty-root correction workflow passed 4/4 with one existing Torch warning. WR-013 independent candidate suite passed 7/7 with `--noconftest`; junction and cleanup cases passed, symlink case unverified. Full Python 1,748 / Node 196 remains historical, not a current integration run.
- **New regressions:** independent reviewer constructed an impossible digest-as-display row; no production write path creates it, and startup migration rejects it. Worker is removing this unsupported positive contract.
- **External blockers:** model evidence and clinical sign-off absent; manual clinical review stays disabled; hook historical event details and T2 harness receipt/approval unavailable; current root is dirty with overlapping identity edits.
- **Highest risk:** release remains **NO-GO** for clinical use; AI→review→report is not demonstrated end to end, and WR-004 candidate is still under review.
- **Next actions:** finish WR-004 current-contract fix and independent review; advance WR-030 test/review; retain WR-031's tested 410 retirement path in final assembly; do not merge before original-task closure.

## WAR ROOM STATUS — 19:42 Bangkok (historical snapshot)

- **Remaining time:** khoảng 52 giờ 17 phút tới mốc 23:59 ngày 12/11.
- **P0:** WR-004's latest candidate binds the returned display value to its valid facility-scoped digest after two independent reviews found privacy gaps; the worker reports **8 focused tests passed** on disposable storage. Independent third-pass review is pending, so the candidate is not accepted/integrated. WR-031 audit found technician assignment was retired; root contains the 410 fail-closed router fix and the current correction test file passed **4/4** on temp SQLite. Clean candidate still needs that root change in the final integration. WR-009/011 still lack clean integration acceptance; model readiness remains BLOCKED for missing independent/clinical evidence.
- **WR-004 update:** worker's second follow-up binds the returned display value to its valid facility-scoped digest. It reports the mismatch regression red before fix and **8 focused tests passed** afterward; independent third-pass review is pending. Candidate is not integrated.
- **WR-031 update:** historical removal commit confirms technician assignment was intentionally retired; root's `corrections.py` returns 410 with Workstation guidance and does not restore SENIOR/TK roles. The focused root file passed **4/4**; clean candidate remains stale until final integration. Evidence: `artifacts/go_live_2026_11_12/wr031-clean-head-correction-role-import-20261110.md` and `artifacts/go_live_2026_11_12/wr011-retired-correction-regression-20261110.md`.
- **P1/P2:** không tái kiểm đếm ở checkpoint này; WR-030 P1 đã được thêm riêng. Clean startup, auth/role integration, mandatory clinical journeys chưa có integrated acceptance. WR-022–026 đã có focused evidence; directory-only visit linkage còn thiếu browser E2E.
- **Active agents:** WR-004 second fix is awaiting independent third-pass review. WR-031 role-contract audit is complete and its dirty-root fix was reverified; no new role implementation is assigned. WR-013 candidate/review are complete but not integrated. WR-030 implementer is active in its own worktree.
- **Completed and integrated tasks:** 0 commit/worktree merge. Ba task gốc chưa đều đóng; giữ nguyên lệnh không gộp worktree trước khi cả ba hoàn tất.
- **Tests passed / running:** WR-004 latest focused suite passed **8/8** per worker with one third-party warning; independent third-pass re-run is pending. WR-031 root `tests/test_correction_workflow.py -q` passed **4/4**, one existing Torch warning, with temporary SQLite/data. Clean-candidate broad collection still stops before test bodies on its retired-router import. WR-013 independent follow-up passed **7/7** on candidate with `--noconftest`; junction/cleanup passed; symlink-specific behavior remains unverified. Full-suite 1,748 Python/196 Node are separate historical evidence, not integrated reruns.
- **New regressions:** two candidate-only display-ID privacy gaps were independently reproduced; worker reports both mitigations and added tests, with final independent confirmation pending.
- **External blockers:** AI model evidence/clinician sign-off còn thiếu; clinical manual-review API vẫn fail-closed; historical hook telemetry và T2 official receipt/approval chưa có. Root dirty và có edit trùng identity files.
- **Highest risk:** **NO-GO** cho clinical deployment; AI→review→report chưa chạy end-to-end và candidate WR-004 chưa integrate.
- **Next actions:** obtain independent acceptance of WR-004's latest candidate; retain WR-031's retired-route 410 behavior when assembling the final tree; complete WR-030 scoped implementation/review; keep integration pending three original tasks; continue T3 journeys with synthetic/temp data.

## WAR ROOM STATUS — 19:22 Bangkok (historical snapshot)

- **Remaining time:** khoảng 52 giờ 37 phút tới mốc tạm tính 23:59 ngày 12/11.
- **P0:** WR-004 worker tái hiện đúng lỗi import sạch, bổ sung helper hiển thị ID theo facility và bỏ fallback trả `SYN-*`. Independent QA xác nhận scoped import fix và rerun **2/2** test trên storage tạm; tuy vậy phát hiện helper vẫn có thể trả giá trị `anonymized_pid` bất kỳ không có tiền tố `SYN-`. Đã giao follow-up trong cùng Orca Run để kiểm chứng/gia cố provenance trước khi chấp nhận. Chưa đánh dấu DONE, chưa tích hợp. Bộ identity rộng hơn dừng trước khi test chạy vì `corrections.py` thiếu export `CORRECTION_TECHNICIAN_ROLES`. WR-009/011 vẫn thiếu clean-integration acceptance; model readiness vẫn BLOCKED vì thiếu bằng chứng độc lập/lâm sàng.
- **P1:** 6 thẻ còn IN_PROGRESS/VERIFYING; clean startup, auth/role integration và mandatory clinical journeys chưa có integrated acceptance.
- **P2:** 1 thẻ còn IN_PROGRESS (WR-018); 9 DONE trong phạm vi focused verification. WR-022–026 đã qua focused regression; WR-024/025 và WR-026 có independent review; directory-only visit linkage còn thiếu browser E2E.
- **Active agents:** WR-004 author nhận follow-up kiểm tra/gia cố provenance; independent review đầu đã xong với scoped PASS và một privacy risk cần xử lý. WR-013 candidate và independent review đều xong, nhưng chưa tích hợp do còn chờ ba task gốc và các thay đổi trùng file ở root. Manual-mask persistence design/plan đã ghi nhận; implementer được giao một worktree riêng, không mở model gate.
- **Completed and integrated tasks:** 0 commit/worktree merge. WR-022–025 và MIS fixes vẫn nằm trong shared dirty root; giữ nguyên lệnh không gộp worktree trước khi cả ba task gốc hoàn tất và từng phần được phân loại.
- **Tests passed / running:** WR-004 author và independent QA mỗi lượt đều chạy `tests/import_smoke/test_cases_router_import_regression.py`: **2 passed** trên SQLite/data tạm; lượt QA mất 12.37s, có một Torch deprecation warning. `git diff --check 8f3f2ec...` đạt. Broad `tests/test_patient_identity.py tests/test_patient_id_optional_r2.py` dừng ở collection/import do `CORRECTION_TECHNICIAN_ROLES` thiếu, trước khi test chạy hoặc DB được dùng. Provenance follow-up đang chờ; không thay thế integrated full suite. Các bộ lịch sử 1,748 Python / 196 Node và rerun T2 8 Python / 17 Node vẫn là phạm vi riêng như ghi ở checkpoint 19:09.
- **New regressions:** chưa ghi nhận; candidate chưa tích hợp.
- **External blockers:** thiếu bằng chứng genuine independent/clinician validation và owner sign-off; manual-only review save chưa có persistence contract; hook historical event data và T2 harness receipt/approval chưa có. WR-004 import fix đã được scoped independent review chấp nhận, nhưng provenance guard còn follow-up; root vẫn bẩn và sửa trùng `cases.py`/`patient_identity.py`.
- **Highest risk:** release vẫn **NO-GO** vì AI evidence gate và mandatory AI→review→report chưa có journey hoàn chỉnh; clean-head fix chưa được review/integrate.
- **Next actions:** close WR-004 provenance follow-up and independently review it; reconcile candidate against overlapping root changes without overwriting either; implement/test the separate manual-mask draft contract; continue T3 critical journeys; preserve no-merge rule until all original tasks finish.

## WAR ROOM STATUS — 19:09 Bangkok (historical snapshot)

- **Remaining time:** khoảng 52 giờ 50 phút tới mốc tạm tính 23:59 ngày 12/11.
- **P0:** Independent audit confirmed WR-004 is a missing export in `backend/services/patient_identity.py` at HEAD, not a missing module. At this historical snapshot the clean-worktree worker had reproduced the import failure; dispatch projection said `start_unknown`, and no post-fix test was yet observed. Dirty root resolves the import but replaces the old `SYN-*` persistence contract with scoped HMAC; final integration and legacy migration behavior remain open. WR-009/011 likewise have no clean-integration acceptance. AI-001/model readiness remains BLOCKED for absent independent-test and clinician evidence.
- **P1:** 6 thẻ còn IN_PROGRESS/VERIFYING, including WR-001 while historical hook telemetry is unavailable; 7 thẻ DONE trong phạm vi focused dirty-root verification. WR-005 journey severity is tracked separately; clean startup, auth/role integration and mandatory clinical journeys still lack integrated acceptance.
- **P2:** 1 thẻ còn IN_PROGRESS (WR-018); 9 DONE trong phạm vi focused verification. WR-022–026 đã qua focused regression; WR-024/025 và WR-026 có independent review. WR-026 chưa có browser E2E và directory-only visit linkage chưa được kiểm tra.
- **Active agents:** WR-013 first-pass independent review completed; its digest-only allowlist residual and three test assertions had been assigned back to the candidate fixer, followed by another independent review. WR-004 Orca dispatch was live with transcript evidence of import-failure reproduction; no code change or passing regression result was then observed. Read-only manual-review contract audit is in progress. Read-only P0 identity audit, model-readiness/manual-fallback reviews, WR-001 follow-up, and T2 five-finding review are recorded; T1, T2's scoped review, WR-024/025, and WR-026 reviews are complete.
- **Completed and integrated tasks:** 0 commit/worktree merge. WR-022–025 source/test changes cùng MIS fixes vẫn trong shared dirty root; chỉ gộp worktree sau khi cả ba task gốc hoàn tất và từng phần được phân loại.
- **Tests passed / running:** post-WR-026 `full-pytest-post-wr026-20261110.log`: **1,748 passed, 1 skipped, 0 failed, 3 warnings** in 434.87s using disposable SQLite/media. `npm-test-post-wr026-20261110.log`: **196/196**; `npm-type-check-post-wr026-20261110.log`: JavaScript syntax checked 60 modules, no static type analysis. Fresh T2 rerun in this turn passed **8 Python tests** (one existing PyTorch FutureWarning) and **17 Node tests**; report `artifacts/go_live_2026_11_12/t2-current-rerun-20261110.md` preserves the initial stale-node selector error and corrected successful invocation. Latest doctor E2E exited 0 with product status `BLOCKED_MANUAL_REVIEW_PERSISTENCE_UNAVAILABLE`: no AI predictions, manual viewer loaded both sides, brush changed a 195-pixel local draft while the AI mask stayed empty, save was blocked by `manual_review=false`, 0 review writes, 0 page errors. Screenshots/JSON are in `artifacts/go_live_2026_11_12/doctor-workflow-manual-fallback-verified-20261110/`. Independent model-gate focus passed **2/2** with one existing PyTorch FutureWarning; checkpoint SHA-256 matched the manifest, and readiness remained blocked by missing linked evidence. Focused case/visit regression 15/15; targeted API and history-copy tests 1/1 each; label tests 2/2; Ruff and `git diff --check` passed; graphify update completed. Earlier MIS focus 9/9 and admin browser E2E passed. Workstation E2E covered 25 mocked clinical writes/0 unexpected blocked writes/0 page errors; it is not live inference. WR-013 independent reviewer reran seven candidate tests with `--noconftest` (**7 passed in 44.88s**); normal pytest collection still stops in `tests/conftest.py` on WR-004's missing `patient_display_id`. PowerShell parse, `py_compile`, `git diff --check` passed; junction resolution and success/failure cleanup restoration were verified, while symlink-specific behavior remains unverified on this host. Evidence: `artifacts/go_live_2026_11_12/wr013-independent-candidate-review-followup-20261110.md`. Current WR-001 controlled Edit and no-tool Stop probes show no hook failure.
- **New regressions:** WR-026 RED reproduced the missing link-state field and false “unlinked” UI label; green checks now confirm privacy-preserving case/visit link state, distinct linked/unlinked labels, and the history notice. Earlier fixes resolve doctor UUID vs review username mismatch, missing assignment matches, O-RADS 0 collapsed into “Chưa ghi nhận”, and the missing incomplete-evaluation label. Admin browser test checks the backend filename and passes.
- **External blockers:** Genuine independent/clinician validation evidence and owner sign-off; manual-only review save remains fail-closed. The current review schema requires `prediction_id`, the persistence service loads that prediction and compares the saved mask to its raw mask, and the frontend's `/api/workspace/.../manual-review` path has no backend route; enabling it needs an explicit manual-only provenance/audit contract, not a bypass. Historical hook event/exit metadata and T2 official harness decision receipt/formal plan approval remain unavailable. At this snapshot the clean-HEAD import repair and post-fix verification were pending.
- **Highest risk:** NO-GO giữ nguyên do clean startup baseline và fail-closed model evidence gate; mandatory AI→review→report chưa có journey hoàn chỉnh.
- **Next actions:** monitor WR-004 for a scoped fix and independently verify its clean-candidate identity contract; finish WR-013 filename binding and independent review; continue T3 acceptance and mandatory journey verification; keep the T2 plan approval receipt separate from the completed scoped review; do not enable manual review without a real persistence path and tests; keep clinical status `NOT READY` and release `NO-GO`. Preserve the no-merge instruction until all three original tasks are complete.

## WAR ROOM STATUS — 13:20 Bangkok (historical snapshot)

- **Remaining time:** khoảng 57 giờ 58 phút tới mốc tạm tính 23:59 ngày 12/11.
- **P0:** 3 task chưa đóng (WR-004/009/011); WR-009/011 có candidate fix trong dirty root, 0 verified từ clean HEAD.
- **P1:** 4 IN_PROGRESS, 4 VERIFYING, 6 DONE (includes WR-020 focused isolation and WR-021 green full-suite gate); WR-001 remains VERIFYING after one controlled fresh-session Edit did not show a hook failure. WR-005 severity depends on mandatory journeys and is not included in this count.
- **P2:** 4 DONE (WR-014/015/016/019); WR-018 credential containment IN_PROGRESS; WR-022 cross-facility aggregate scope and WR-023 CSV quoting IN_PROGRESS; WR-024 pagination and WR-025 chart/drilldown unit semantics VERIFYING.
- **Active agents:** MIS engineer is implementing two reproduced admin export fixes with test ownership; doctor E2E and model-readiness investigations completed. Readiness 503 is expected fail-closed because the configured checkpoint is candidate-only and lacks independent/clinical evidence; no model inference was run. The three independent WR-021 fixture agents completed; P5 prediction replay API regression passed author and independent QA; durable review receipt is still pending. Independent test-isolation QA completed. WR-011 and WR-019 QA are complete. T3's agent turn is done; its broad audit remains VERIFYING. T1 and T2 turns are done; T2 has no live terminal and its stored verifier verdict is FAIL pending a fresh durable review receipt. A new controlled hook Edit showed no visible failure, but the root cause is unknown.
- **Completed and integrated tasks:** 0 commit/worktree merge. WR-014–017 and focused WR-020 test isolation passed in the dirty root; none is packaged/released.
- **External blockers:** T1 plan approval waits on T2 a fresh durable review receipt; T2 stored verifier verdict is still FAIL until receipt is refreshed; T3 has mandatory journeys and MIS semantics under verification. Clinical/model readiness remains blocked by absent independent evaluation and clinician evidence; the 503 itself is expected fail-closed behavior. Safe restoration of the removed plugin source is not established from configured marketplaces.
- **Highest risk:** clean HEAD still fails collection due to identity import; readiness returned 503 and mandatory AI/CDSS/report/MIS journeys remain unverified; hook root cause and credential containment remain open.
- **Next actions:** finish the doctor E2E and MIS independent checks; refresh the T2 review receipt and reconcile stale bug-register rows; reconcile Task 3’s P0/P1 register; exercise a real editable doctor viewer journey and other mandatory paths; keep the model gate closed until genuine validation evidence exists; repeat a controlled writable Edit in a fresh Codex pane and capture event/command/stderr if exposed; safely assess credential expiry/reissue after active work settles.
- **Tests/evidence:** Current dirty-root `python -m pytest -q -p no:cacheprovider` passed 1,739, skipped 1, failed 0 in 421.79s with synthetic inherited DB/data/backup env; all four inherited targets remained absent. `npm test` passed 193/193 in 17.09s; `npm run type-check` passed `node --check` for 60 modules. Doctor E2E was run by QA twice and by coordinator once; all commands exited 0 with workflow status `BLOCKED` at inference HTTP 503, no predictions, and user-visible fallback. Synthetic flow created one study/two images, zero patient/patient-directory/prediction/review rows; page exceptions and failed network requests were empty, with one matching console/API error. Review/report/admin steps were not reached. Logs: `artifacts/go_live_2026_11_12/full-pytest-root-20261110.log`, `npm-test-root-20261110.log`, `npm-type-check-root-20261110.log`, and `doctor-e2e-root-20261110.log`. Other focused test evidence remains in the findings below.
- **New findings:** Fresh P5 review marks ordinary upload CAS, review-save lease acknowledgement, stale-region context, replacement acknowledgement, and fail-closed replay behavior resolved; replay API regression passed author and independent QA. Task 3’s register has 31 rows (P0 1, P1 12, P2 15, P3 3); after correcting duplicate WR-014/016 and replay rows, its tally is 28 fixed/retested, 0 in progress, and 3 open/blocked. WR-021 is closed with a green full Python suite. New synthetic repros confirmed WR-022: facility-admin A received cross-facility aggregate counts (2 cases/1 official review vs A's own 1/0); and WR-023: quoted/newline study code breaks CSV row shape. Both are P2 and being fixed. Source review also found WR-024 (reports screen says all cases while endpoint defaults to 100 with no pagination) and WR-025 (chart counts review rows while drilldown returns one latest-review row per study); both await explicit synthetic cardinality tests and unit-of-analysis review before any changes. A separate P0 clinical/model evidence blocker remains. Hook root cause/event telemetry remains unknown. A transient local agent-hook credential is treated as exposed; no supported rotation command is documented.
- **External blockers:** T1 plan approval waits on T2 a fresh durable review receipt; T2 stored verifier verdict is still FAIL until receipt is refreshed; T3 has mandatory review/report/admin journeys plus WR-022/023 fixes under verification. Clinical/model readiness remains blocked by absent independent evaluation and clinician evidence; the 503 itself is expected fail-closed behavior. Safe restoration of the removed plugin source is not established from configured marketplaces.
- **Highest risk:** clean HEAD still fails collection due to identity import; clinical/model readiness is legitimately blocked and mandatory review/report/MIS journeys remain unverified; cross-facility aggregate scope and CSV data integrity require fixes; hook root cause and credential containment remain open.
- **Next actions:** finish and independently test WR-022/023; reproduce WR-024/025 with controlled multi-row synthetic data and settle their counting unit; refresh the T2 review receipt and reconcile stale bug-register rows; reconcile Task 3’s P0/P1 register; validate remaining doctor viewer/report/admin journeys; keep the model gate closed until genuine validation evidence exists; repeat a controlled writable Edit in a fresh Codex pane and capture event/command/stderr if exposed; safely assess credential expiry/reissue after active work settles.
- **External blockers:** T1 plan approval waits on T2 a fresh durable review receipt; T2 stored verifier verdict is still FAIL until receipt is refreshed; T3 has mandatory journeys and MIS semantics under verification. Clinical/model readiness remains blocked by absent independent evaluation and clinician evidence; the 503 itself is expected fail-closed behavior. Safe restoration of the removed plugin source is not established from configured marketplaces.
- **Highest risk:** clean HEAD still fails collection due to identity import; readiness returned 503 and mandatory AI/CDSS/report/MIS journeys remain unverified; hook root cause and credential containment remain open.
- **Next actions:** finish the doctor E2E and MIS independent checks; refresh the T2 review receipt and reconcile stale bug-register rows; reconcile Task 3’s P0/P1 register; exercise a real editable doctor viewer journey and other mandatory paths; keep the model gate closed until genuine validation evidence exists; repeat a controlled writable Edit in a fresh Codex pane and capture event/command/stderr if exposed; safely assess credential expiry/reissue after active work settles.

## Task board

### Ba task trong ảnh Orca ban đầu

Ảnh được lưu tại `artifacts/go_live_2026_11_12/wr00-original-three-task-tabs-20261110.png`. Tên tab xác nhận ba luồng: apply findings vào spec, review vấn đề trong spec, và full-system audit. `orca worktree list` hiện chỉ thấy main worktree; tab T2 không có terminal handle hoạt động. `orca search "đặc tả"` tìm được session T2 cập nhật lúc 09:58 Bangkok; final message được đọc từ session log. Thử resume qua local Codex CLI bị Windows từ chối `CreateProcessW: Access is denied`, không tạo process hay thay đổi session. Ba trạng thái dưới đây dựa trên artifact/session evidence, không dựa vào suy đoán tên tab.

| Field | Task 1 — Áp dụng findings vào SYSTEM_SPEC | Task 2 — Kiểm tra vấn đề trong đặc tả | Task 3 — Audit and repair full system |
|---|---|---|---|
| Task ID / Severity | T1 / P1 gate tài liệu | T2 / P1 review gate; các finding cụ thể trong verifier report phần lớn được đánh giá P2 | T3 / audit toàn hệ thống; report phân loại P0–P3 |
| Module | Plan và evidence ledger cho `SYSTEM_SPECIFICATION.md` | P5 bounded source review / CAS and clinical-write contracts | 21 vùng chức năng; backend backup, frontend recovery UI, pytest DB/storage isolation |
| Problem | Cần cập nhật spec dựa trên evidence đã đối chiếu | Review packet phát hiện code review FAIL; plan/spec approval chưa thể đi tiếp | Audit còn P0 AI/model readiness blocked; doctor E2E dừng fail-closed ở inference 503; MIS export có cross-facility aggregate và CSV malformed; review/report/admin chưa được chạy trong E2E |
| Root cause | Plan draft đã xong; spec đối chiếu 88 finding; independent content/reference review PASS. Plan/phase receipt status remains pending only because no harness writer is available | Historical stored verifier report has code-review FAIL; current independent review and fresh focused tests pass all five scoped findings; formal plan-approval receipt remains separate | Theo register hiện tại: 36 findings (P0:1, P1:12, P2:20, P3:3); 33 fixed/retested, 0 in progress, 3 open/blocked. TEST-ISO mismatch and upload-CAS/replay duplicates resolved; WR-022–026 are fixed/retested in focused scope. Product journeys and clean integration remain open. |
| Owner | Pane T1 “Áp dụng findings vào SYSTEM_SPEC” (turn done) | Pane T2 “Kiểm tra vấn đề trong đặc tả”; session cuối cập nhật 09:58 Bangkok; Commander + identity reviewer fix/retest | Pane T3 “Audit and repair full system” (turn done); Commander + independent QA theo dõi |
| Dependencies | T2 cross-check completed; preserve evidence limits. Harness receipt and clinical sign-off are separate gates | Fix actionable findings, fresh independent review; tests/decision receipt nếu gate yêu cầu | Independent QA theo từng sửa đổi; clean integrated test baseline; AI readiness/clinical sign-off vẫn riêng |
| Files | `plans/261109-2221-system-spec-operational-readiness/`; `SYSTEM_SPECIFICATION.md` | `plans/reports/p5-review-bounded-20261110/`; 17 packet files và source ranges được ghi trong report | `reports/full-system-audit-2026-11-08/`; admin MIS source/tests và audit artifacts |
| Status | DONE — docs-only deliverable and independent content/reference review PASS; harness receipt and clinical sign-off remain separate pending gates | DONE — bounded five-finding review passed independent review and fresh Python/Node reruns. Official harness receipt/formal plan approval remains pending separately | VERIFYING — WR-022–026 FIXED/RETESTED in focused scope; mandatory journeys and clean integration remain open |
| Fix / Tests | All 88 unique DEF rows have dispositions and evidence limits; independent pointer review PASS. `git diff --check` pass. No product tests were relevant to this docs-only task | Fresh rerun: Python 8 passed/1 warning with disposable SQLite; Node 17/17. One initial stale test selector was corrected before the passing run. Replacement UI reachability and PostgreSQL concurrency are still outside scope | Full Python suite before WR-026: 1,747/1 skipped/0 failed. Post-WR-026 case/visit regression 15/15, targeted API/history copy 1/1 each, Node label tests 2/2; earlier MIS focus 9/9, `npm test` 194/194, syntax check 60 modules; AI path remains fail-closed at HTTP 503 |
| Evidence | `SYSTEM_SPECIFICATION.md:2220`, `:2233`, `:2349`; agent cross-check 88/88; diff-check pass | `plans/reports/p5-review-bounded-20261110/verifier-report.md`; independent review `artifacts/go_live_2026_11_12/t2-five-findings-independent-review-20261110.md`; fresh rerun `artifacts/go_live_2026_11_12/t2-current-rerun-20261110.md` and `.json`; no official harness decision receipt | `reports/full-system-audit-2026-11-08/01-AUDIT_SUMMARY.md`, `03-BUG_REGISTER.md`, `09-RELEASE_READINESS.md`; logs under `artifacts/go_live_2026_11_12/`; model readiness is expected HTTP 503 while evidence gate is closed |
| Completion | 88 dispositions and independent spec/reference review passed. No implementation, test, runtime, or clinical claim is implied; missing harness receipt/sign-off stays separate | Five scoped findings have current independent-review and focused-test evidence. This closes the bounded review task, not plan approval or clinical validation | P0 AI/model evidence blocker closed only with approved validation evidence; P1 mandatory path fixed and independently retested; required journeys produce repeatable evidence; no clinical validation is inferred |

### WR-001 — Truy nguyên và xử lý thông báo hook failure

- **Severity:** P1, giữ nguyên cho tới khi xác định tác động; chưa đủ bằng chứng xếp P0.
- **Module:** SDLC hooks / command runner.
- **Problem:** the inspected screenshot shows `Hook failed / hook exited with code 1` immediately after two file edits. It does not show the hook event, command, or stderr; timing alone does not identify the cause.
- **Root cause:** chưa xác định. A completed pane claimed Impeccable removal; read-only checks now show the configured Codex home does not reference Impeccable and its known cache directory is absent. These checks do not prove that the plugin caused the exit 1 or that all active processes reloaded configuration.
- **Owner:** Commander; read-only root-cause review and controlled smoke follow-up.
- **Dependencies:** cần lấy hook event/command từ config/runtime log trước khi sửa.
- **Files:** user `~/.codex/config.toml`, plugin `hooks/hooks.json`/`impeccable.cmd`; `.agents/hooks.json` trong repo đang bị xóa nhưng chưa có quan hệ nhân quả.
- **Status:** VERIFYING — the current Codex inventory has no Impeccable entry, and both a fresh Orca-managed Edit and the current worktree preview after real edits show no hook failure. The historical root cause remains unknown because the event, command, and stderr are unavailable.
- **Fix:** no hook/config changes were made in this session. The current inventory and filesystem checks show Impeccable absent from the configured Codex home. Treat this as current-state evidence only; do not attribute the historical exit 1 to Impeccable or a stale process.
- **Tests:** `codex plugin list --json` exited 0; current inventory has 8 installed plugins, 0 available entries, and no Impeccable match. Current config has no Impeccable/PostToolUse reference and the checked plugin tree has no Impeccable path. A fresh Orca-managed Edit succeeded; after repository edits, the current Orca preview had no `Hook failed` or exit-1 text. Screenshot still shows two historical Edit-adjacent failures without event label/stderr.
- **Evidence:** `artifacts/go_live_2026_11_12/wr001-root-cause-followup-20261110.md`; `artifacts/go_live_2026_11_12/wr001-current-config-runtime-verification-20261110.md`; prior probes and screenshot remain linked in `artifacts/go_live_2026_11_12/`.
- **Completion:** current controlled edits continue without a hook warning; if the failure recurs, capture event, command, stderr, and exit metadata before making a causal change. Historical cause may remain unknown if the affected runtime telemetry is unavailable.

#### Runtime evidence update — 10 Nov, 18:32 Bangkok

- `/hooks` on Codex CLI v0.167.0 shows one active `PostToolUse` and one active `Stop` hook from `~/.codex/hooks.json`; both use the same Orca wrapper under `%USERPROFILE%/.orca/agent-hooks/`.
- A controlled Edit and a no-tool turn both completed without a visible hook failure. F2 exposed only usage-quota warnings.
- Read-only inspection of the wrapper found a final `exit /b 0`; this does not establish the historical runtime exit code. No configuration was changed or hook disabled.
- Historical root cause remains UNKNOWN. Evidence: `artifacts/go_live_2026_11_12/wr001-current-hooks-live-probe-20261110.md`.

### WR-002 — CAS/lease/revision của đường ghi lâm sàng

- **Severity:** P1.
- **Module:** Backend CAS, lease, inference/review writes.
- **Problem:** static verifier confirmed three actionable gaps: ordinary additional uploads skip case revision CAS; review-save leaves the client lease revision stale; region caliper/assessment writes can persist with old assignment context.
- **Root cause:** verified in the current 17-packet source review. Replacement acknowledgement and prediction replay payload remain partial/unconfirmed; duplicate prediction/audit writes were not found.
- **Owner:** Task 2 verifier completed; Commander owns remediation WR-014–016; independent QA will verify each fix.
- **Dependencies:** review packet bao gồm source/diff thật, đủ coverage và provenance; test DB tạm cô lập.
- **Files:** candidate nằm trong các file backend/frontend/tests đang dirty; exact owned set phải được chốt trong manifest trước review.
- **Status:** VERIFYING — the three actionable gaps are covered by WR-014–016 focused fixes and independent tests. The remaining gates are clean integration and the unavailable durable harness receipt; historical reviewer verdicts stay labeled historical.
- **Fix:** có thay đổi trong worktree nhưng chưa chấp nhận là hoàn chỉnh.
- **Tests:** verifier ran no tests by task constraint. Candidate full suite on identity worktree is 1,617 passed, 24 failed, 4 skipped; P5 fixes have not yet been verified by runtime regressions.
- **Evidence:** final report `plans/reports/p5-review-bounded-20261110/verifier-report.md`: evidence integrity PASS; code review FAIL. All 17 packet hashes/byte counts, 27 source hashes, and 73 source ranges matched. No source files were edited by the reviewers; no `hs-run`, tests, stage, commit, receipt, or P5 approval was created.
- **Completion:** route inventory, CAS semantics và side effects được review; regression test độc lập pass trên DB cô lập; E2E được ghi riêng, không suy ra từ API test.

### WR-003 — Đối chiếu findings vào `SYSTEM_SPECIFICATION.md`

- **Severity:** P1 (traceability/defense readiness).
- **Module:** Đặc tả và evidence ledger.
- **Problem:** spec needed a disposition for every DEF and axis-aware X/Y calibration requirements.
- **Root cause:** the initial plan was docs-only and had not been executed before the user's explicit authorization.
- **Owner:** Commander; original T1 agent supplied the docs-only reconciliation.
- **Dependencies:** preserve source/evidence limits and the `NOT READY` clinical/model status; no implementation proof is inferred.
- **Files:** `SYSTEM_SPECIFICATION.md`, `plans/261109-2221-system-spec-operational-readiness/`.
- **Status:** DONE — documentation-only acceptance and independent content/reference review passed.
- **Fix:** updated `SYSTEM_SPECIFICATION.md` with DICOM axis-aware calibration and one evidence-limited disposition per DEF-001–088. No source, schema, or test code was changed for this task.
- **Tests:** documentation review confirmed 88 unique rows, current anchors and evidence limits; `git diff --check` passed. Product tests were not applicable.
- **Evidence:** `SYSTEM_SPECIFICATION.md:2196-2349`; `artifacts/go_live_2026_11_12/t1-spec-reconciliation-independent-review-20261110.md`; `plans/261109-2221-system-spec-operational-readiness/`.
- **Completion:** content and pointer review passed; plan/phase harness receipt and clinical sign-off remain separate, explicitly pending gates.

### WR-004 — Baseline sạch, startup và test suite

- **Severity:** P0 (clean HEAD startup/import fails and the mandatory browser CRUD test cannot start the server).
- **Module:** Build, runtime, Python/JavaScript tests, database isolation.
- **Problem:** clean HEAD has a backend import failure; the browser CRUD test cannot start the isolated server.
- **Root cause:** clean HEAD's `backend/app/routers/cases.py:86` imports `patient_display_id` from an existing `backend.services.patient_identity` module, but the module at HEAD does not define that export. Candidate resolves the import without changing storage or migration and suppresses all unverified patient identifiers.
- **Owner:** Commander; isolated Orca Codex dispatch `ctx_232c6e61f11b` owns the clean-head fix; independent QA reviews before integration.
- **Dependencies:** chọn HEAD baseline và xác nhận test harness dùng DB tạm, không chạm dữ liệu thật.
- **Files:** `backend/services/patient_identity.py`, `backend/core/patient_identity.py`, `backend/app/routers/cases.py`, test fixtures/config, and Python/JavaScript test commands.
- **Status:** VERIFYING — worker candidate on clean branch `dungxoan31-creator/wr004-clean-head-identity-import` at base HEAD `8f3f2ec` passed an independent fourth-pass review for the scoped import/privacy fix. It is not integrated: root has overlapping edits to `cases.py` and `patient_identity.py`, and the user’s no-merge-until-three-original-tasks-complete rule remains active.
- **Fix:** candidate `patient_display_id()` returns `None` for every PatientModel identifier; create/list/detail serializer fallbacks to raw `anonymized_pid` are removed. Persisted `SYN-*` storage/linkage and migration are unchanged. No raw patient identifier is exposed by these response paths.
- **Tests:** worker and independent reviewer each passed the revised focused suite **8/8** on disposable SQLite/data; reviewer also passed `git diff --check`. The pre-fix privacy regression failed as expected. Clean HEAD still fails collection (exit 4) and the candidate broad collection remains blocked by WR-031's retired correction-router import. Baseline `npm test` 171/172 is historical clean-HEAD evidence; dirty-root Python 1,748/1 skipped and Node 196/196 are historical, not candidate integration proof.
- **Evidence:** baseline HEAD `8f3f2ecde3d2ab380894f72b966e5f5d0e4a79a5`; logs `artifacts/go_live_2026_11_12/baseline-js-20261110.log`, `baseline-collection-20261110.txt`, `full-pytest-root-wr02425-final-20261110.log`, `wr004-identity-legacy-focus-20261110.log`, and candidate report `C:/Users/PeaceD-Dung/orca/workspaces/UNet-Vinmec-KhoaLuan/wr004-clean-head-identity-import/artifacts/go_live_2026_11_12/wr004_clean_head_identity_import.md`; independent reviews `artifacts/go_live_2026_11_12/wr004-root-cause-readonly-20261110.md` and `wr004-clean-head-identity-contract-audit-20261110.md`. Worker reproduced missing export before fix. Clean worktree lacked `.venv`, so baseline browser helper used project interpreter; software evidence is not clinical validation.
- **Completion:** close the display-ID provenance risk; verify startup, collection, tests and required browser paths on the final integrated tree; preserve `patient_id: null` for unverified identity, prohibit fake IDs, and explicitly test the legacy `SYN-*` migration/compatibility contract with disposable storage.
- **Dispatch:** Orca Run `run_22cbed05d611`, Task `task_606e6d43efec`, worker `ctx_232c6e61f11b`; clean worktree `C:/Users/PeaceD-Dung/orca/workspaces/UNet-Vinmec-KhoaLuan/wr004-clean-head-identity-import`, based on `8f3f2ec`. Exact transcript shows active work despite the `start_unknown` projection. The prompt was not resent; no duplicate worker was created.

- **WR-004 update — 19:54 Bangkok:** QA third pass passed 8 tests but requested changes on the unreachable digest-as-display positive fixture; follow-up 3 asked the author to keep storage/migration unchanged and return null for every non-SYN value. The 8-test result was not accepted until reviewed.
- **WR-004 update — 20:42 Bangkok:** independent fourth-pass review **PASS** for the scoped import/privacy change: helper returns null for every identifier, serializer fallbacks are removed, and persisted SYN linkage is unchanged. Reviewer reran **8/8** focused tests and `git diff --check`; no integration or clean full-suite acceptance is claimed.

### WR-031 — Missing correction technician role export

- **Severity:** P0 (correction router import fails; broader pytest collection cannot reach tests).
- **Module:** Correction workflow, role authorization, clean-head application imports.
- **Problem:** `backend/app/routers/corrections.py` imports missing `CORRECTION_TECHNICIAN_ROLES` from `backend/services/correction_access.py`.
- **Root cause:** the access module currently defines case read/edit helpers only; it does not export the technician role set consumed by listing, assignment, and save authorization.
- **Owner:** Commander with independent role-contract audit; implementation owner to be assigned after role mapping is verified.
- **Dependencies:** none for role taxonomy analysis; preserve facility scoping and correction request ownership.
- **Files:** `backend/services/correction_access.py`, possibly `backend/app/routers/corrections.py`, and `tests/test_correction_workflow.py`.
- **Status:** VERIFYING — clean HEAD contains the missing-import defect, but history confirms the technician workflow was intentionally retired. The dirty root has a 410 fail-closed router and no restored role set; final clean integration remains pending.
- **Fix:** route aliases return qualified 410 guidance to use Workstation for editable cases; they perform no corrections, notifications, or audit writes.
- **Tests:** root `tests/test_correction_workflow.py -q` passed **4/4** on disposable SQLite with one existing warning. Earlier independent WR-011 evidence passed the targeted route test 1/1 and a 5-test correction/access regression; clean candidate still fails import until this root change is retained in integration.
- **Evidence:** `artifacts/go_live_2026_11_12/wr031-clean-head-correction-role-import-20261110.md`; `artifacts/go_live_2026_11_12/wr011-retired-correction-regression-20261110.md`.
- **Completion:** final assembled tree imports successfully; old technician-assignment aliases remain fail-closed with tested 410 guidance; no unsupported technician role is re-enabled.

### WR-005 — Luồng demo nghiệp vụ end-to-end và tính nhất quán dữ liệu

- **Severity:** P0/P1 tùy lỗi tái hiện trong mandatory journey.
- **Module:** Auth, case intake, image upload, AI/HITL, measurement, CDSS, reports, admin/MIS.
- **Problem:** báo cáo hiện có trạng thái BLOCKED/NOT TESTED; chưa có lần kiểm tra hiện hành xuyên frontend → API → persistence → report. AI readiness đang fail-closed; chế độ vẽ tay chưa được server hỗ trợ lưu.
- **Root cause:** model manifest vẫn candidate-only, validation-tuned, thiếu bằng chứng independent-test/clinician gắn với checkpoint. Dữ liệu nháp thủ công bị chặn bởi `manual_review=false` và API yêu cầu `prediction_id`.
- **Owner:** Backend, frontend, database/MIS và QA; chia file ownership sau baseline.
- **Dependencies:** startup ổn định, baseline test, model/checkpoint đã xác định và dữ liệu test được phép.
- **Files:** xác định bằng traceability matrix trước khi chia worktree.
- **Status:** VERIFYING/BLOCKED — synthetic doctor E2E reached the expected readiness 503. The manual viewer opens, but manual review cannot be persisted; assessment/report remain incomplete.
- **Fix:** no model or persistence gate was bypassed. The test now checks the fallback end to end through viewer navigation, bilateral image review, local brush editing, and the server-side save refusal. No product source was changed in this verification.
- **Tests:** `node tests/doctor_workflow_e2e.js` exited 0 with status `BLOCKED_MANUAL_REVIEW_PERSISTENCE_UNAVAILABLE`; no predictions or page errors, the local mask changed while its AI baseline stayed empty, and no review write was sent. Run used synthetic data and disposable SQLite/browser/server. Focused model readiness tests passed 2/2; the configured checkpoint hash matched its manifest, but evidence gates correctly keep it unavailable.
- **Evidence:** `artifacts/go_live_2026_11_12/doctor-workflow-manual-fallback-e2e-20261110.md`, JSON and screenshot under `artifacts/go_live_2026_11_12/doctor-workflow-manual-fallback-verified-20261110/`, and `artifacts/go_live_2026_11_12/model-serving-evidence-gate-20261110.md`. Earlier responsive intake evidence is under `doctor-workflow-post-wr026-20261110-1718/`. No AI inference, persisted manual review, assessment, report, or clinical correctness is claimed.
- **Completion:** các journey ưu tiên A–H được phân loại bằng run thực, persistence và screenshot/log; unsupported cases fail closed.

### WR-030 — Persist manual masks as draft-only, nonclinical data

- **Severity:** P1 (manual segmentation-edit recovery path is not persisted; AI/model clinical gate remains separate).
- **Module:** Workstation frontend, FastAPI review routes, SQLAlchemy persistence, synthetic E2E.
- **Problem:** without a prediction, brush edits stay in browser storage; the clinical review endpoint requires a prediction and no manual-draft API exists.
- **Root cause:** current review schema/service binds a review to an AI prediction; enabling `manual_review` or reusing `ReviewModel` would change report/status/learning semantics.
- **Owner:** `manual_mask_draft_impl` in isolated worktree `wr030-manual-mask-draft-persistence`; `/root/wr004_independent_review` is performing read-only independent review.
- **Dependencies:** WR-004 startup/import dependency for integrated browser proof. Manual clinical review remains fail-closed regardless of this task.
- **Files:** planned `backend/db/database.py`, `backend/schemas/schemas.py`, `backend/app/routers/reviews.py`, a dedicated draft service, `frontend/app/cases.js`, `frontend/app/state.js`, `frontend/app/review.js`, `frontend/app/viewer.js`, and focused tests.
- **Status:** IN_PROGRESS / REQUEST CHANGES — independent reviewer found a stale-draft data-loss path. The old candidate is unrecoverable; a fresh isolated worktree `wr030-manual-mask-recovery` has been created from clean base `8f3f2ec` for reimplementation. No integration.
- **Fix:** candidate uses append-only per-image drafts with `MANUAL_NO_AI`, explicit save/reload, separate CAS/idempotency; no prediction/review/status/revision/report/CDSS/active-learning writes. Product semantics remain draft-only.
- **Tests:** prior implementer checks on the deleted candidate were API **7/7**, service **7/7**, frontend Node **5/5**, Ruff, compileall, `git diff --check`, and `graphify update .`; independent rerun was BLOCKED because the checkout disappeared. These historical results are not reproducible evidence for the new worktree and do not cover conflict → edit → recovery. App/browser E2E remains BLOCKED.
- **Evidence:** `artifacts/go_live_2026_11_12/wr030-independent-review-20261110.md`, `artifacts/go_live_2026_11_12/wr030-recovery-task-spec-20261110.md`, `artifacts/go_live_2026_11_12/manual-mask-persistence-contract-audit-20261110.md`.
- **Completion:** saved mask reopens identically; invalid/stale/unauthorized writes fail without writes; independent verification proves clinical state remains unchanged; unavailable browser proof remains BLOCKED.

### WR-006 — Tích hợp worktree và provenance

- **Severity:** P1.
- **Module:** Git/coordination.
- **Problem:** root worktree currently has 231 compact `git status --short` entries; task ownership and commit boundaries are not fully classified.
- **Root cause:** ba task trước làm việc trên một worktree; không có commit/task branch được xác minh trong baseline.
- **Owner:** Commander.
- **Dependencies:** inventory per-task file ownership, review và test evidence.
- **Files:** toàn bộ dirty paths; không stage đại trà.
- **Status:** VERIFYING — 231 compact status entries, 0 staged; no worktree merge or commit has occurred. Candidate file overlap remains to be classified before integration.
- **Fix:** chưa tích hợp; sẽ tách commit theo task/độ tin cậy sau khi kiểm tra diff.
- **Tests:** regression sau mỗi integration; chưa chạy.
- **Evidence:** Git status snapshot trên; HEAD SHA ghi ở đầu tài liệu.
- **Completion:** mọi phần được giữ/sửa/hoãn có chủ sở hữu và bằng chứng; chỉ tích hợp commit đã review; worktree cuối có trạng thái giải thích được.

### WR-007 — Demo seeder phải kiểm tra DB trước khi báo đã seed

- **Severity:** P1.
- **Module:** Demo workspace bootstrap.
- **Problem:** các regression trước đây cho thấy fast path có thể báo `already_seeded` với DB corrupt, sai table hoặc sai columns.
- **Root cause:** implementation cũ chỉ kiểm tra SQLite integrity, table names và row-count lower bounds.
- **Owner:** `demo_seed_fix` sửa trong `warroom-architect-recon`; `admin_pagination_qa` thêm regression; Commander rà/QA độc lập.
- **Dependencies:** regression test temp-only; xác nhận không ghi vào dữ liệu thật; giải quyết DB thiếu, hỏng, sai table và sai column.
- **Files:** `scripts/seed_demo_workspace.py` và một test tập trung.
- **Status:** DONE (QA độc lập xác nhận 4/4 focused tests và temp-only probes).
- **Fix:** candidate validates SQLite integrity, required table names, manifest-backed row minima and actual column sets captured at seed time; additive columns are allowed; old manifests without schema evidence fail closed.
- **Tests:** `pytest --noconftest tests/test_seed_demo_workspace.py -q` exit 0, 4 passed in 8.20s; temp probes confirmed additive column acceptance, missing DB recovery, and old-manifest/corrupt/wrong-column rejection with DB bytes/hash preserved.
- **Evidence:** worktree `warroom-architect-recon`; independent QA confirms schema column names only and row-count minima (no types/constraints/indexes/contents; notification/audit counts not checked). Nothing staged or committed.
- **Completion:** DB hợp lệ với manifest mới được trả `already_seeded`; DB vắng được seed an toàn; DB hỏng/mismatch fail closed với lỗi rõ ràng, không bị thay thế; test pass và QA độc lập xác nhận.

### WR-008 — Phân trang MIS phải bao phủ hết bản ghi khớp

- **Severity:** P1 (có thể làm drilldown và export thiếu case theo bộ lọc).
- **Module:** Admin/MIS reports.
- **Problem:** source-inspected query window lấy `limit * 3` rows trước khi lọc; nếu kết quả khớp nằm sau window này, drilldown/export có thể thiếu row.
- **Root cause:** QA xác nhận `get_admin_drilldown_cases` giới hạn `limit * 3` trước khi áp dụng bộ lọc O-RADS/lesion/doctor; drilldown và CSV dùng chung đường query.
- **Owner:** `mis_focus_qa` implemented the narrow fix; independent QA and Commander review completed.
- **Dependencies:** synthetic test data trong temp DB; kiểm tra drilldown và CSV dùng chung scope/ordering; đánh giá chi phí query và thay đổi dữ liệu đồng thời.
- **Files:** `backend/app/routers/admin.py`, `tests/test_admin_pagination.py`.
- **Status:** DONE (focused dirty-root implementation and independent QA; release integration and large-scale benchmark remain open).
- **Fix:** studies stream in deterministic `created_at DESC, id DESC` order with batched image/review loading; filters are applied before the JSON match limit. CSV calls the same filter/order path with no match limit.
- **Tests:** implementer reports two regression tests failed before the fix and passed after. Independent `python -m pytest -q -p no:cacheprovider tests/test_admin_pagination.py tests/test_admin_reports.py` passed 3 tests with one existing Torch deprecation warning; test data used a temporary SQLite DB. The initial QA command could not resolve `python` (exit 9009); the recorded retry resolved the project `.venv` and passed.
- **Evidence:** `artifacts/go_live_2026_11_12/wr08-independent-recheck-20261110.log`. Regression covers a doctor match after 1,501 newer nonmatching studies, CSV with 501 matching records beyond the JSON 500-row limit, and matching order. `git diff --check` and Graphify update passed. No very-large-dataset benchmark; CSV still materializes all rows/content in memory.
- **Completion:** the tested drilldown returns the late match within its requested limit, CSV exports all 501 synthetic matching rows in expected order, and the admin report regression passes. Do not infer clean-baseline integration or large-scale performance from these focused tests.

### WR-009 — Khôi phục import/startup của router cases

- **Severity:** P0.
- **Module:** Backend startup / patient identity.
- **Problem:** `pytest --collect-only -q` trên checkout sạch không load được `tests/conftest.py` vì import `backend.app.main` thất bại.
- **Root cause:** tại HEAD `8f3f2ec`, `backend/app/routers/cases.py:86` import `patient_display_id` từ `backend/services/patient_identity.py`, nhưng module tại HEAD không định nghĩa hàm đó.
- **Owner:** `identity_p0_review` triển khai trên branch cô lập `warroom/identity-fix-20261110`; Commander review/tích hợp sau Task2; QA độc lập xác minh.
- **Dependencies:** review toàn bộ thay đổi patient identity; xử lý WR-010; chạy collection/import và focused identity tests trên DB tạm.
- **Files:** `backend/app/routers/cases.py`, `backend/services/patient_identity.py`, `tests/test_patient_identity.py`, `tests/conftest.py`.
- **Status:** VERIFYING — the WR-004 candidate passed independent review for the scoped import/privacy fix, but is not integrated; WR-031 still blocks broad clean-candidate collection.
- **Fix:** candidate returns `None` for all PatientModel identifiers and removes raw-ID response fallbacks; storage and migration remain unchanged.
- **Tests:** clean HEAD baseline `pytest --collect-only -q` exits 4 due missing `patient_display_id`. Current dirty root focused collection exits 0 with 33 tests; focused correction/identity/startup/case group passes 34 tests. Dirty-root Uvicorn smoke passed liveness and DB health but readiness returned 503 because `model_ready=False`; server stopped and temp DB/data paths were verified. Historical candidate full pytest was 1,617 passed, 24 failed, 4 skipped; triage is recorded, but none of the candidate failures is confirmed on current root.
- **Evidence:** clean worktree `warroom/baseline-20261110` at SHA `8f3f2ecde3d2ab380894f72b966e5f5d0e4a79a`; root QA used temp SQLite/data and cleared inherited DB/data/HMAC env vars. Root pass does not prove clean-HEAD or full application startup. Baseline log `artifacts/go_live_2026_11_12/baseline-collection-20261110.txt`; dirty-root smoke `artifacts/go_live_2026_11_12/wr009-dirty-root-server-smoke-20261110.log`; historical triage `artifacts/go_live_2026_11_12/wr004-historical-candidate-failures-triage-20261110.md`; readiness is not model or clinical evidence.
- **Completion:** app import và full pytest collection pass; focused identity tests xác nhận facility/key scoping, legacy handling, key-rotation behavior và fail-closed behavior; candidate được review, không làm lộ source IDs.

### WR-010 — Patient HMAC key rotation không được tách lịch sử bệnh nhân

- **Severity:** P1 (data integrity; có thể tạo patient row thứ hai cho cùng source ID sau đổi key).
- **Module:** Patient identity / intake.
- **Problem:** lookup hiện dùng digest từ key đang hoạt động; khi key ID đổi, digest mới không khớp row cũ, rồi code có thể insert patient mới.
- **Root cause:** source-inspected trong candidate tại `backend/services/patient_identity.py` (lookup dòng 40–43, insert dòng 59 theo QA); test hiện có không bao phủ key rotation.
- **Owner:** Commander port fail-closed guard vào dirty root; independent review/test hoàn tất.
- **Dependencies:** chọn hành vi an toàn (controlled migration hoặc fail closed); test bằng temp SQLite, không dùng hồ sơ bệnh nhân thật.
- **Files:** `backend/services/patient_identity.py`, `tests/test_patient_identity.py` hoặc test mới tập trung.
- **Status:** DONE (independent focused identity review and temporary-DB tests passed).
- **Fix:** facility-scoped stale HMAC mappings now fail closed before insert; no synthetic `SYN-*` IDs or legacy re-key behavior was introduced.
- **Tests:** TDD key-rotation regression failed before fix and passed after; independent group `pytest -q -p no:cacheprovider tests/test_patient_identity.py tests/test_patient_id_optional_r2.py tests/test_visit_patientless_study.py tests/test_database_startup_safety.py tests/test_case_laterality.py` passed 37 tests with temporary DB/data and one existing Torch deprecation warning.
- **Evidence:** `artifacts/go_live_2026_11_12/wr10-identity-independent-recheck-20261110.log`. Visit raw-ID exposure is covered separately by WR-017.
- **Completion:** đổi key không tự tạo patient row trùng; dữ liệu hiện hữu được resolve hoặc request bị chặn rõ ràng; test pass và reviewer xác nhận.

### WR-011 — Khôi phục import contract correction access

- **Severity:** P0 (backend test collection/startup blocker).
- **Module:** Correction authorization / backend imports.
- **Problem:** sau khi candidate khôi phục `patient_display_id`, normal pytest collection dừng ở `backend/app/routers/corrections.py:24`, import thiếu `CORRECTION_TECHNICIAN_ROLES` từ `backend/services/correction_access.py`.
- **Root cause:** router cũ cho bác sĩ giao công việc mask cho kỹ thuật viên, xung đột với strict two-actor rule; role không thể được thêm để làm import xanh. Không có frontend caller trong code search hiện tại.
- **Owner:** `identity_p0_review`, mở rộng trong `warroom/identity-fix-20261110`; Commander review và QA xác minh độc lập.
- **Dependencies:** retire rõ ràng API; giữ authentication và không đổi dữ liệu correction cũ; WR-009 trước hoặc song song.
- **Files:** `backend/app/routers/corrections.py`, `backend/services/correction_access.py`, `tests/test_correction_workflow.py`, `tests/test_audit_remediation_regression.py`.
- **Status:** VERIFYING — root HTTP 410 retirement fix passed `tests/test_correction_workflow.py` 4/4 on disposable SQLite; clean HEAD still has the missing-import defect until final integration.
- **Fix:** retire các endpoint technician-assignment với HTTP 410. Detail hiện nói luồng phân công đã ngừng; với ca còn cho phép chỉnh sửa, bác sĩ mở ca trong Workstation để hiệu chỉnh mask và lưu rà soát. Không cấp vai trò mới hoặc xóa correction record.
- **Tests:** candidate focus trước đây pass 31 tests. Red/green follow-up: test đầu fail đúng vì detail thiếu hướng dẫn; sau cập nhật detail, route regression pass 1/1, nhóm correction/access pass 5/5, và independent QA rerun final test pass 1/1 trên SQLite tạm. Test kiểm tra 5 alias không xác thực → 401, 5 alias DOCTOR → 410 đúng detail, no extra rows, và các trường snapshot của correction/notification/audit/study/image cũ không đổi. Một PyTorch deprecation warning hiện hữu.
- **Evidence:** `.agents/rules/strict_medical_ai.md` §1 cấm TECHNICIAN/trung gian; independent source review xác nhận UI doctor có viewer, mask tools và lưu review nhưng signed/locked case không sửa được; `rg` không tìm thấy frontend caller cho retired aliases; quyết định `DEC-dungxoan31-2` trong `docs/decisions.md` và D-012 tại `docs/GO_LIVE_DECISIONS.md`; `artifacts/go_live_2026_11_12/wr011-retired-correction-regression-20261110.md`.
- **Completion:** clean integrated import/collection; independent route regression confirms authorization, qualified response, and unchanged selected fields of existing correction, notification, audit, study, and image records; separate browser journey exercises the doctor viewer for an editable case; no legacy data is removed. Clinical validity is not implied.

### WR-012 — Chặn role trung gian đọc ca đã ký sơ bộ

- **Severity:** P1 (authorization boundary / possible clinical data exposure).
- **Module:** Case reads / correction access policy.
- **Problem:** `require_case_read_access()` currently grants `SENIOR` and `TK` access when a study is `SIGNED_PRELIM`; project policy permits only DOCTOR and ADMIN actors.
- **Root cause:** legacy intermediate-role exception in `backend/services/correction_access.py`; five `cases.py` routes call this helper.
- **Owner:** `identity_p0_review` on `warroom/identity-fix-20261110`; Commander review and independent QA.
- **Dependencies:** facility isolation tests; preserve same-facility DOCTOR access and deny ADMIN/unknown clinical roles unless an explicit admin route permits access.
- **Files:** `backend/services/correction_access.py`, affected `backend/app/routers/cases.py` read routes, focused case authorization tests.
- **Status:** VERIFYING — focused candidate suite passed 31 DOCTOR allow / SENIOR-TK-ADMIN deny tests; the authorization change is not integrated or independently accepted on the final tree.
- **Fix:** candidate changes clinical case reads to DOCTOR-only after facility checks; no user role is being added.
- **Tests:** independent candidate focused suite passed 31 tests, including same-facility DOCTOR access and SENIOR/TK/ADMIN denial cases.
- **Evidence:** Graphify query identified the helper and source mapping found five route call sites. Full candidate suite remains red; no code is integrated.
- **Completion:** signed-prelim reads remain available to authorized same-facility DOCTOR users; SENIOR/TK are denied; facility isolation and existing ADMIN-only admin pages remain intact.

### WR-013 — Demo workspace phải giữ synthetic-only guard và khởi động được

- **Severity:** P1 (demo environment could accept real data if the guard is disabled).
- **Module:** Demo launcher / synthetic data boundary.
- **Problem:** clean HEAD sets APP_SYNTHETIC_DEMO_MODE=0 while an existing regression expects 1; the candidate isolates seed/runtime paths, but its seeder does not verify seed fixture bytes against the trusted allowlist. The guard validates uploads, not already-seeded images.
- **Root cause:** candidate checks fixture existence and copy hash consistency but never checks the source digest against the allowlist. Independent review also found temp-root creation before containment validation and launcher environment/location not restored in an interactive PowerShell session.
- **Owner:** `/root/wr013_fix` owns the candidate and is implementing filename-bound fixture verification; `/root/wr013_worktree_review` completed the first independent review and will re-review the follow-up; Commander owns final integration after all three original tasks close.
- **Dependencies:** preserve fail-closed synthetic guard; test only with synthetic fixtures and temporary paths.
- **Files:** scripts/run_demo_workspace.ps1, tests/test_runtime_configuration.py, tests/test_audit_remediation_regression.py.
- **Status:** VERIFYING — candidate-only follow-up is independently reviewed and remains unintegrated. No merge until all three original tasks close and final integration is reviewed.
- **Fix:** candidate checks trusted fixture SHA-256 before any manifest/secret/DB/upload writes; resolves the requested temp root and existing parents (including junctions) before creation and rejects outside roots before mutation; restores environment, current location, and `$ErrorActionPreference` in nested `finally` blocks. Filename-to-digest binding is pending.
- **Tests:** independent follow-up ran seven candidate test IDs with `--noconftest`: **7/7 passed**; Graphify/Python/PowerShell/diff checks passed. Normal collection remains blocked by clean-base WR-004. Junction containment passed, but Windows denied directory symlink creation (WinError 1314), so symlink-specific behavior remains unverified. Full app startup not run.
- **Evidence:** preflight `artifacts/go_live_2026_11_12/wr013-candidate-preflight-20261110.md`; first independent review `artifacts/go_live_2026_11_12/wr013-independent-candidate-review-20261110.md`; candidate `C:/Users/PeaceD-Dung/.codex/worktrees/e1ea/UNet-Vinmec-KhoaLuan`, branch `codex/wr-013-synthetic-demo-launcher`; it shares root HEAD and its files overlap distinct root edits. Fixer previously reported `graphify update .` completed in candidate and created untracked `graphify-out/`. No stage/commit; no full startup or clinical workflow is claimed.
- **Completion:** demo launcher starts with synthetic-only mode enforced, allowlisted fixture hashes configured, non-synthetic upload/metadata rejected, and tests pass using temporary DB/data paths.

### WR-014 — Additional image upload phải CAS theo revision ca

- **Severity:** P2 (verified static CAS gap; data integrity risk during concurrent case edits).
- **Module:** Image upload / case lease.
- **Problem:** ordinary additional-image upload to an existing active case persists image/file/audit state without expected revision or case revision advancement.
- **Root cause:** upload route rejects X-Case-Expected-Revision for non-replacement uploads and calls lease validation without expected_revision or advance_revision.
- **Owner:** Commander; independent QA completed, follow-up rollback regression QA pending.
- **Dependencies:** preserve lease-free first upload to a PENDING case; check upload callers and idempotent replay behavior.
- **Files:** backend/app/routers/inference.py, upload caller(s), tests/test_case_revision_cas.py or focused upload tests.
- **Status:** DONE (independent QA confirmed main lifecycle and the post-CAS rollback follow-up).
- **Fix:** active case uploads now require a valid lease and current expected revision; successful writes advance the case revision transactionally and return the persisted revision. Frontend sends and acknowledges each sequential upload revision; lease-free first PENDING upload stays unchanged.
- **Tests:** initial TDD regression failed because an active-case upload without revision returned 200. Independent QA: `pytest -p no:cacheprovider -q tests/test_image_reupload_lifecycle.py tests/test_case_leases.py` 27/27; `node --test tests/test_upload_revision.mjs` 4/4; added `test_active_upload_rename_failure_rolls_back_case_revision` independently passed 1/1. Combined WR-014–016 run: 52 passed.
- **Evidence:** `artifacts/go_live_2026_11_12/wr14-wr16-focused-20261110.log`; DB and upload roots are pytest temp paths. QA confirmed lease-free first upload, replacement replay, stale request no-side-effects and rollback after revision bump.
- **Completion:** focused CAS/idempotency tests and caller integration pass without changing PENDING first-upload behavior.

### WR-015 — Review save phải đồng bộ lease expected revision

- **Severity:** P2 (verified workflow reliability defect; next edit can receive 409).
- **Module:** Viewer review save / lease state.
- **Problem:** server review-save advances case revision, but viewer onSaved updates only c.review_revision; immediate prediction/calibration can send the old revision from lease state.
- **Root cause:** review-save acknowledgement does not call the lease revision acknowledgement method.
- **Owner:** `e2e_crud_triage`; independent QA complete.
- **Dependencies:** preserve server conflict handling; only adopt the exact server-acknowledged revision.
- **Files:** frontend/app/viewer.js, tests/test_review_save.mjs.
- **Status:** DONE (runtime viewer path and retry lease behavior independently verified).
- **Fix:** viewer exposes `retryPendingReview()` through its live lease closure; main's `online` retry uses it, so a successful retry applies the acknowledged server revision to the active lease.
- **Tests:** independent Node suite `node --test tests/test_main_review_retry.mjs tests/test_review_save.mjs` 13/13; real viewer Playwright E2E passed twice after lease-control requests were excluded from clinical-write accounting. Failed retry kept revision 1; successful retry advanced the lease and next calibration used revision 3. `node --check` and targeted `git diff --check` passed.
- **Evidence:** `artifacts/go_live_2026_11_12/wr15-workstation-e2e-post-lease-trace-fix-run1-20261110.log` and `...run2-20261110.log`. One earlier run exposed the harness misclassifying the 15-second lease heartbeat; the assertion accounting was corrected, not removed.
- **Completion:** next prediction/calibration uses the acknowledged revision after save; failed/stale saves do not advance lease state.

### WR-016 — Region writes phải khóa và kiểm lại assignment context

- **Severity:** P2 (verified clinical-context race; old region context may be persisted).
- **Module:** Region caliper and CDSS assessment persistence.
- **Problem:** service reads region context, then renews lease without case expected revision or a post-lease context recheck; concurrent region assignment can make the subsequent child write stale.
- **Root cause:** caliper/assessment child revisions do not CAS the parent Study assignment revision.
- **Owner:** Commander; independent source/test QA complete.
- **Dependencies:** serialize with region assignment's Study revision update; preserve idempotent replay and no-millimeter behavior when calibration is invalid.
- **Files:** backend/services/region_clinical_service.py, backend/services/case_lease_service.py if needed, tests/test_region_clinical.py.
- **Status:** DONE (deterministic stale-context tests and independent review passed; direct concurrent lock-wait test not run).
- **Fix:** child writes capture the parent Study revision, validate the lease against it, perform a revision-matched no-op Study update to serialize with assignment CAS, and re-read/confirm the same current assignment under that transaction before persisting.
- **Tests:** new deterministic interleaving test failed before the fix: both caliper and assessment returned 200 after a newer assignment was persisted. After the fix, both reject with 409 and no child/audit rows. Combined upload/lease/region focused suite: 52 passed, 1 PyTorch deprecation warning.
- **Evidence:** `artifacts/go_live_2026_11_12/wr14-wr16-focused-20261110.log`; independent `pytest -p no:cacheprovider -q tests/test_region_clinical.py` passed 24 tests using temp DB/data. Review confirmed assignment and child writes update/CAS the same Study row; direct concurrent lock-wait scheduling was not exercised, so serialization detail remains a database-locking inference.
- **Completion:** context check and write are serialized against assignment updates; stale requests persist nothing and valid writes/replays pass.

### WR-017 — Visit responses không được lộ raw legacy patient ID

- **Severity:** P1 (patient identity privacy/data leakage).
- **Module:** Visit list/detail serializers.
- **Problem:** visit serializer returns visit.patient.anonymized_pid directly, including unverified legacy source IDs.
- **Root cause:** visit response bypasses the facility-scoped patient_display_id serializer used by case responses.
- **Owner:** identity review read-only reconciliation; Commander root regression; independent QA completed.
- **Dependencies:** preserve facility scoping; return null for unverified/legacy identity with no raw fallback.
- **Files:** identity candidate backend/app/routers/visits.py and focused visit serializer tests.
- **Status:** DONE (root list/detail serializer and regression verified with temporary data).
- **Fix:** list/detail serialize through `patient_display_id(visit.patient, facility_id=visit.facility_id)` with no raw fallback.
- **Tests:** identity/access focused group passed 29 tests; independent candidate visit/patientless suites passed 8 tests and a specific legacy-ID probe passed 1 test.
- **Evidence:** `artifacts/go_live_2026_11_12/identity-access-focused-20261110.log`; independent probe confirmed raw legacy IDs are hidden, same-facility verified pseudonym is retained, and cross-facility ID is null. No real data used.
- **Completion:** no visit response exposes an unverified/raw ID; a same-facility scope-v1 HMAC pseudonym remains visible; legacy `SYN-*` or other unverified values stay withheld. Legacy continuity semantics are tracked separately.

### WR-018 — Contain credential exposure from Orca hook diagnostics

- **Severity:** P2 (developer-tool credential exposure; no patient record or application credential is evidenced in the captured artifact).
- **Module:** Local Orca/Codex agent hooks.
- **Problem:** an investigator diagnostic printed a transient Orca hook credential to that agent's raw tool output. The value was not copied into repository docs, source, or captured artifacts; the original conversation output may retain it.
- **Root cause:** raw environment diagnostic emitted a secret value instead of a presence-only result.
- **Owner:** Commander; `identity_p0_review` is checking safe credential lifecycle steps.
- **Dependencies:** determine whether credential expires with its pane/session and whether a supported reissue can occur without disrupting current task panes.
- **Files:** local user settings only; no repository source/config change is authorized by this task.
- **Status:** IN_PROGRESS.
- **Fix:** agent was instructed to stop printing environment values and redact any further diagnostics. No rotation/reissue has been done.
- **Tests:** `orca agent hooks status --json` reports managed Codex hooks enabled; CLI help exposes `status`, `on`, and `off`, but no rotate/reissue or hot-reload operation. Current-shell check recorded only `TokenPresent=true`, never the value.
- **Evidence:** investigation message from `identity_p0_review`; no secret value is stored in War Room or evidence artifacts.
- **Completion:** obtain a supported rotation/reissue or expiry confirmation; verify the old credential is no longer accepted without interrupting or corrupting the three active task workstreams; keep all evidence redacted.

### WR-019 — Backup archive containment and intake recovery visibility

- **Severity:** P2.
- **Module:** Backup service and frontend recovery controls.
- **Problem:** when the backup store is nested under the media directory, a media-inclusive backup can copy its own backup workspace; an archive-write failure can leave partial/staging files; `.actions { display:flex }` can visually override the native `hidden` state on settled recovery controls.
- **Root cause:** media copy lacked a resolved-path exclusion for the backup store; archive output was written directly to the final path; CSS did not enforce `[hidden]` against the generic flex rule.
- **Owner:** Task 3 implementation pane; independent QA `identity_p0_review`.
- **Dependencies:** synthetic temp DB/media and isolated browser fixture only.
- **Files:** `backend/services/backup_service.py`, `tests/test_backup_service_sandbox.py`, `frontend/css/workspace.css`, `tests/test_intake_recovery_visibility.mjs`.
- **Status:** DONE for focused scope; not a production backup/restore acceptance.
- **Fix:** excludes backup descendants while copying media; creates a staged archive and publishes it with `os.replace` only after a complete write; closes SQLite connections through `finally`; cleans staging on failure; explicitly hides `.intake-recovery[hidden]`.
- **Tests:** independent QA ran `pytest -q tests/test_backup_service_sandbox.py` → 4 passed, 1 existing PyTorch warning, with temp DB/data and `tmp_path`; `node --test tests/test_intake_recovery_visibility.mjs` → 1 passed in standalone Chromium. No production restore drill or broad npm/Python suite verified after P6.
- **Evidence:** `artifacts/go_live_2026_11_12/wr019-p6-independent-qa-20261110.md`; Task 3 summary `reports/full-system-audit-2026-11-08/01-AUDIT_SUMMARY.md`.
- **Completion:** the independent focused tests pass; larger system acceptance, current full-suite status, production restore and clinical-readiness remain separate gates.

### WR-020 — Isolate pytest DB and storage from inherited shell targets

- **Severity:** P1 (test-runtime data safety; `DATABASE_URL` can take precedence over the fixture's default `APP_DB_PATH`).
- **Module:** Pytest bootstrap, SQLAlchemy configuration, data/media/backup directories.
- **Problem:** inherited database and storage environment variables could direct pytest outside its disposable runtime.
- **Root cause:** `tests/conftest.py` used `setdefault` for `APP_DB_PATH` and `APP_DATA_DIR`, while `backend/db/database.py` gives `DATABASE_URL` precedence.
- **Owner:** Task 3 implementation; independent QA by `hook_failure_investigation`.
- **Dependencies:** synthetic inherited targets only; no patient data.
- **Files:** `tests/conftest.py`, `tests/test_pytest_database_isolation.py`, `tests/test_database_url_safety.py`.
- **Status:** DONE — focused harness isolation and later dirty-root full suite pass; clean-baseline verification remains separate.
- **Fix:** force `DATABASE_URL`, `APP_DB_PATH`, `APP_DATA_DIR`, and `APP_BACKUP_DIR` beneath a new disposable root; validate the URL/dialect and effective DB/data/upload/backup paths before importing the app.
- **Tests:** independent `python -m pytest -q -p no:cacheprovider tests/test_pytest_database_isolation.py tests/test_database_url_safety.py` → 3 passed, 1 existing PyTorch deprecation warning. Synthetic inherited targets were not created; effective DB, data, upload and backup paths stayed under the fixture root. T3 also reports Ruff and graphify update pass.
- **Evidence:** `reports/full-system-audit-2026-11-08/evidence/pytest-isolation-2026-11-10.log`; independent QA result; `reports/full-system-audit-2026-11-08/03-BUG_REGISTER.md` TEST-ISO-001.
- **Completion:** focused harness isolation is independently verified; the later full suite also passed with all inherited target paths absent. Clean-baseline verification remains separate.

### WR-021 — Resolve three full-suite test environment/fixture mismatches

- **Severity:** P1 verification gate; no product defect is confirmed by these failures.
- **Module:** Python test fixtures for backup isolation, runtime configuration, and stored prediction replay.
- **Problem:** Current root full pytest ran 1,736 passed, 1 skipped, and 3 failed in 432.69 seconds.
- **Root cause:** (1) nested-backup test inherited `APP_BACKUP_DIR` outside its `data_dir`, so it did not build the nested directory scenario its assertion checks; (2) runtime child inherited `DATABASE_URL`, which has precedence over `APP_DB_PATH`; (3) replay redaction unit test omitted persisted/current review revisions, so the new fail-closed replay contract correctly returned 409 before reaching redaction assertions.
- **Owner:** Commander; independent QA agents own one test file each.
- **Dependencies:** three disjoint test-only corrections; focused pass; rerun full suite on disposable targets.
- **Files:** `tests/test_backup_service_sandbox.py`, `tests/test_runtime_configuration.py`, `tests/test_prototype_extensions.py`.
- **Status:** DONE for current dirty-root test gate; no assertion was weakened and no product code change was needed.
- **Fix:** each test now explicitly establishes the intended nested backup directory, APP_DB_PATH-only child process, or valid replay revision context.
- **Tests:** exact three-test focused group passed 3/3 with synthetic inherited environment; full `python -m pytest -q -p no:cacheprovider` passed 1,739, skipped 1, failed 0 in 421.79s. All four inherited target paths remained absent.
- **Evidence:** `artifacts/go_live_2026_11_12/wr021-focused-20261110.log`; `full-pytest-root-20261110.log`; independent red/green reports from the three file owners.
- **Completion:** each focused test passes without changing its purpose/assertions; full Python suite passes with no known failing tests and all persistence targets remain inside the disposable fixture.

### WR-022 — Giới hạn dataset summary export theo facility

- **Severity:** P2 (tenant data isolation; aggregate counts only, no patient rows returned).
- **Module:** Admin dataset summary export / facility scoping.
- **Problem:** Facility-admin A nhận `total_cases_cataloged=2`, `total_verified_ground_truth=1`, dù dữ liệu A có 1 study và 0 official reviews; study và review còn lại thuộc facility B.
- **Root cause:** `/api/admin/export-dataset` đếm toàn bộ `StudyModel` và official `ReviewModel`; route được bảo vệ ở router-level nhưng handler không nhận `current_user` và không áp dụng facility scope.
- **Owner:** MIS engineer; independent QA after implementation.
- **Dependencies:** giữ global-admin view toàn hệ thống; facility-admin chỉ thấy aggregate facility của mình; response không thêm IDs/PII.
- **Files:** `backend/app/routers/admin.py`, `tests/test_tenant_admin_hardening.py`.
- **Status:** DONE for dirty-root MIS scope and regression; clean integration remains open.
- **Fix:** `/api/admin/export-dataset` now uses the existing facility-scoped study/review queries; a facility admin sees only its facility aggregates, while global admin sees system totals. The response remains aggregate-only.
- **Tests:** independent focused MIS suite passed 18/18; full Python suite after WR-022/023 passed 1,741/1 skipped/0 failed. Fixtures use temporary SQLite.
- **Evidence:** `tests/test_tenant_admin_hardening.py::test_admin_dataset_export_scopes_aggregate_counts_by_facility`; `artifacts/go_live_2026_11_12/wr024-25-focused-python-20261110.log`; independent reviewer and QA reports.
- **Completion:** facility-admin A returns 1/0; global admin returns 2/1; both requests remain authenticated; no IDs/PII are returned.

### WR-023 — Sửa CSV để bảo toàn dấu phẩy, quote và newline

- **Severity:** P2 (export data integrity).
- **Module:** Admin case and doctor-productivity CSV exports.
- **Problem:** a synthetic study code containing comma, double quote, and newline parses as two malformed CSV records instead of one eight-column record.
- **Root cause:** fields are interpolated manually into quoted strings without CSV quote escaping or embedded newline handling.
- **Owner:** MIS engineer; independent QA after implementation.
- **Dependencies:** preserve UTF-8 BOM, existing headers, filenames, and data columns.
- **Files:** `backend/app/routers/admin.py`, `tests/test_admin_reports.py`.
- **Status:** DONE for the two export routes in the dirty root; clean integration remains open.
- **Fix:** both exports now use `csv.writer`, preserving UTF-8 BOM, filenames, exact headers, and all rows while correctly quoting comma, quote, and newline characters.
- **Tests:** exact-header and CSV round-trip assertion passed; independent focused MIS suite passed 18/18; full Python suite after the fix passed 1,741/1 skipped/0 failed. All data was synthetic and temporary.
- **Evidence:** `tests/test_admin_reports.py::test_admin_csv_exports_round_trip_commas_quotes_and_newlines`; `artifacts/go_live_2026_11_12/wr024-25-focused-python-20261110.log`; independent reviewer and QA reports.
- **Completion:** `csv.reader` recovers every field in one complete row with the intended columns for both export endpoints.

### WR-024 — Đối chiếu giới hạn phân trang với nội dung MIS

- **Severity:** P2 (report completeness, pending runtime confirmation).
- **Module:** Admin report drilldown frontend/API pagination.
- **Problem:** the reports UI claimed to show all cases, but with 101 persisted synthetic studies the default API returned 100 rows while CSV returned all 101; there was no way to view row 101 in the UI.
- **Root cause:** `/api/admin/reports/cases` defaulted to `limit=100`; the frontend sent no offset and had no continuation control. The CSV route explicitly passed `limit=None`.
- **Owner:** Commander; independent source reviewer assigned.
- **Dependencies:** preserve filters and deterministic ordering across pages; retain complete CSV export.
- **Files:** `backend/app/routers/admin.py`, `frontend/app/admin-reports.js`, `tests/test_admin_pagination.py`, `tests/test_admin_analytics_ui.mjs`, `tests/test_frontend_clinical_copy.py`.
- **Status:** DONE — focused, independent browser, and full Python regression passed; no clean-HEAD integration claim.
- **Fix:** API now accepts `offset`; UI requests 100 rows plus a sentinel and exposes an accessible “Tải thêm 100 ca” control. Filters persist across pages and CSV remains unpaginated. The subtitle now explains that CSV exports all matching results.
- **Tests:** RED reproduced data-window and unit mismatches. Final combined pagination/latest-review/CSV/copy focus passed 9/9; `npm test` passed 194/194; `npm run type-check` checked JavaScript syntax across 60 modules; Ruff and graphify pass; full Python suite passed 1,747/1 skipped/0 failed.
- **Evidence:** `artifacts/go_live_2026_11_12/wr024-25-red-20261110.log`; `artifacts/go_live_2026_11_12/full-pytest-root-wr02425-final-20261110.log`; `artifacts/go_live_2026_11_12/wr024-25-facility-focus-green-20261110.log`; `artifacts/go_live_2026_11_12/wr024-25-admin-browser-e2e-20261110.log`; independent review `artifacts/go_live_2026_11_12/wr024-25-independent-review-20261110.md`.
- **Completion:** pagination returns every matching case once across >100 rows; filter state and CSV remain complete; independent review and full regression pass.

### WR-025 — Chốt đơn vị đếm của biểu đồ và drilldown MIS

- **Severity:** P2 (metric interpretation, pending domain/runtime review).
- **Module:** Admin clinical category aggregations and report drilldown.
- **Problem:** with one synthetic study containing two images and two reviews, summary counted two O-RADS/lesion rows while drilldown returned one case using the latest review; chart UI labels the unit as “ca”. Doctor filters also use a registered user's UUID while review rows store the username; O-RADS 0 was collapsed into missing data.
- **Root cause:** analytics distributions iterated all `ReviewModel` rows, but drilldown selected one latest review per `Study`. The latest-review filter compared raw UUID to username. The summary initialized O-RADS 1–5 only, so technically incomplete O-RADS 0 cases were counted as “Chưa ghi nhận”.
- **Owner:** Commander + MIS QA; requires a clear metric definition before changing calculations.
- **Dependencies:** chart label and drilldown contract both define the unit as a case; review-event KPIs remain separately labeled as review events.
- **Files:** `backend/app/routers/admin.py`, `frontend/app/admin-reports.js`, `tests/test_admin_pagination.py`, `tests/test_frontend_clinical_copy.py`.
- **Status:** DONE — unit-of-analysis review, focused regressions, independent browser, and full Python regression passed; no clinical validation claim.
- **Fix:** O-RADS/lesion distributions use one deterministic latest review per study and include unreviewed studies in “Chưa ghi nhận”. Doctor filtering resolves persisted UUID/username aliases for reviews and matches pending assignment by canonical UUID. O-RADS 0 now has its own distribution key and neutral “Đánh giá chưa đầy đủ” UI badge. `total_reviews`, action metrics, and duration metrics remain review-event counts.
- **Tests:** RED separately reproduced three defects: UUID filter count was 1 instead of 2; O-RADS 0 summary key raised `KeyError`; UI lacked the incomplete-evaluation label. Final focus passed 9/9; facility isolation and browser E2E passed; full Python suite passed 1,747/1 skipped/0 failed.
- **Evidence:** `artifacts/go_live_2026_11_12/wr024-25-red-20261110.log`; `artifacts/go_live_2026_11_12/wr024-25-facility-focus-green-20261110.log`; `artifacts/go_live_2026_11_12/wr024-25-admin-browser-e2e-20261110.log`; `artifacts/go_live_2026_11_12/full-pytest-root-wr02425-final-20261110.log`; independent review `artifacts/go_live_2026_11_12/wr024-25-independent-review-20261110.md`.
- **Completion:** O-RADS/lesion distribution totals and category values match the filtered study drilldown; doctor filters resolve both persisted user UUID and username; review-event KPIs retain their explicit event unit.

### WR-026 — Phân biệt hồ sơ legacy bị ẩn mã với ca chưa liên kết

- **Severity:** P2 (legacy patient-history continuity and truthful UI state; no patient mismatch or source-ID disclosure reproduced).
- **Module:** Case/visit API response contracts, patient labels, patient-history grouping.
- **Problem:** A study linked to a legacy `PatientModel` correctly returns `patient_id: null` to avoid exposing an unverified value, but the UI labels it “Không gắn hồ sơ bệnh nhân.” `patients.js` then groups by study ID, so linked legacy studies appear as separate records with no comparison action.
- **Root cause:** The fail-closed serializer does not expose whether a patient link exists; the frontend interprets a missing safe display ID as absence of a database link.
- **Owner:** Commander; independent QA confirmed the API regression and reviewed the UI behavior.
- **Dependencies:** Preserve null `patient_id` for unverified records; never expose the internal patient UUID or create a replacement ID. Do not merge legacy history without a safe linkage key.
- **Files:** `backend/schemas/schemas.py`, `backend/app/routers/cases.py`, `backend/app/routers/visits.py`, `frontend/app/patient-labels.js`, `frontend/app/patients.js`, related API/UI tests.
- **Status:** DONE — scoped fix independently reviewed and focused regressions pass.
- **Fix:** Case and visit response contracts include non-identifying `patient_linked`; case history distinguishes linked records with withheld identifiers from unlinked records. History remains ungrouped unless a safe key exists.
- **Tests:** `tests/test_patient_id_optional_r2.py tests/test_visits_and_multifacility.py tests/test_visit_patientless_study.py` passed 15/15. Targeted API and history-copy tests each passed 1/1; `node --test tests/patient_labels.test.mjs` passed 2/2; Ruff and `git diff --check` passed. Independent QA confirmed no raw sentinel/internal UUID leakage. Tests use synthetic values and disposable SQLite.
- **Evidence:** `artifacts/go_live_2026_11_12/wr026-fix-independent-qa-20261110.md`.
- **Completion:** linked legacy records are labeled accurately; unlinked records remain distinct; no source ID, internal UUID, or generated patient ID is exposed. Browser E2E and directory-only visit linkage remain unverified; this is not clinical validation.

## Lệnh và nhịp cập nhật

- Ghi lại từng lần chạy test với commit, command, DB target, exit code và log path.
- Chỉ đóng task sau khi acceptance được QA độc lập xác nhận.
- Cập nhật task board sau mỗi checkpoint; mọi số liệu/report cũ phải gắn nhãn historical.
- Trạng thái NO-GO giữ nguyên cho tới khi P0/P1 blocker được xử lý trên baseline tích hợp, mandatory journeys qua kiểm chứng và giới hạn AI/lâm sàng được công bố đúng mức.
