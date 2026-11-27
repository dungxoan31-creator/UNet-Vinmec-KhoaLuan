import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const source = readFileSync(new URL('../frontend/app/image-classification.js', import.meta.url),'utf8');
const { classificationText, classificationNote } = await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
assert.match(classificationText(null), /Chưa có gợi ý phân loại/);
assert.match(classificationText({status:'UNAVAILABLE'}), /Chưa có gợi ý phân loại/);
const text = classificationText({status:'ABSTAIN',probabilities:{simple_cyst:.4,normal_ovary:.35,teratoma:.25}});
assert.match(text, /Chưa đủ cơ sở/);
assert.doesNotMatch(text, /40\.0%|xác suất|mô hình|SHA/i);
assert.equal(classificationText({status:'PREDICTED',suggested_label:'simple_cyst',probabilities:{simple_cyst:.8}}), 'Nang đơn giản');
console.log('PASS: image classification labels, abstention, unavailable and RUO copy');
const predicted = {status:'PREDICTED', suggested_label:'simple_cyst'};
const note = classificationNote(predicted, 'Mô tả do bác sĩ nhập');
assert.ok(note.startsWith('Mô tả do bác sĩ nhập\n'));
assert.match(note, /Nang đơn giản/);
assert.equal(classificationNote(predicted, note), note);
assert.equal(classificationNote({ ...predicted, status:'ABSTAIN' }), null);
assert.equal(classificationNote({ ...predicted, suggested_label:'invented' }), null);
const legacyNormal = {status:'PREDICTED', suggested_label:'normal_ovary',
  suggested_label_vi:'Buồng trứng bình thường', probabilities:{normal_ovary:.999, simple_cyst:.001}};
assert.match(classificationText(legacyNormal), /Chưa đủ cơ sở phân loại/);
assert.doesNotMatch(classificationText(legacyNormal), /Buồng trứng bình thường/);
assert.equal(classificationNote(legacyNormal), null);
assert.match(classificationText({...legacyNormal, status:'ABSTAIN', suggested_label:null,
  reason:'NORMAL_OVARY_OUTSIDE_CLINICAL_SCOPE'}), /Chưa đủ cơ sở phân loại/);

// Normal ovary and PCOM safety checks: warnings must remain strictly enforced
const pcosPredicted = { status: 'PREDICTED', suggested_label: 'PCOS', pcos_probability: 0.95 };
assert.match(classificationText(null, pcosPredicted), /Chưa đủ cơ sở phân loại/);
assert.doesNotMatch(classificationText(null, pcosPredicted), /Gợi ý hình thái buồng trứng đa nang/);
assert.doesNotMatch(classificationText(null, pcosPredicted), /Rotterdam/);
assert.equal(classificationNote(pcosPredicted), null);

const pcosWithheld = { status: 'ABSTAIN', suggested_label: null, reason: 'PCOM_OUTSIDE_CLINICAL_SCOPE' };
assert.match(classificationText(null, pcosWithheld), /Chưa đủ cơ sở phân loại/);
assert.equal(classificationNote(pcosWithheld), null);

const pcosNormal = { status: 'PREDICTED', suggested_label: 'Normal', normal_probability: 0.92 };
assert.match(classificationText(null, pcosNormal), /Chưa đủ cơ sở phân loại/);
assert.equal(classificationNote(pcosNormal), null);

assert.match(classificationText(legacyNormal, pcosPredicted), /Chưa đủ cơ sở phân loại/);
assert.doesNotMatch(classificationText(legacyNormal, pcosPredicted), /Nhãn ảnh được đề xuất: Buồng trứng bình thường/);
assert.doesNotMatch(classificationText(legacyNormal, pcosPredicted), /Gợi ý hình thái buồng trứng đa nang/);
assert.equal(source.includes('autoAssessmentFill'), false, 'the bulk-apply helper is removed: supported fields fill automatically');

// AI-2 checks
const labelOnly = classificationText({ suggested_label: 'simple_cyst' });
assert.equal(labelOnly, 'Nang đơn giản');

const viewerCode = readFileSync(new URL('../frontend/app/viewer.js', import.meta.url), 'utf8');
assert.ok(viewerCode.indexOf('id="imageClassification"') > 0, 'classification text stays in the clinical panel');
assert.equal(viewerCode.includes('btnApplyAutoAssessment'), false, 'no redundant apply button: supported fields fill automatically');
console.log('PASS: AI-2 classification text shown; no redundant auto-apply button');
assert.match(viewerCode, /Mô tả và nhận định lâm sàng/);
assert.match(viewerCode, /<h4 id="doctorAssessmentHeading">Chẩn đoán<\/h4>/);
assert.match(viewerCode, /if \(score\)\s*\{\s*reference\.textContent = `O-RADS tự tính: \$\{score\} · chờ bác sĩ duyệt`/);
assert.match(viewerCode, /missing\.includes\("calibrated_max_diameter_mm"\)[\s\S]*?reference\.textContent = "O-RADS tự tính: cần hiệu chuẩn mm/);
assert.match(viewerCode, /missing\.includes\("menopausal_status"\)[\s\S]*?reference\.textContent = "O-RADS tự tính: nang ≤30 mm, cần ghi nhận tình trạng mãn kinh"/);

