// The names an external automation tool (a Robot Framework or Playwright adapter) drives the
// simulator through. A rename here is a protocol change: fail loudly rather than break a tool
// silently. Static: reads site.js and runtime-worker.js, starts nothing.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const site = readFileSync(resolve(here, '../browser/site.js'), 'utf8');
const worker = readFileSync(resolve(here, '../browser/runtime-worker.js'), 'utf8');

const PAGE_TO_WORKER = ['start', 'pointer', 'usb-data', 'snapshot', 'state-import', 'state-remove-prefix',
  'sd-insert', 'sd-eject', 'sd-import', 'sd-export', 'sd-delete', 'sd-list',
  'card-insert', 'card-remove', 'card-create', 'card-reset', 'card-list'];
const PAGE_TO_PARENT = ['child-awaiting-peripherals', 'child-height', 'peripherals-snapshot', 'peripheral-state',
  'simulator-running', 'simulator-error'];
const INSPECTOR = ['inspector-enable', 'inspector-state', 'inspector-file', 'inspector-memory', 'inspector-hide-sensitive'];

for (const type of [...PAGE_TO_WORKER, ...INSPECTOR]) {
  assert.ok(site.includes(`send({ type: '${type}'`) || site.includes(`type: '${type}'`), `page sends ${type}`);
}
for (const type of PAGE_TO_PARENT) {
  assert.ok(site.includes(`notifyParent({ type: '${type}'`), `page tells the parent ${type}`);
}
assert.ok(site.includes("message.type === 'hello'"), 'the worker greets the page');
assert.ok(site.includes('type: \'pointer\', x, y, down'), 'a pointer message carries x, y and down');
assert.ok(worker.includes('Module._browser_pointer'), 'the worker hands touches to the runtime');
assert.ok(worker.includes('Module.HEAPU8') && worker.includes('Module.FS'), 'the worker reaches pixels and files');
// Touch comes from the canvas the visitor sees, not from a test-only hook.
for (const event of ['pointerdown', 'pointermove', 'pointerup']) {
  assert.ok(site.includes(`canvas.addEventListener('${event}'`), `canvas listens to ${event}`);
}
console.log('Automation interface contract tests passed');
