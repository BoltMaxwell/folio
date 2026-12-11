// Present-mode run-through (notes/008-present-mode.md) in headless Chromium. Self-contained and self-cleaning: it starts
// its own API server on a temporary workspace and its own `vinext start` on free loopback ports, creates a temporary
// deck from the neutral starter, runs the checks, then stops both servers and deletes the temporary data. It never
// touches a running Folio or its projects. Needs `npm run build` first (it serves dist/), a primed TeX cache
// (scripts/prime_tex_cache.py) and a separately installed Playwright: set FOLIO_PLAYWRIGHT_PACKAGE to its package.json.
import {createRequire} from 'node:module';
import {spawn} from 'node:child_process';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';

const ROOT = path.resolve(import.meta.dirname, '..');
assert.ok(process.env.FOLIO_PLAYWRIGHT_PACKAGE, "Set FOLIO_PLAYWRIGHT_PACKAGE to Playwright's package.json.");
assert.ok(fs.existsSync(path.join(ROOT, 'dist/server')), 'Run npm run build first.');
const {chromium} = createRequire(process.env.FOLIO_PLAYWRIGHT_PACKAGE)('playwright');
const PYTHON = fs.existsSync(path.join(ROOT, '.venv/bin/python')) ? path.join(ROOT, '.venv/bin/python') : 'python3';

// The API on a temporary workspace: a neutral paper copied from the starter, its own registry and papers folder.
const API = `
import shutil, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from latex_server import Workspace, LocalHTTPServer
from paper_projects import Projects, project_handler
temp, root = Path(sys.argv[2]), Path(sys.argv[1])
shutil.copytree(root / 'starter' / 'manuscript', temp / 'first' / 'manuscript')
workspace = Workspace(temp / 'first', temp / 'runtime' / 'first')
projects = Projects(workspace, temp / 'projects.json', temp / 'Papers')
server = LocalHTTPServer(('127.0.0.1', int(sys.argv[3])), project_handler(projects))
print('ready', flush=True)
server.serve_forever()
`;

function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer().listen(0, '127.0.0.1', () => {
      const {port} = server.address();
      server.close(() => resolve(port));
    }).on('error', reject);
  });
}

async function waitFor(url, label) {
  for (let i = 0; i < 120; i++) {
    try { if ((await fetch(url)).ok) return; } catch { /* not up yet */ }
    await new Promise(r => setTimeout(r, 500));
  }
  throw new Error(`${label} did not start: ${url}`);
}

const results = [];
async function check(name, run) {
  try {
    const detail = await run();
    results.push(['PASS', name]);
    console.log(`PASS  ${name}${detail ? `\n      ${detail}` : ''}`);
  } catch (error) {
    results.push(['FAIL', name]);
    console.log(`FAIL  ${name}\n      ${error.message.split('\n').join('\n      ')}`);
  }
}

const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'folio-present-'));
const children = [];
let browser;
let stopping;
// Stop both servers (spawned detached, so each is signalled as a process group), close the browser and delete the
// temporary data. Runs once, from `finally` or from a SIGINT/SIGTERM handler, whichever comes first.
const signalServers = signal => {
  for (const child of children) {
    try { process.kill(-child.pid, signal); } catch { /* already gone */ }
  }
};
function teardown() {
  stopping ??= (async () => {
    signalServers('SIGTERM');
    await Promise.race([browser?.close().catch(() => {}), new Promise(r => setTimeout(r, 5000))]);
    await new Promise(r => setTimeout(r, 1000));
    signalServers('SIGKILL');
    fs.rmSync(temp, {recursive: true, force: true});
  })();
  return stopping;
}
// Last resort if the process dies before `teardown` finishes (an uncaught error): the synchronous part of it.
process.on('exit', () => { signalServers('SIGKILL'); fs.rmSync(temp, {recursive: true, force: true}); });
for (const [signal, code] of [['SIGINT', 130], ['SIGTERM', 143]]) {
  process.on(signal, () => {
    console.log(`${signal}: stopping the temporary servers and deleting the temporary data.`);
    teardown().finally(() => process.exit(code));
  });
}
try {
  const [apiPort, frontPort] = [await freePort(), await freePort()];
  const env = {...process.env, FOLIO_API_PORT: String(apiPort), FOLIO_FRONTEND_PORT: String(frontPort),
    NEXT_TELEMETRY_DISABLED: '1', WRANGLER_SEND_METRICS: 'false'};
  const log = fs.openSync(path.join(temp, 'servers.log'), 'a');
  for (const command of [[PYTHON, ['-c', API, ROOT, temp, String(apiPort)]],
                         [process.execPath, [path.join(ROOT, 'node_modules/vinext/dist/cli.js'), 'start',
                           '--port', String(frontPort), '--hostname', '127.0.0.1']]]) {
    children.push(spawn(command[0], command[1], {cwd: ROOT, env, stdio: ['ignore', log, log], detached: true}));
  }
  const api = `http://127.0.0.1:${apiPort}`;
  const front = `http://127.0.0.1:${frontPort}`;
  await waitFor(api + '/latex-api/status', 'API');
  await waitFor(front + '/', 'Interface');

  const made = await (await fetch(api + '/latex-api/projects', {method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-Folio-Write': '1'},
    body: JSON.stringify({name: 'Present check', kind: 'deck'})})).json();
  assert.equal(made.kind, 'deck', JSON.stringify(made));
  const id = made.id;

  // Playwright's own signal handlers would kill Chromium and exit before `teardown` stops the servers.
  browser = await chromium.launch({headless: true, handleSIGINT: false, handleSIGTERM: false});
  const context = await browser.newContext({viewport: {width: 1400, height: 900}});
  // `vinext start` has no dev proxy: send the page's API calls to this run's API server.
  await context.route(url => url.pathname.startsWith('/latex-api/'), async route => {
    const url = new URL(route.request().url());
    url.host = `127.0.0.1:${apiPort}`;
    // A request still in flight at teardown fails here; it must not crash the run before the cleanup finishes.
    try { await route.fulfill({response: await route.fetch({url: url.toString()})}); }
    catch { await route.abort().catch(() => { /* torn down */ }); }
  });
  const errors = [];
  context.on('weberror', error => errors.push(error.error().message));

  const deck = await context.newPage();
  await deck.goto(`${front}/?project=${id}`);
  const presentButton = deck.locator('button[aria-label="Present"]');
  await presentButton.waitFor({timeout: 120000});
  await deck.waitForFunction(() => !document.querySelector('button[aria-label="Present"]').disabled, null, {timeout: 120000});
  await deck.locator('.cm-content').waitFor();
  const editorText = () => deck.locator('.cm-content').evaluate(e => e.textContent);
  const textBefore = await editorText();

  const notes = deck.locator('.present-notes');
  const count = () => notes.locator('.present-count').textContent();
  // The top line without the wall clock: count, title and step counter, then the elapsed time on its own.
  const bar = () => notes.locator('.present-bar').first().evaluate(e =>
    Array.from(e.querySelectorAll('.present-count, .present-title, .present-muted:not([aria-label])'), s => s.textContent).join(' | '));
  const elapsed = () => notes.locator('.present-elapsed').textContent();
  const body = () => notes.locator('.present-body').evaluate(e => e.textContent.trim());
  let slides;
  const slidePage = () => slides.locator('.present-slide').getAttribute('data-page');
  const slideAt = (n, page = slides) => page.waitForFunction(
    n => document.querySelector('.present-slide')?.dataset.page === String(n)
      && document.querySelector('.present-slide img')?.complete, n, {timeout: 15000});
  const countIs = text => deck.waitForFunction(
    text => document.querySelector('.present-notes .present-count')?.textContent === text, text, {timeout: 15000});

  await check('Present opens the slides window on the slide shown in the slide pane', async () => {
    await deck.getByRole('button', {name: 'Next step'}).click();
    const pane = await deck.locator('main .deck-count').textContent();
    assert.equal(pane, '2 / 5');
    const popup = context.waitForEvent('page');
    await presentButton.click();
    slides = await popup;
    await slideAt(2);
    await countIs('2 / 5');
    assert.equal(await deck.locator('main.deck-studio[inert]').count(), 1);
    assert.equal(await slides.locator('.present-hint').textContent(), 'Press F for full screen');
    return `slide pane ${pane}; slides window ${slides.url().replace(front, '')} shows data-page=${await slidePage()}; notes view ${await count()}`;
  });

  await check('Any key in the slides window, even an unmapped one, removes the full-screen hint', async () => {
    await slides.keyboard.press('x');
    assert.equal(await slides.locator('.present-hint').count(), 0);
    await slideAt(2);
    return 'x: hint gone, still on page 2';
  });

  await check('ArrowRight in the notes page moves the slides page, and the reverse', async () => {
    await deck.keyboard.press('ArrowRight');
    await slideAt(3);
    await countIs('3 / 5');
    await slides.keyboard.press('ArrowLeft');
    await countIs('2 / 5');
    await slideAt(2);
    return 'notes ArrowRight: slides 2 -> 3; slides ArrowLeft: notes 3 / 5 -> 2 / 5';
  });

  // Walk the whole deck from the notes view: one advance per page, so the reveals frame takes five advances.
  const walk = [];
  await check('Home then nine ArrowRight presses walk every page; the elapsed time never shows a negative value', async () => {
    await deck.keyboard.press('Home');
    await slideAt(1);
    await countIs('1 / 5');
    for (let page = 1; page <= 10; page++) {
      if (page > 1) {
        await deck.keyboard.press('ArrowRight');
        await slideAt(page);
      }
      walk.push({page, slides: await slidePage(), bar: await bar(), body: await body(), elapsed: await elapsed()});
    }
    const lines = walk.map(w => `page ${w.page}: slides data-page=${w.slides}; bar "${w.bar}"; elapsed ${w.elapsed}; notes "${w.body}"`);
    for (const w of walk) assert.match(w.elapsed, /^\d\d:\d\d:\d\d$/, lines.join('\n'));
    // The clock ticks once a second, so 3 s later the elapsed time has moved on by at least two seconds.
    const seconds = text => text.split(':').reduce((total, part) => total * 60 + Number(part), 0);
    await deck.waitForTimeout(3000);
    const later = await elapsed();
    assert.ok(seconds(later) >= seconds(walk[9].elapsed) + 2, `elapsed ${walk[9].elapsed}, then ${later} 3 s later`);
    return [...lines, `3 s later: elapsed ${later}`].join('\n      ');
  });

  await check("The starter's \\pause frame and its [<+->] frame take one advance per step, then move to the next frame", async () => {
    // In the starter both are one frame, "Reveals": two \pause steps, then a three-item [<+->] list (pages 4 to 8).
    const reveals = walk.slice(3, 8);
    assert.deepEqual(reveals.map(w => w.slides), ['4', '5', '6', '7', '8']);
    reveals.forEach((w, i) => assert.equal(w.bar, `4 / 5 | Reveals | step ${i + 1} / 5`));
    assert.equal(walk[8].bar, '5 / 5 | Placement by numbers | step 1 / 2');
    return 'pages 4-8 show "4 / 5 Reveals step 1..5 / 5", page 9 shows "5 / 5 Placement by numbers step 1 / 2"';
  });

  await check("The notes for the starter's example section show on its slide; other slides show `No notes for this slide`", async () => {
    assert.equal(walk[1].body, 'What to say on this slide.');
    for (const w of walk) if (w.page !== 2) assert.equal(w.body, 'No notes for this slide', `page ${w.page}`);
    assert.equal(await notes.locator('.present-unmatched').count(), 0);
    return 'page 2 (An aligned derivation): "What to say on this slide."; pages 1, 3-10: "No notes for this slide"; no unmatched warning';
  });

  await check('Reloading the slides page returns it to the current page without the hint; reloading the deck page asks first, then leaves the slides page working', async () => {
    await deck.keyboard.press('ArrowLeft');
    await slideAt(9);
    await slides.reload();
    await slideAt(9);
    await countIs('5 / 5');
    assert.equal(await slides.locator('.present-hint').count(), 0, 'the hint stays dismissed after a reload');
    await deck.waitForFunction(() => !document.querySelector('.present-notes .present-warning'));
    let prompt = '';
    deck.once('dialog', dialog => { prompt = dialog.type(); void dialog.accept(); });
    await deck.reload();
    assert.equal(prompt, 'beforeunload', 'reloading the deck tab during a talk asks first');
    await presentButton.waitFor();
    assert.equal(await notes.count(), 0, 'the deck page shows the deck screen again');
    await slides.keyboard.press('ArrowLeft');
    await slideAt(8);
    // Present again: the same named window is reused and follows the deck's slide pane.
    await deck.waitForFunction(() => !document.querySelector('button[aria-label="Present"]').disabled);
    const pane = await deck.locator('main .deck-count').textContent();
    await presentButton.click();
    await slideAt(1);
    await countIs(pane);
    assert.equal(context.pages().length, 2, 'no third window');
    await deck.keyboard.press('ArrowRight');
    await slideAt(2);
    return `after slides reload: data-page=9, notes 5 / 5, no hint, no warning; deck reload prompted (${prompt}); after deck reload: slides ArrowLeft -> 8; Present again reused the window at page 1 (${pane}) and ArrowRight -> 2`;
  });

  await check('F in the slides window toggles full screen', async () => {
    await slides.keyboard.press('f');
    await slides.waitForFunction(() => !!document.fullscreenElement, null, {timeout: 5000});
    await slides.keyboard.press('f');
    await slides.waitForFunction(() => !document.fullscreenElement, null, {timeout: 5000});
    await slideAt(2);
    return 'f: document.fullscreenElement set; f again: full screen left, still on page 2';
  });

  await check('`End` returns to the deck screen with the editor\'s text unchanged', async () => {
    const textAtStart = await editorText();
    await notes.locator('.present-bar-bottom').getByRole('button', {name: 'End', exact: true}).click();
    await notes.waitFor({state: 'detached'});
    await slides.waitForEvent('close', {timeout: 5000}).catch(() => {});
    assert.ok(slides.isClosed(), 'slides window closed');
    assert.equal(await deck.locator('main.deck-studio[inert]').count(), 0);
    assert.equal(await editorText(), textAtStart);
    assert.equal(await editorText(), textBefore);
    assert.equal(await deck.locator('main .deck-count').textContent(), '2 / 5');
    return `notes view gone, slides window closed, main not inert, slide pane at 2 / 5, editor text identical (${textBefore.length} chars)`;
  });

  await check('With `window.open` stubbed to return `null`, the notes view shows `Reopen slides`', async () => {
    await deck.evaluate(() => { window.open = () => null; });
    await presentButton.click();
    await notes.waitFor();
    const warning = await notes.locator('.present-warning').first().textContent();
    assert.equal(warning, 'The slides window was blocked.Reopen slides');
    assert.equal(await notes.getByRole('button', {name: 'Reopen slides'}).count(), 1);
    await notes.locator('.present-bar-bottom').getByRole('button', {name: 'End', exact: true}).click();
    await notes.waitFor({state: 'detached'});
    return `warning "${warning.replace('Reopen slides', '')}" with a "Reopen slides" button; End closed it`;
  });

  await check('Notes typed just before Present, inside the autosave delay, show in the notes view', async () => {
    await deck.locator('select[aria-label="Choose deck source file"]').selectOption('notes.md');
    await deck.waitForFunction(() => document.querySelector('.cm-content')?.textContent.includes('What to say on this slide.'));
    await deck.locator('.cm-content').click();
    await deck.keyboard.press('ControlOrMeta+End');
    await deck.keyboard.type(' Typed just before Present.');
    const before = await deck.locator('.save-state').textContent();
    await presentButton.click();
    await notes.waitFor();
    await deck.waitForFunction(() => document.querySelector('.present-notes .present-body')?.textContent.includes('Typed just before Present.'),
      null, {timeout: 5000});
    const shown = await body();
    await notes.locator('.present-bar-bottom').getByRole('button', {name: 'End', exact: true}).click();
    await notes.waitFor({state: 'detached'});
    assert.equal(before, 'Unsaved changes', 'the edit was still unsaved when Present was pressed');
    return `editor "${before}" at the click; notes view shows "${shown}"`;
  });

  await check('No page errors in either window', async () => {
    assert.deepEqual(errors, []);
  });
} finally {
  await teardown();
}
const failed = results.filter(([status]) => status === 'FAIL').length;
console.log(`${results.length - failed} passed, ${failed} failed. Temporary servers stopped and data deleted.`);
process.exitCode = failed ? 1 : 0;
