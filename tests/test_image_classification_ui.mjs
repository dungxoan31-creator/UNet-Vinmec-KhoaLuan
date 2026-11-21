import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const source = readFileSync(new URL('../frontend/app/image-classification.js', import.meta.url),'utf8');
const { classificationText, classificationNote, autoAssessmentFill } = await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
assert.match(classificationText(null), /chưa có kết quả/);
assert.match(classificationText({status:'UNAVAILABLE'}), /không khả dụng/);
const text = classificationText({status:'ABSTAIN',probabilities:{simple_cyst:.4,normal_ovary:.35,teratoma:.25}});
assert.match(text, /Chưa đủ tin cậy/);
assert.match(text, /40.0%/);
assert.match(text, /không phải xác suất mắc bệnh/);
assert.match(classificationText({status:'PREDICTED',suggested_label:'simple_cyst',probabilities:{simple_cyst:.8}}),/Nhãn ảnh được đề xuất: Nang đơn giản/);
console.log('PASS: image classification labels, abstention, unavailable and RUO copy');
const predicted = {status:'PREDICTED', suggested_label:'simple_cyst'};
const note = classificationNote(predicted, 'Mô tả do bác sĩ nhập');
assert.ok(note.startsWith('Mô tả do bác sĩ nhập\n'));
assert.match(note, /AI \(RUO, chưa xác nhận\)/);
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
const goiY = {suggested_iota:'Nang nhiều thùy', suggested_orads:'O-RADS 3', suggested_morphology_desc:'Nhiều vách',
  suggested_notes:'Gợi ý AI (RUO, chưa xác nhận): U nang, kích thước 40x30 mm. O-RADS 3.\nMẫu mô tả.'};
const empty = autoAssessmentFill(goiY, {iotaMorphology:'', morphology:'', notes:''});
assert.equal('oradsScore' in empty.fill, false, 'bulk AI apply never fills O-RADS');
assert.equal(empty.oradsReference, 'O-RADS 3');
assert.doesNotMatch(empty.fill.notes, /O-RADS/, 'AI notes do not carry an O-RADS category');
assert.match(empty.fill.notes, /^Gợi ý AI \(RUO, chưa xác nhận\)/);
const edited = autoAssessmentFill(goiY, {iotaMorphology:'Khối u đặc', morphology:'', notes:'Bác sĩ ghi'});
assert.deepEqual(Object.keys(edited.fill), ['morphology']);
assert.deepEqual(edited.kept, ['iotaMorphology', 'notes'], 'physician-entered values are kept');
console.log('PASS: AI auto-apply excludes O-RADS and never overwrites physician values');

// AI-2 checks
const labelOnly = classificationText({ suggested_label: 'simple_cyst' });
assert.match(labelOnly, /Nhãn ảnh được đề xuất: Nang đơn giản/);

const viewerCode = readFileSync(new URL('../frontend/app/viewer.js', import.meta.url), 'utf8');
const pIndex = viewerCode.indexOf('id="imageClassification"');
const btnIndex = viewerCode.indexOf('id="btnApplyAutoAssessment"');
assert.ok(pIndex > 0 && btnIndex > 0 && pIndex < btnIndex, 'AI diagnosis text in #imageClassification precedes apply button');
console.log('PASS: AI-2 classification text displays before auto-apply button');

