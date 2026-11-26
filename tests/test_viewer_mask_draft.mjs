import assert from 'node:assert/strict';
import test from 'node:test';

const values = new Map();
globalThis.localStorage = {
  getItem: key => values.get(key) ?? null,
  setItem: (key, value) => values.set(key, String(value)),
  removeItem: key => values.delete(key),
};

const {
  clearDraft,
  draftKey,
  maskDraftKey,
  keepServerVersion,
  restoreDraft,
  restoreMaskDrafts,
  saveDraft,
  saveMaskDraft,
  state,
} = await import('../frontend/app/state.js?mask-draft-test');

test('per-image RLE drafts restore only against the matching study revision and clear after acknowledgement', () => {
  const matNa = new Uint8Array(512 * 512);
  matNa[17] = 1;
  matNa[8193] = 1;
  const study = {
    study_id: 'study-mask-draft',
    version: 4,
    images: [{ image_id: 'image-left', laterality: 'L', review: null, mask: matNa }],
  };
  state.user = { id: 'doctor-mask-draft' };
  state.case = study;
  state.draftConflict = null;
  state.dirty = false;

  assert.equal(saveMaskDraft(study, study.images[0]), true);
  const key = maskDraftKey(study.study_id, 'image-left');
  const saved = JSON.parse(values.get(key));
  assert.deepEqual(saved.mask_rle.shape, [512, 512]);
  assert.equal(saved.image_id, 'image-left');

  const reopened = {
    ...study,
    images: [{ image_id: 'image-left', laterality: 'L', review: null, mask: new Uint8Array(512 * 512) }],
  };
  assert.deepEqual(restoreMaskDrafts(reopened), ['L']);
  assert.equal(reopened.images[0].mask[17], 1);
  assert.equal(reopened.images[0].mask[8193], 1);
  assert.equal(state.dirty, true);

  saveDraft();
  const fullDraft = JSON.parse(values.get(draftKey(study.study_id)));
  assert.equal(Object.hasOwn(fullDraft.images[0], 'mask'), false,
    'the per-side RLE entry is the sole new mask snapshot');

  const staleRevision = { ...reopened, version: 5, images: [{ ...reopened.images[0], mask: new Uint8Array(512 * 512) }] };
  assert.deepEqual(restoreMaskDrafts(staleRevision), []);
  assert.equal(staleRevision.images[0].mask.some(Boolean), false);

  clearDraft();
  assert.equal(values.has(draftKey(study.study_id)), false);
  assert.equal(values.has(key), false);
});

test('stale mask-only drafts are archived and block overwrite until explicit server resolution, including reload', async () => {
  values.clear();
  state.user = { id: 'doctor-mask-recovery' };
  state.draftConflict = null;
  const study = {
    study_id: 'mask-only-conflict', version: 4,
    images: [{ image_id: 'left-image', laterality: 'L', review: null,
      mask: new Uint8Array(512 * 512), manual_review: false }],
  };
  study.images[0].mask[17] = 1;
  state.case = study;
  assert.equal(saveMaskDraft(study, study.images[0]), true);
  const key = maskDraftKey(study.study_id, 'left-image');
  const original = values.get(key);
  assert.equal(values.has(draftKey(study.study_id)), false, 'only the v2 mask exists');
  const server = { ...study, version: 5,
    images: [{ ...study.images[0], mask: new Uint8Array(512 * 512) }] };
  state.case = server;
  assert.equal(restoreDraft(server), false);
  assert.deepEqual(restoreMaskDrafts(server), []);
  assert.equal(state.draftConflict?.caseId, server.study_id,
    'a stale mask-only draft must create the same blocking conflict as a stale review draft');
  assert.deepEqual(state.draftConflict.draft.mask_drafts[0].draft, JSON.parse(original));
  const archive = [...values.entries()].find(([k, v]) => k.includes('.conflict.') && v.includes('mask_drafts'));
  assert.ok(archive, 'the stale mask is preserved before the server copy can be edited');
  server.images[0].mask[900] = 1;
  assert.equal(saveMaskDraft(server, server.images[0]), false);
  assert.equal(values.get(key), original);

  const reloaded = await import('../frontend/app/state.js?mask-conflict-reload');
  reloaded.state.user = state.user;
  reloaded.state.case = server;
  assert.equal(reloaded.restoreDraft(server), false);
  assert.deepEqual(reloaded.restoreMaskDrafts(server), []);
  assert.equal(reloaded.saveMaskDraft(server, server.images[0]), false,
    'a fresh module must also block replacement until resolution');
  reloaded.keepServerVersion();
  assert.equal(reloaded.state.draftConflict, null);
  assert.equal(reloaded.saveMaskDraft(server, server.images[0]), true);
  assert.equal(values.get(archive[0]), archive[1], 'the original archive is immutable after editing the server copy');
  assert.notEqual(values.get(key), original);
  assert.equal(server.images[0].manual_review, false);
  assert.equal(server.version, 5);
  reloaded.clearDraft();
  assert.equal(values.get(archive[0]), archive[1], 'a later save acknowledgement must retain the recovery archive');
});

test('multiple stills from one side retain separate masks and clinician calipers', () => {
  values.clear();
  const leftA = new Uint8Array(512 * 512);
  const leftB = new Uint8Array(512 * 512);
  leftA[1] = 1;
  leftB[2] = 1;
  const study = {
    study_id: 'multi-image-study',
    version: 2,
    images: [
      { image_id: 'left-a', laterality: 'L', width: 640, height: 480, review: null, mask: leftA,
        manualCalipers: [{ label: 'D1', points: [[20, 30], [120, 30]] }] },
      { image_id: 'left-b', laterality: 'L', width: 640, height: 480, review: null, mask: leftB,
        manualCalipers: [{ label: 'D2', points: [[40, 50], [40, 90]] }] },
    ],
  };
  state.user = { id: 'doctor-mask-draft' };
  state.case = study;
  state.draftConflict = null;
  assert.equal(saveMaskDraft(study, study.images[0]), true);
  assert.equal(saveMaskDraft(study, study.images[1]), true);
  assert.notEqual(values.get(maskDraftKey(study.study_id, 'left-a')), values.get(maskDraftKey(study.study_id, 'left-b')));
  saveDraft();

  const reopened = {
    ...study,
    images: study.images.map(anh => ({
      ...anh,
      mask: new Uint8Array(512 * 512),
      manualCalipers: [],
    })),
  };
  assert.deepEqual(restoreMaskDrafts(reopened), ['L:left-a', 'L:left-b']);
  assert.equal(reopened.images[0].mask[1], 1);
  assert.equal(reopened.images[1].mask[2], 1);
  assert.equal(restoreDraft(reopened), true);
  assert.deepEqual(reopened.images[0].manualCalipers, [{ label: 'D1', points: [[20, 30], [120, 30]] }]);
  assert.deepEqual(reopened.images[1].manualCalipers, [{ label: 'D2', points: [[40, 50], [40, 90]] }]);

  const invalid = JSON.parse(values.get(draftKey(study.study_id)));
  invalid.images[0].manual_calipers = [{ label: 'D1', points: [[20, 30], [640, 30]] }];
  values.set(draftKey(study.study_id), JSON.stringify(invalid));
  assert.equal(restoreDraft(reopened), false, 'out-of-bounds local calipers cannot be restored');
});

test('a stale per-image review prevents partial mask restoration and preserves every mask on resolution', () => {
  values.clear();
  state.user = { id: 'doctor-mixed-recovery' };
  state.draftConflict = null;
  const study = { study_id: 'mixed-mask-conflict', version: 4, images: [
    { image_id: 'left-a', laterality: 'L', review: null, mask: new Uint8Array(512 * 512) },
    { image_id: 'left-b', laterality: 'L', review: null, mask: new Uint8Array(512 * 512) },
  ] };
  state.case = study;
  study.images.forEach((anh, index) => {
    anh.mask[index] = 1;
    assert.equal(saveMaskDraft(study, anh), true);
  });
  const server = { ...study, images: study.images.map((anh, index) => ({
    ...anh, review: index === 1 ? { review_id: 'new-review' } : null,
    mask: new Uint8Array(512 * 512),
  })) };
  state.case = server;
  assert.deepEqual(restoreMaskDrafts(server), []);
  assert.ok(server.images.every(anh => !anh.mask.some(Boolean)),
    'the matching first image must not replace the server mask before a later conflict is discovered');
  assert.equal(state.draftConflict.draft.mask_drafts.length, 2);
  const archive = [...values.entries()].find(([key]) => key.includes('.conflict.'));
  keepServerVersion();
  assert.equal(state.draftConflict, null);
  assert.equal(values.get(archive[0]), archive[1]);
  assert.equal(values.has(maskDraftKey(study.study_id, 'left-a')), false);
  assert.equal(values.has(maskDraftKey(study.study_id, 'left-b')), false);
});

test('storage failure keeps a stale mask blocked and preserves the original working copy', () => {
  values.clear();
  state.user = { id: 'doctor-storage-recovery' };
  state.draftConflict = null;
  const study = { study_id: 'storage-mask-conflict', version: 4, images: [
    { image_id: 'left-a', laterality: 'L', review: null, mask: new Uint8Array(512 * 512) },
  ] };
  state.case = study;
  assert.equal(saveMaskDraft(study, study.images[0]), true);
  const key = maskDraftKey(study.study_id, 'left-a');
  const original = values.get(key);
  study.version = 5;
  const setItem = localStorage.setItem;
  localStorage.setItem = () => { throw new Error('synthetic quota exceeded'); };
  try {
    assert.deepEqual(restoreMaskDrafts(study), []);
    assert.equal(state.draftConflict.caseId, study.study_id);
    keepServerVersion();
    assert.equal(state.draftConflict.caseId, study.study_id, 'failed archive cannot resolve the conflict');
    assert.equal(saveMaskDraft(study, study.images[0]), false);
    assert.equal(values.get(key), original);
  } finally {
    localStorage.setItem = setItem;
  }
});

test('a mask draft from another clinician is never restored into the shared case', () => {
  values.clear();
  const study = {
    study_id: 'shared-workstation-study',
    version: 7,
    images: [{ image_id: 'shared-image', laterality: 'L', review: null, mask: new Uint8Array(512 * 512) }],
  };
  state.draftConflict = null;
  state.dirty = false;
  state.user = { id: 'doctor-a' };
  study.images[0].mask[321] = 1;
  assert.equal(saveMaskDraft(study, study.images[0]), true);
  const doctorAKey = maskDraftKey(study.study_id, 'shared-image');

  state.user = { id: 'doctor-b' };
  const doctorBKey = maskDraftKey(study.study_id, 'shared-image');
  const reopened = {
    ...study,
    images: [{ ...study.images[0], mask: new Uint8Array(512 * 512) }],
  };
  assert.deepEqual(restoreMaskDrafts(reopened), [],
    'a second clinician must not inherit an uncommitted mask draft for the same case');
  assert.equal(reopened.images[0].mask.some(Boolean), false);
  assert.notEqual(doctorAKey, doctorBKey);
  state.case = study;
  clearDraft();
  assert.equal(values.has(doctorAKey), true,
    'clearing the current clinician draft must not remove another clinician’s mask draft');
});

test('legacy unscoped mask drafts are preserved but flagged and never restored', () => {
  values.clear();
  const study = {
    study_id: 'legacy-mask-study',
    version: 3,
    images: [{ image_id: 'legacy-image', laterality: 'L', review: null, mask: new Uint8Array(512 * 512) }],
  };
  state.user = { id: 'doctor-a' };
  state.case = study;
  study.images[0].mask[900] = 1;
  assert.equal(saveMaskDraft(study, study.images[0]), true);
  const saved = JSON.parse(values.get(maskDraftKey(study.study_id, 'legacy-image')));
  values.set(`draft_mask_${study.study_id}_legacy-image`, JSON.stringify({ ...saved, schema_version: 1 }));

  state.user = { id: 'doctor-b' };
  const reopened = {
    ...study,
    images: [{ ...study.images[0], mask: new Uint8Array(512 * 512) }],
  };
  assert.deepEqual(restoreMaskDrafts(reopened), []);
  assert.equal(reopened.images[0].mask.some(Boolean), false);
  assert.equal(state.unattributedMaskDraft, true,
    'the viewer must warn that an old draft exists but has no safe owner attribution');
  assert.equal(values.has(`draft_mask_${study.study_id}_legacy-image`), true,
    'the unowned legacy data is not silently deleted');
  state.draftConflict = { caseId: study.study_id };
  assert.deepEqual(restoreMaskDrafts(reopened), []);
  assert.equal(state.unattributedMaskDraft, true,
    'a separate local-draft conflict must not suppress the legacy ownership warning');
});

test('stale empty draft without clinical edits does not trigger false draftConflict', () => {
  values.clear();
  state.draftConflict = null;
  state.user = { id: 'doctor-a' };
  const study = {
    study_id: 'empty-stale-draft',
    version: 1,
    images: [{
      image_id: 'img-1',
      laterality: 'L',
      review: null,
      notes: '',
      morphology: '',
      orads: '',
    }],
  };
  state.case = study;
  saveDraft();
  assert.ok(values.has(draftKey(study.study_id)));

  // Server version advances to 2, with no clinical edits in local draft
  const updatedServer = {
    study_id: 'empty-stale-draft',
    version: 2,
    images: [{
      image_id: 'img-1',
      laterality: 'L',
      review: null,
      notes: '',
      morphology: '',
      orads: '',
    }],
  };
  state.draftConflict = null;
  const restored = restoreDraft(updatedServer);
  assert.equal(restored, false);
  assert.equal(state.draftConflict, null, 'empty draft must be silently pruned without false conflict');
  assert.equal(values.has(draftKey(study.study_id)), false, 'stale empty draft is removed from storage');
});

test('stale draft with doctor notes triggers draftConflict to protect clinical work', () => {
  values.clear();
  state.draftConflict = null;
  state.user = { id: 'doctor-a' };
  const study = {
    study_id: 'edited-stale-draft',
    version: 1,
    images: [{
      image_id: 'img-1',
      laterality: 'L',
      review: null,
      notes: 'Bác sĩ đã ghi chú tổn thương nghi ngờ',
      morphology: 'Nang nhiều thùy',
      orads: 'O-RADS 3',
    }],
  };
  state.case = study;
  saveDraft();

  // Server version advances to 2
  const updatedServer = {
    study_id: 'edited-stale-draft',
    version: 2,
    images: [{
      image_id: 'img-1',
      laterality: 'L',
      review: null,
      notes: '',
      morphology: '',
      orads: '',
    }],
  };
  state.draftConflict = null;
  const restored = restoreDraft(updatedServer);
  assert.equal(restored, false);
  assert.equal(state.draftConflict?.caseId, 'edited-stale-draft', 'draft with clinician edits must declare a conflict');
});
