// Move existing controls without cloning them or changing their data bindings.
export function organizeAssessment(root) {
  const panel = root.querySelector('#clinicalPanel');
  if (!panel) return;
  // Routine flow: summary, morphology, O-RADS, notes. Rarely used tools live in the collapsed "Tùy chọn".
  const groups = [
    ['lesionFeatures', '', ['#iotaMorphology', '#oradsScore', '#oradsHelp', '#notes']],
    ['doctorConclusion', 'Tùy chọn', ['.clinical-morphology-chips', '#morphology', '.clinical-mask-menu', '#folliclePanel', '#ovaryVolumePanel', '#manualReviewMode', '#excludeReviewImage', '#reviewExclusionReasonField']],
    ['aiAnalysis', '', ['#segmentationDependencyWarning', '#reviewContentWarning']],
  ];
  for (const heading of panel.querySelectorAll(':scope > h3')) heading.remove();
  for (const [id, title, selectors] of groups) {
    const group = document.createElement(id === 'doctorConclusion' ? 'details' : 'section');
    group.className = 'assessment-group'; group.id = id;
    if (title) {
      const heading = document.createElement('summary'); heading.textContent = title;
      group.append(heading);
    }
    for (const selector of selectors) {
      const element = panel.querySelector(selector);
      if (!element) continue;
      if (selector === '.clinical-morphology-chips') {
        const nhan = document.createElement('span'); nhan.className = 'assessment-field-label'; nhan.textContent = 'Đặc điểm tổn thương';
        group.append(nhan);
        element.setAttribute('role', 'group'); element.setAttribute('aria-label', 'Đặc điểm tổn thương');
      }
      group.append(element.closest('label') || element);
    }
    panel.append(group);
  }
  // Existing viewer controllers retain their state bindings without exposing
  // the removed technical/research controls as an interactive UI section.
  const internal = document.createElement('div'); internal.id = 'viewerInternalData';
  internal.hidden = true;
  internal.setAttribute('aria-hidden', 'true');
  internal.setAttribute('inert', '');
  const classifierProvenance = document.createElement('p'); classifierProvenance.id = 'classificationProvenance'; classifierProvenance.className = 'small mono';
  internal.append(classifierProvenance);
  for (const selector of ['#modelHash', '#historyList', '#researchCandidateMount', '#regionReviewMount', '#regionCaliperStatus', '#regionCaliperRetry', '.timeline', '.clinical-mask-note', '#follicleReference', '#segmentationState']) {
    const element = panel.querySelector(selector);
    if (element) internal.append(element.closest('details') || element);
  }
  panel.append(internal);
  const save = root.querySelector('[data-action="save-review"]');
  if (save) {
    save.classList.remove('quiet'); save.classList.add('primary');
    const row = document.createElement('div'); row.className = 'clinical-footer-row';
    row.append(save);
    panel.querySelector('#aiAnalysis').append(row, panel.querySelector('#saveReviewHint') || '');
  }
}
