#!/usr/bin/env node
/**
 * JavaScript syntax validation. This legacy filename is retained for compatibility;
 * node --check does not perform type analysis or validate runtime imports.
 */
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const root = path.resolve(__dirname, '..');

const danhSachThuMucMucTieu = [
  path.join(root, 'frontend', 'app'),
  path.join(root, 'frontend', 'js', 'modules'),
];

let checked = 0;
for (const thuMuc of danhSachThuMucMucTieu) {
  if (!fs.existsSync(thuMuc)) continue;
  const danhSachTep = fs.readdirSync(thuMuc).filter(f => f.endsWith('.js') || f.endsWith('.mjs'));
  for (const tep of danhSachTep) {
    const fullPath = path.join(thuMuc, tep);
    try {
      execFileSync(process.execPath, ['--check', fullPath], { stdio: 'pipe' });
      checked++;
    } catch (err) {
      console.error(`JavaScript syntax check failed for: ${fullPath}`);
      console.error(err.stderr ? err.stderr.toString() : err.message);
      process.exit(1);
    }
  }
}

console.log(`PASS: JavaScript syntax checked ${checked} modules with node --check (no static type analysis).`);
