const { startIsolatedBrowser } = require("./helpers/isolated_browser.cjs");
const { signInWithGoogle } = require("./helpers/google_auth_e2e.cjs");
const N = process.argv.includes("--smoke") ? 4 : 33;

function summarize(samples) {
  const ordered = samples.slice(3).sort((a,b)=>a-b);
  const pct = value => Math.round(100 * ordered[Math.ceil(ordered.length*value)-1]) / 100;
  return {n: ordered.length, warmup: 3, p50_ms: pct(.50), p95_ms: pct(.95), samples_ms: samples.slice(3)};
}
async function run() {
  const server = await startIsolatedBrowser();
  try {
    const page = await server.browser.newPage({viewport:{width:1366,height:768}});
    await signInWithGoogle(page, server.base, "doctor");
    await page.locator("#dashData .metrics").waitFor();
    await page.locator('#page [data-action=start-exam]').click();
    await page.locator('#modal [data-action=add-patient]').click();
    const form = page.locator("#modal form");
    const patient = "Nguyễn Thị Kiểm Thử";
    for (const [name,value] of Object.entries({display_name: patient, birth_date:"1990-02-03", national_id:"001999123000", phone:"0900000111"}))
      await form.locator("[name="+name+"]").fill(value);
    await form.locator("button[type=submit]").click();
    await page.locator("[data-file=L]").waitFor({state:"attached"});
    const viewer = await page.evaluate(() => location.hash);
    const versions = {chrome:server.browser.version(),node:process.version};
    const opening = [], search = [];
    const route = hash => page.evaluate(h=>{location.hash=h},hash);
    for(let i=0; i<N; i++) {
      await route("#dashboard");
      await page.locator("#dashData .metrics").waitFor();
      let t = performance.now();
      await route(viewer);
      await page.locator("[data-file=L]").waitFor({state:"attached"});
      opening.push(performance.now()-t);
      await route("#intake");
      await page.locator("#patientSearch").waitFor();
      const response = page.waitForResponse(r=>r.request().method()==="POST" && new URL(r.url()).pathname==="/api/patient-directory/search");
      t = performance.now();
      await page.locator("#patientSearch").fill(patient);
      if ((await response).status()!==200) throw Error("Directory search failed");
      await page.locator("#page .intake-patient-name").getByText(patient,{exact:true}).first().waitFor();
      search.push(performance.now()-t);
    }
    console.log(JSON.stringify({versions, opening:summarize(opening), search:summarize(search), warmCache:true}));
  } finally {await server.close()}
}

function instrumentWorkflow() {
  const { performance } = require('node:perf_hooks');
  const { chromium } = require('playwright-core');
  const launch=chromium.launch.bind(chromium);
  const samples={};
  let viewerStart=null;
  chromium.launch=async function(...args){
    const browser=await launch(...args);
    const newPage=browser.newPage.bind(browser);
    browser.newPage=async function(...pageArgs){
      const page=await newPage(...pageArgs);
      page.on('framenavigated',frame=>{
        if(frame===page.mainFrame() && new URL(frame.url()).hash.startsWith('#viewer/') && viewerStart===null)
          viewerStart=performance.now();
      });
      page.on('requestfinished',async request=>{
        const pathname=new URL(request.url()).pathname;
        if(!['/api/intake/cases','/api/reviews/batch'].includes(pathname)) return;
        const method=request.method();
        const response=await request.response();
        const elapsed=request.timing().responseEnd;
        if(method!=='POST' || !response?.ok() || elapsed<0) return;
        if(pathname==='/api/intake/cases') samples.intake_upload??=elapsed;
        if(pathname==='/api/reviews/batch'){
          const json=request.postDataJSON();
          if(json.review_status==='DRAFT') samples.save_draft??=elapsed;
          else if(json.complete_exam) {
            samples.complete_exam??=elapsed;
            if(viewerStart!==null) samples.viewer_to_complete??=performance.now()-viewerStart;
          }
        }
      });
      const api=page.request;
      const get=api.get.bind(api);
      api.get=async function(url,...parts){
        const start=performance.now();
        const response=await get(url,...parts);
        if(new URL(url,page.url()).pathname.endsWith('/report-preview') && response.ok())
          samples.pdf??=performance.now()-start;
        return response;
      };
      return page;
    };
    return browser;
  };
  process.on('exit', () => console.log('ACCEPTANCE_SAMPLE ' + JSON.stringify(samples)));
}

async function benchmark() {
  const { spawnSync } = require("node:child_process");
  const path = require("node:path");
  const operations = ["intake_upload", "save_draft", "complete_exam", "pdf", "viewer_to_complete"];
  for (let round = 1; round <= 2; round++) {
    await run();
    const samples = Object.fromEntries(operations.map(name => [name, []]));
    for (let index = 0; index < N; index++) {
      const env = { ...process.env, OVA_ACCEPTANCE_SAMPLE_WORKER: "1" };
      delete env.MANUAL_WORKFLOW_EVIDENCE_DIR;
      const result = spawnSync(process.execPath,
        ["--require", __filename, path.join(__dirname, "manual_clinical_workflow_e2e.js")],
        { env, encoding: "utf8", timeout: 120000, windowsHide: true });
      if (result.status !== 0) throw Error(result.error?.message || result.stderr || "Manual workflow failed");
      const record = result.stdout.split(/\r?\n/).find(line => line.startsWith("ACCEPTANCE_SAMPLE "));
      if (!record) throw Error("Missing manual-workflow timing evidence");
      const timings = JSON.parse(record.slice("ACCEPTANCE_SAMPLE ".length));
      for (const name of operations) {
        if (!Number.isFinite(timings[name]) || timings[name] < 0) throw Error("Missing sample: " + name);
        samples[name].push(timings[name]);
      }
      console.log(JSON.stringify({ round, iteration: index + 1, warmup: index < 3, ...timings }));
    }
    console.log(JSON.stringify({ round, operations: Object.fromEntries(
      operations.map(name => [name, summarize(samples[name])])) }));
  }
  return 0;
}

if (require.main === module) {
  benchmark().then(code => { process.exitCode = code; }).catch(error => {
    console.error(error);
    process.exitCode = 1;
  });
} else if (process.env.OVA_ACCEPTANCE_SAMPLE_WORKER === "1") {
  instrumentWorkflow();
}
