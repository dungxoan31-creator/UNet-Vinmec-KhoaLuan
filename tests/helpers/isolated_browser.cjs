const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const net = require('node:net');
const { createHash, randomBytes } = require('node:crypto');
const { execFileSync, spawn } = require('node:child_process');
const { chromium } = require('playwright-core');

exports.linkSyntheticPatient = function (server, visitId) {
  const python = process.env.PYTHON || path.resolve(
    __dirname, '../..', process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python',
  );
  execFileSync(python, ['-c', `
import sqlite3, sys, tempfile, uuid
from pathlib import Path
from contextlib import closing

runtime, visit = Path(sys.argv[1]).resolve(strict=True), sys.argv[2]
assert runtime.parent == Path(tempfile.gettempdir()).resolve() and runtime.name.startswith("ova-safety-e2e-")
database = (runtime / "safety.sqlite3").resolve(strict=True)
assert database.parent == runtime
with closing(sqlite3.connect(database.as_uri() + "?mode=rw", uri=True)) as db, db:
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("BEGIN IMMEDIATE")
    facility, patient, assignee = db.execute(
        "SELECT co_so_y_te_id, benh_nhan_id, bac_si_phu_trach_id FROM ca_kham WHERE ca_kham_id=?", (visit,)
    ).fetchone()
    assert assignee == "e2e-doctor-user"
    if patient is None:
        patient = str(uuid.uuid4())
        db.execute("INSERT INTO benh_nhan (benh_nhan_id, co_so_y_te_id, ten_hien_thi) VALUES (?, ?, 'Synthetic E2E profile')",
                   (patient, facility))
        db.execute("UPDATE ca_kham SET benh_nhan_id=? WHERE ca_kham_id=?", (patient, visit))
`, server.runtime, visitId]);
};

function waitForExit(child, timeoutMs) {
  if (child.exitCode !== null || child.signalCode !== null) return Promise.resolve(true);
  return new Promise(resolve => {
    const onExit = () => {
      clearTimeout(timer);
      resolve(true);
    };
    const timer = setTimeout(() => {
      child.off('exit', onExit);
      resolve(child.exitCode !== null || child.signalCode !== null);
    }, timeoutMs);
    child.once('exit', onExit);
  });
}

async function stopChild(child) {
  if (child.exitCode !== null || child.signalCode !== null) return;
  const exited = waitForExit(child, 3000);
  child.kill();
  if (await exited) return;
  const forceExited = waitForExit(child, 3000);
  child.kill('SIGKILL');
  if (!(await forceExited)) throw new Error('Isolated test server did not stop; runtime data was retained.');
}

function probeListener(port) {
  return new Promise(resolve => {
    const socket = net.createConnection({ host: '127.0.0.1', port });
    let settled = false;
    const finish = state => {
      if (settled) return;
      settled = true;
      socket.destroy();
      resolve(state);
    };
    socket.once('connect', () => finish('open'));
    socket.once('error', error => finish(error.code === 'ECONNREFUSED' ? 'closed' : 'unknown'));
    socket.setTimeout(500, () => finish('unknown'));
  });
}

async function assertListenerStopped(port) {
  const deadline = Date.now() + 3000;
  while (Date.now() < deadline) {
    if (await probeListener(port) === 'closed') return;
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  throw new Error('Isolated server listener may still be active; runtime data was retained.');
}

function goMoiTruongChay(runtime) {
  fs.rmSync(runtime, {
    recursive: true,
    force: true,
    maxRetries: 10,
    retryDelay: 250,
  });
}

exports.dropFirstCommittedIntakeResponse = async function (page) {
  const attempts = [];
  await page.exposeFunction('recordIntakeAttempt', attempt => { attempts.push(attempt); });
  // Chromium sends the original multipart body. Playwright route.fetch()
  // reconstructs intercepted requests and omits local File contents.
  await page.evaluate(() => {
    const originalFetch = window.fetch.bind(window);
    let dropped = false;
    window.fetch = async (input, options) => {
      const response = await originalFetch(input, options);
      if (new URL(input, location.origin).pathname === '/api/intake/cases') {
        const body = await response.clone().json();
        await window.recordIntakeAttempt({
          status: response.status,
          body,
          key: new Headers(options?.headers).get('Idempotency-Key'),
        });
        if (response.ok && !dropped) {
          dropped = true;
          throw new TypeError('Synthetic disconnect after intake commit');
        }
      }
      return response;
    };
  });
  return attempts;
};

exports.startIsolatedBrowser = async function ({ syntheticFixtureDir, shadowFixture } = {}) {
  const root = path.resolve(__dirname, '../..');
  const runtime = fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(), 'ova-safety-e2e-')));
  const listener = net.createServer();
  await new Promise(resolve => listener.listen(0, '127.0.0.1', resolve));
  const port = listener.address().port;
  await new Promise(resolve => listener.close(resolve));
  const jwtSecret = 'synthetic-safety-jwt-secret-2026-10-25';
  const defaultPython = path.resolve(root, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');
  const python = process.env.PYTHON || defaultPython;
  const readyFile = path.join(runtime, 'server-ready.json');
  const instanceToken = randomBytes(32).toString('hex');
  const shadowManifest = shadowFixture ? path.join(runtime, 'shadow-allowlist.json') : null;
  if (shadowManifest) fs.writeFileSync(shadowManifest, JSON.stringify({
    purpose: 'INTERNAL_FOLLICLE_SHADOW',
    allowed_upload_sha256: [createHash('sha256').update(fs.readFileSync(shadowFixture)).digest('hex')],
  }));
  const child = spawn(python, ['tests/serve_isolated_app.py'], { cwd: root,
    env: { ...process.env, APP_DATA_DIR: runtime, APP_DB_PATH: path.join(runtime, 'safety.sqlite3'),
      APP_E2E_READY_FILE: readyFile,
      APP_E2E_INSTANCE_TOKEN: instanceToken,
      ...(shadowFixture !== undefined ? { APP_FOLLICLE_SHADOW_MANIFEST: shadowManifest || '' } : {}),
      APP_SYNTHETIC_DEMO_MODE: syntheticFixtureDir ? 'true' : 'false',
      APP_SYNTHETIC_DEMO_FIXTURE_DIR: syntheticFixtureDir || '',
      APP_CORS_ORIGINS: '', DATABASE_URL: '',
      APP_JWT_SECRET: jwtSecret,
      APP_PATIENT_PID_HMAC_SECRET: 'synthetic-safety-hmac-secret-2026-10-25',
      APP_ADMIN_EMAIL: 'admin@example.test',
      GOOGLE_CLIENT_ID: 'isolated-e2e-google-client',
      APP_DOCTOR_FACILITY_ID: 'fac-vinmec-times-city',
      APP_FEATURES: 'autofill,fast_review,cdss_background,uncertainty_overlay',
      HOST: '127.0.0.1', PORT: String(port) }, stdio: ['ignore', 'pipe', 'pipe'] });
  // Startup diagnostics intentionally omit environment/credentials and database contents.
  let output = '';
  const shadowEvents = [];
  let stderrPending = '';
  child.stdout.on('data', data => { output = (output + data).slice(-2000); });
  child.stderr.on('data', data => {
    stderrPending += data.toString();
    const lines = stderrPending.split(/\r?\n/);
    stderrPending = lines.pop();
    for (const line of lines) {
      if (line.startsWith('follicle_shadow outcome=')) shadowEvents.push({ ms: Date.now(), message: line });
    }
    process.stderr.write(data);
    output = (output + data).slice(-2000);
  });
  const base = `http://127.0.0.1:${port}`;
  let browser;
  try {
    let ready = false;
    let serverPid;
    for (let i = 0; i < 360; i++) {
      if (child.exitCode !== null) throw Error('Isolated server exited: ' + output);
      if (fs.existsSync(readyFile)) {
        const marker = JSON.parse(fs.readFileSync(readyFile, 'utf8'));
        if (!Number.isSafeInteger(marker.pid) || marker.pid <= 0 || marker.host !== '127.0.0.1'
          || marker.port !== port || marker.runtime !== runtime || marker.instance_token !== instanceToken) {
          throw Error('Isolated server readiness marker mismatch: '
            + JSON.stringify({ marker: { ...marker, instance_token: '<redacted>' },
              expected: { host: '127.0.0.1', port, runtime, instance_token: '<spawned-process-token>' } }));
        }
        try {
          if ((await fetch(base + '/api/health/live')).ok) {
            ready = true;
            serverPid = marker.pid;
            break;
          }
        } catch {}
      }
      await new Promise(resolve => setTimeout(resolve, 250));
    }
    if (!ready) throw Error('Isolated server did not become ready');
    const chromeExecutable = process.env.CHROME_PATH
      || ['C:/Program Files/Google/Chrome/Application/chrome.exe',
          path.join(process.env.LOCALAPPDATA || '', 'ms-playwright/chromium-1248/chrome-win64/chrome.exe'),
          path.join(process.env.LOCALAPPDATA || '', 'ms-playwright/chromium-1243/chrome-win64/chrome.exe'),
          'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe']
          .find(p => fs.existsSync(p));
    browser = await chromium.launch({
      headless: process.env.E2E_HEADED !== 'true',
      executablePath: chromeExecutable,
      args: ['--no-sandbox', '--disable-dev-shm-usage'],
    });
    return {
      browser,
      base,
      jwtSecret,
      runtime,
      processId: serverPid,
      shadowEvents,
      close: async () => {
        const cleanupErrors = [];
        try { await browser.close(); } catch (error) { cleanupErrors.push(error); }
        try {
          await stopChild(child);
          await assertListenerStopped(port);
          goMoiTruongChay(runtime);
        } catch (error) { cleanupErrors.push(error); }
        if (cleanupErrors.length === 1) throw cleanupErrors[0];
        if (cleanupErrors.length > 1) {
          throw new AggregateError(cleanupErrors, 'Browser and isolated server cleanup failed.');
        }
      },
    };
  } catch (error) {
    const cleanupErrors = [];
    try { await browser?.close(); } catch (cleanupError) { cleanupErrors.push(cleanupError); }
    try {
      await stopChild(child);
      await assertListenerStopped(port);
      goMoiTruongChay(runtime);
    } catch (cleanupError) {
      cleanupErrors.push(cleanupError);
    }
    if (cleanupErrors.length) {
      throw new AggregateError([error, ...cleanupErrors], 'Isolated server setup and cleanup both failed.');
    }
    throw error;
  }
};
