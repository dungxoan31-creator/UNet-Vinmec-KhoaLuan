// Real HTTP pilot with synthetic inputs and a disposable SQLite runtime.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { randomUUID } = require('node:crypto');
const { monitorEventLoopDelay, performance } = require('node:perf_hooks');
const { startIsolatedBrowser } = require('./helpers/isolated_browser.cjs');
const { fixtureBearerToken } = require('./helpers/google_auth_e2e.cjs');
const { ensureSyntheticFixtures } = require('./helpers/synthetic_fixtures.cjs');
const { sampleServer } = require('./helpers/pilot_process_metrics.cjs');

const round = value => Math.round(value * 10) / 10;
const percentile = (values, q) => values.length
  ? round([...values].sort((a, b) => a - b)[Math.ceil(values.length * q) - 1]) : null;

async function run(enabled, fixture, rounds) {
  const server = await startIsolatedBrowser({ shadowFixture: enabled ? fixture : null });
  const resources = sampleServer(server.processId);
  const loop = monitorEventLoopDelay({ resolution: 20 });
  const headers = { Authorization: `Bearer ${fixtureBearerToken(server)}` };
  const imageBytes = fs.readFileSync(fixture);
  const request = async (url, options = {}) => fetch(server.base + url, {
    ...options, headers: { ...headers, ...options.headers },
  });
  const json = async (url, body) => {
    const response = await request(url, { method: 'POST', body: JSON.stringify(body),
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': randomUUID() } });
    assert.ok(response.ok, `${url} ${response.status}: ${await response.clone().text()}`);
    return response.json();
  };
  const prepare = async () => {
    const study = await json('/api/cases', { study_date: '2026-11-15', active_ovary_side: 'LEFT', patient_id: null });
    const started = await json(`/api/cases/${study.study_id}/exam-status`, { action: 'start', expected_revision: 0 });
    const pageId = randomUUID();
    const lease = await json(`/api/workspace/cases/${study.study_id}/lease`, { tab_id: randomUUID(), page_instance_id: pageId });
    const leaseHeaders = { 'X-Case-Lease-Token': lease.lease_token, 'X-Case-Page-Instance-Id': pageId };
    const form = new FormData();
    form.append('file', new Blob([imageBytes], { type: 'image/png' }), 'synthetic-left.png');
    form.append('study_id', study.study_id);
    form.append('laterality', 'L');
    const uploaded = await request('/api/upload', { method: 'POST', body: form, headers: {
      ...leaseHeaders, 'Idempotency-Key': randomUUID(), 'X-Case-Expected-Revision': String(started.review_revision),
    } });
    assert.ok(uploaded.ok, await uploaded.clone().text());
    const image = await uploaded.json();
    return { image, leaseHeaders };
  };
  const predict = async ({ image, leaseHeaders }) => {
    const start = performance.now();
    try {
      const response = await request(`/api/predict/${image.image_id}?generate_overlay=false`, {
        signal: AbortSignal.timeout(45_000), method: 'POST', headers: { ...leaseHeaders,
          'Idempotency-Key': randomUUID(), 'X-Case-Expected-Revision': String(image.review_revision),
        },
      });
      const data = await response.json();
      return {
        status: response.status, ms: performance.now() - start,
        primaryMs: data.timings?.server_pipeline_ms, checksum: data.provenance?.checkpoint_sha256,
        hasShadowOutput: Object.hasOwn(data, 'shadow'),
      };
    } catch (error) {
      return { status: error.name, ms: performance.now() - start };
    }
  };
  try {
    const warm = await predict(await prepare());
    assert.equal(warm.status, 200);
    if (enabled) {
      const deadline = Date.now() + 30_000;
      while (!server.shadowEvents.some(row => row.message.includes('outcome=compared')) && Date.now() < deadline)
        await new Promise(resolve => setTimeout(resolve, 100));
      assert.ok(server.shadowEvents.some(row => row.message.includes('outcome=compared')), 'real shadow did not warm');
    }
    const modes = [];
    for (const concurrency of [1, 3, 5, 10]) {
      const results = [];
      const resourceIntervals = [];
      const lastShadowEvent = server.shadowEvents.length;
      loop.enable();
      loop.reset();
      for (let index = 0; index < rounds; index++) {
        const inputs = [];
        for (let i = 0; i < concurrency; i++) inputs.push(await prepare());
        const start = Date.now();
        results.push(...await Promise.all(inputs.map(predict)));
        const end = Date.now();
        resourceIntervals.push([start, end]);
        if (enabled) {
          const completedJobs = () => server.shadowEvents.slice(lastShadowEvent).length;
          const target = results.filter(row => row.status === 200).length;
          const deadline = Date.now() + 15_000;
          while (completedJobs() < target && Date.now() < deadline) await new Promise(resolve => setTimeout(resolve, 50));
        }
      }
      const measured = resourceIntervals.flatMap(([start, end]) => resources.samples.filter(x => x.ms >= start && x.ms <= end));
      const cpu = resourceIntervals.flatMap(([start, end]) => {
        const rows = resources.samples.filter(x => x.ms >= start && x.ms <= end);
        return rows.slice(1).map((row, index) => (row.cpu - rows[index].cpu) / (row.ms - rows[index].ms) * 100);
      }).filter(Number.isFinite);
      const saved = results.filter(row => row.status === 200);
      assert.ok(saved.every(row => row.checksum === warm.checksum && !row.hasShadowOutput));
      const events = server.shadowEvents.slice(lastShadowEvent);
      const metrics = {
        shadow: enabled, concurrency, requests: results.length,
        errorPct: round((results.length - saved.length) / results.length * 100),
        statusCounts: Object.fromEntries([...new Set(results.map(row => row.status))].map(status =>
          [status, results.filter(row => row.status === status).length])),
        successMs: Object.fromEntries([0.5, 0.95, 0.99].map(q => [`p${q * 100}`, percentile(saved.map(row => row.ms), q)])),
        primaryPipelineP95Ms: percentile(saved.map(row => row.primaryMs).filter(Number.isFinite), 0.95),
        maxWorkingSetMiB: measured.length ? round(Math.max(...measured.map(row => row.ram)) / 2 ** 20) : null,
        processCpuP95PctOfOneCore: percentile(cpu, 0.95),
        clientEventLoopP99Ms: round(loop.percentile(99) / 1e6),
        shadowCompared: events.filter(row => row.message.includes('outcome=compared')).length,
        shadowBusy: events.filter(row => row.message.includes('outcome=busy')).length,
        shadowBusyPct: enabled && saved.length
          ? round(events.filter(row => row.message.includes('outcome=busy')).length / saved.length * 100) : null,
        shadowFailed: events.filter(row => row.message.includes('outcome=failed')).length,
      };
      modes.push(metrics);
      console.log(JSON.stringify(metrics));
    }
    return modes;
  } finally {
    loop.disable();
    resources.stop();
    await server.close();
  }
}

(async () => {
  const rounds = Number(process.argv[2] || 3);
  assert.ok(Number.isInteger(rounds) && rounds > 0);
  const fixtures = ensureSyntheticFixtures();
  for (const on of [false, true]) await run(on, fixtures.left, rounds);
})().catch(error => { console.error(error); process.exitCode = 1; });
