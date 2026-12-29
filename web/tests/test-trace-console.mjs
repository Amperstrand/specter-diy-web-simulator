// The trace console of the Specter DIY harness, read from the files: the worker's three lines,
// the generated console, its boot, and the bridge. Build-independent; `node web/tests/test-trace-console.mjs`.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const read = name => readFileSync(resolve(here, '..', 'browser', name), 'utf8');
const worker = read('runtime-worker.js');
const bridge = read('../tools/trace-bridge.mjs');
const trace = read('runtime/browser_trace.py');
const boot = read('runtime/trace-boot.py');

// the worker: the entry, the way in, the way out — the USB bridge's own shape
assert.ok(worker.includes("data.trace ? '/browser/trace-boot.py'"), 'the start message selects the trace entry');
assert.ok(worker.includes("data.type === 'trace-input'") && worker.includes("'/bridge/trace-in.bin'"),
  'trace-input carries the lines of the harness in');
assert.ok(worker.includes('function flushTrace(fs)') && worker.includes("'/bridge/trace-out.bin'") && worker.includes("send('trace-output'"),
  'trace-output carries the lines of the device out');
assert.ok(worker.includes('setInterval(() => flushTrace(Module.FS), 20)'), 'polled as the USB bridge is');

// the console: generated from the launcher's trace script, verbatim where it is not the transport
assert.match(trace, /^"""GENERATED from the Specter DIY harness's trace launcher \(tools\/legacy_sim\/trace_sim\.py,\nsha256 [0-9a-f]{16}\) by gen_trace_browser\.py:/,
  'the header names the source by digest and the generator');
assert.ok(trace.includes('# --- GENERATED FROM trace_sim.py (instrumentation, registries, snapshot, helpers) --- #'));
assert.ok(trace.includes('class TraceGUI(SpecterGUI):') && trace.includes('gui.specter.SpecterGUI = TraceGUI'),
  'the class main.py instantiates where platform.simulator is false is swapped');
assert.ok(trace.includes('TRACE_IN = "/bridge/trace-in.bin"') && trace.includes('TRACE_OUT = "/bridge/trace-out.bin"'));
assert.ok(trace.includes('async def bridge_loop(self):'), 'the loop reads the bridge, not a socket');
assert.ok(!trace.includes('os.getenv(') && !trace.includes('sys.exit(1)'), 'no getenv and no exit: the page has neither');
assert.ok(trace.includes('"bridge": "browser-trace"'), 'the identity names the bridge');
assert.ok(trace.includes('print("SPECTER_MAIN_IMPORTED")'), 'the line the worker starts its bridges on');

// the boot: boot.py's path (imports, folders, the card), the console in place of the inspector
for (const line of ['sys.path.insert(0, "/browser")', 'import browser_sd', 'browser_sd.install()', 'browser_trace.run()']) {
  assert.ok(boot.includes(line), `trace-boot.py has: ${line}`);
}
assert.ok(!boot.includes('browser_inspector'), 'the inspector is not installed in the trace build');

// the bridge: the shipped page, 127.0.0.1 only, free ports, the card unless asked otherwise
assert.ok(bridge.includes("server.listen(port, '127.0.0.1'") && !bridge.includes('0.0.0.0'),
  'every server listens on 127.0.0.1 only (one helper binds them all)');
assert.ok(bridge.includes("data.trace = true") && bridge.includes('data.sdInserted = true') && bridge.includes("'--no-sd'"));
assert.ok(bridge.includes("getByText('Running locally')"), 'up when the page says it runs');
assert.ok(bridge.includes('gui') && bridge.includes('usb') && bridge.includes('http'), 'three ports on its one line');

// public-safe: nothing of a private repository or of a host
assert.ok(!/\/storage\/|\/tmp\/opencode|ai-legion|x280|\/home\//.test(worker + bridge + trace + boot),
  'no host path in the four files (what a public branch never carries)');

console.log('test-trace-console: ok');
