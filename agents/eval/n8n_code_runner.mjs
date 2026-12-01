// n8n_code_runner.mjs - run n8n "Code" node JavaScript outside n8n.
//
// Reads a JSON array of jobs from stdin:
//   [{ "code": "<jsCode>", "input": {...}, "nodes": { "Node Name": {...} } }, ...]
// and prints a JSON array of results:
//   [{ "ok": true, "json": {...} } | { "ok": false, "error": "..." }, ...]
//
// It provides the small part of the n8n Code-node API that the PhysioTrack
// nodes use: $input.first().json, $input.all(), $('Node Name').first().json,
// $env, and the global crypto. This lets the evaluation scripts run the exact
// code that is exported in agents/workflows/*.json (metrics, rule flags,
// trend, B7 final check) instead of a re-written copy.

const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;

function makeInput(json) {
  const item = { json };
  return { first: () => item, last: () => item, all: () => [item], item };
}

async function runJob(job) {
  const nodes = job.nodes || {};
  const $ = (name) => {
    if (!(name in nodes)) throw new Error(`node '${name}' not provided to runner`);
    return makeInput(nodes[name]);
  };
  const fn = new AsyncFunction("$input", "$", "$env", "crypto", job.code);
  const out = await fn(makeInput(job.input), $, job.env || {}, globalThis.crypto);
  const first = Array.isArray(out) ? out[0] : out;
  return first && first.json !== undefined ? first.json : first;
}

let raw = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", (c) => (raw += c));
process.stdin.on("end", async () => {
  const jobs = JSON.parse(raw);
  const results = [];
  for (const job of jobs) {
    try {
      results.push({ ok: true, json: await runJob(job) });
    } catch (e) {
      results.push({ ok: false, error: String(e && e.stack ? e.stack : e) });
    }
  }
  process.stdout.write(JSON.stringify(results));
});
