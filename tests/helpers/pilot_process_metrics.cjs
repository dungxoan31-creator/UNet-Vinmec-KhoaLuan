const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');

function sampleServer(processId) {
  if (process.platform !== 'win32') return { samples: [], stop() {} };
  assert.ok(Number.isInteger(processId) && processId > 0);
  const samples = [];
  const child = spawn('powershell.exe', ['-NoProfile', '-Command',
    `while ($p = Get-Process -Id ${processId} -ErrorAction SilentlyContinue) {
      '{0},{1},{2}' -f [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds(),($p.TotalProcessorTime.TotalMilliseconds),$p.WorkingSet64
      Start-Sleep -Milliseconds 150
    }`], { windowsHide: true, stdio: ['ignore', 'pipe', 'ignore'] });
  let pending = '';
  child.stdout.on('data', data => {
    pending += data.toString();
    const lines = pending.split(/\r?\n/);
    pending = lines.pop();
    for (const line of lines) {
      const [ms, cpu, ram] = line.split(',').map(Number);
      if ([ms, cpu, ram].every(Number.isFinite) && ms > 0) samples.push({ ms, cpu, ram });
    }
  });
  return { samples, stop: () => child.kill() };
}

module.exports = { sampleServer };
