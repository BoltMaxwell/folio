# Present Mode and Speaker Notes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Present button on Folio's deck screen that opens a slides-only window stepping through reveal pages full screen, while the deck tab shows the current slide's speaker notes from a separate `notes.md`.

**Architecture:** The server learns one new editable file for deck projects, `notes.md`, kept out of every compile, and each built frame gains its Beamer `label`. Pure TypeScript helpers parse the notes, match sections to frames by label then title, and map keys to page moves. Two React components, a slides window and a notes overlay, hold the same page number and keep each other in step over a `BroadcastChannel`.

**Tech Stack:** Python 3 standard library (`unittest`), Next/vinext with React and TypeScript, `node:test` run by Node 24 type stripping, KaTeX (already a dependency). No new dependencies.

**Spec:** `notes/008-present-mode.md`. Read it with this plan; background in `notes/006-deck-mode.md`.

## Global Constraints

- All paths are relative to `folio/`. Work on a branch named `present-mode`, never on `main`.
- No new npm or Python dependencies.
- The notes file is exactly `notes.md` at the root of a deck project's manuscript folder. No other `.md` name is editable anywhere; none at all in a paper project.
- `notes.md` is never passed to a compile or a draft, and never changes the project revision.
- A notes section that matches no frame is reported, never dropped and never attached by position.
- Present mode shows the compiled page images untouched and is pinned to the build it started with.
- The audience window shows only the slide on black: no Folio interface, no lasting hint, no white flash between pages.
- The dropdown label is exactly `Speaker notes`. The slides-window hint is exactly `Press F for full screen`. The empty-notes text is exactly `No notes for this slide`.
- Test deck changes on temporary decks on unused ports, never on the author's decks (`AGENTS.md`). Never open a GUI application; browser checks run headless or are reported as not run.
- Python tests: `python3 -m unittest <module> -v`. TypeScript tests: `node --test lib/<name>.test.ts`. Type check: `npx tsc --noEmit`.

## Review Focus

1. Notes text containing HTML (`<img src=x onerror=alert(1)>`) is shown as literal text, never as markup. Pinned in Task 3.
2. A `notes.md` saved with Windows line endings, or with headings written `## Results ##` or with trailing spaces, still splits into the same sections. Pinned in Task 3.
3. The browser blocks the slides window (`window.open` returns `null`): the notes view still opens, says the window was blocked and offers `Reopen slides`. Pinned in Task 5.
4. Either window is reloaded mid-talk: the other keeps working and the reloaded one comes back on the current page. Pinned in Task 4 (protocol) and Task 6 (run-through).
5. A deck with no `notes.md` on disk: status, the file list, compile, draft, export and version snapshots all behave as before. Pinned in Task 2.

---

### Task 1: Frame labels in build metadata

**Files:**
- Modify: `deck.py` (`_file_frames`, `frame_table`)
- Modify: `lib/deck.ts` (`Frame`)
- Test: `test_deck.py`

**Interfaces:**
- Produces: `deck.frame_label(text: str, start: int) -> str`, where `start` is the index just after `\begin{frame}`; returns the `label` option's value or `''`. Every frame dict from `_file_frames`, `frame_sources` and `frame_table` has a `'label'` key (`''` in the unmapped fallback). TypeScript `Frame` gains `label: string`.

- [ ] **Step 1: Write the failing tests** in `test_deck.py`, following the file's existing helpers.

```python
def test_frame_label_forms(self):
    cases = {
        r'\begin{frame}[label=results]': 'results',
        r'\begin{frame}[plain,label=x]{T}': 'x',
        r'\begin{frame}[label=x,fragile]{T}': 'x',
        r'\begin{frame}<2->[label={a,b}]{T}': 'a,b',
        r'\begin{frame}[ label = spaced ]{T}': 'spaced',
        r'\begin{frame}{T}': '',
        r'\begin{frame}[plain]{T}': '',
        r'\begin{frame}' + '\n' + r'\frametitle{T}[label=no]': '',
    }
    for source, want in cases.items():
        self.assertEqual(deck.frame_label(source, len(r'\begin{frame}')), want, source)

def test_frame_sources_carry_label_and_title(self):
    text = '\\begin{frame}[label=intro]\n\\frametitle{Hello}\n\\end{frame}\n% \\begin{frame}[label=no]\n'
    frames = deck.frame_sources({'main.tex': text}, ['main.tex'])
    self.assertEqual([(f['label'], f['title']) for f in frames], [('intro', 'Hello')])

def test_frame_table_fallback_has_empty_labels(self):
    table = deck.frame_table('', '', {'main.tex': ''}, ['main.tex'], 2)
    self.assertEqual([f['label'] for f in table['frames']], ['', ''])
```

- [ ] **Step 2: Run** `python3 -m unittest test_deck -v`. Expected: the three new tests fail (`frame_label` missing, `KeyError: 'label'`).
- [ ] **Step 3: Implement `frame_label`** in `deck.py`: skip spaces and an optional `<...>`; if the next character is not `[`, return `''`; read to the matching `]` counting brace depth; split on commas at brace depth 0; for the item whose key (text before the first `=`, stripped) is `label`, return its value stripped of spaces and one pair of surrounding braces. Call it from `_file_frames` and carry `label` through `frame_table`, including the fallback frames.
- [ ] **Step 4: Add `label: string`** to `Frame` in `lib/deck.ts` and to any frame literals in `lib/deck.test.ts`.
- [ ] **Step 5: Run** `python3 -m unittest test_deck test_deck_builds -v`, `node --test lib/deck.test.ts`, `npx tsc --noEmit`. Expected: all pass.
- [ ] **Step 6: Commit** `Present mode: read Beamer frame labels into build metadata`.

### Task 2: `notes.md` as a deck-only editable file

**Files:**
- Modify: `latex_server.py` (`source_problem`, `Workspace.discover`, `path`, `sources`, `file`, `draft`)
- Create: `starter/deck/notes.md` (personal templates under the git-ignored `starter/decks/` may carry their own)
- Modify if they list starter files: `scripts/package_clean.py`, `test_deck_starter.py`, `test_deck_templates.py`
- Test: `test_deck_projects.py`

**Interfaces:**
- Produces: `latex_server.NOTES_FILE = 'notes.md'`, `latex_server.NOTES_LABEL = 'Speaker notes'`, `latex_server.NOTES_TEMPLATE: str`. `source_problem(project, name, kind='paper')`. For a deck, `GET /latex-api/file?path=notes.md` returns `{path, content, version}` whether or not the file exists, and the existing save route creates it.

`NOTES_TEMPLATE`, verbatim:

```
Speaker notes for this deck. Text above the first heading is ignored.

Each "## " heading names a slide: its title, or the label in
\begin{frame}[label=...]. The text under it shows while that slide is up.

## Title of a slide
What to say on this slide.
```

- [ ] **Step 1: Write the failing tests** in `test_deck_projects.py`. Add a `deck(self)` helper to the test class that creates a deck the way `test_deck_file_list_is_main_plus_inputs_with_no_skip_warnings` does and returns its `Workspace`.

```python
def test_notes_listed_last_with_label_even_when_missing(self):
    ws = self.deck()                                   # helper: create a deck, return its Workspace
    self.assertFalse((ws.project / 'notes.md').exists())
    self.assertEqual(ws.file_list()[-1], {'path': 'notes.md', 'label': 'Speaker notes'})
    self.assertFalse(any('notes.md' in w for w in ws.warnings))

def test_missing_notes_read_as_template_and_first_save_creates(self):
    ws = self.deck()
    got = ws.file('notes.md')
    self.assertEqual(got['content'], latex_server.NOTES_TEMPLATE)
    saved = ws.save('notes.md', '## A\nsay this\n', got['version'])
    self.assertEqual((ws.project / 'notes.md').read_text(), '## A\nsay this\n')
    self.assertEqual(saved['path'], 'notes.md')

def test_notes_never_reach_compile_or_revision(self):
    ws = self.deck()
    before = ws.revision
    ws.save('notes.md', '## A\nx\n', ws.file('notes.md')['version'])
    self.assertNotIn('notes.md', ws.sources())
    self.assertEqual(ws.revision, before)

def test_draft_refuses_notes(self):
    ws = self.deck()
    with self.assertRaises(ValueError):
        ws.draft({'notes.md': 'x'})

def test_other_markdown_and_paper_projects_refused(self):
    ws = self.deck()
    for name in ('other.md', 'sub/notes.md', 'NOTES.md'):
        self.assertIsNotNone(latex_server.source_problem(ws.project, name, 'deck'), name)
    self.assertIsNotNone(latex_server.source_problem(self.ws.project, 'notes.md', 'paper'))
    with self.assertRaises(ValueError):
        self.ws.file('notes.md')

def test_deck_without_notes_file_still_reports_status(self):
    ws = self.deck()
    self.assertIn('files', ws.status())
```

- [ ] **Step 2: Run** `python3 -m unittest test_deck_projects -v`. Expected: the new tests fail.
- [ ] **Step 3: Implement.** `source_problem` accepts `NOTES_FILE` only when `kind == 'deck'`; every caller passes `self.kind`. `discover` appends `NOTES_FILE` last for a deck with label `NOTES_LABEL`, without the exists check or a warning. `sources()` leaves `NOTES_FILE` out. `file()` returns `NOTES_TEMPLATE` when the deck's `notes.md` is missing. `draft` raises `ValueError('notes.md is not a compile source.')` when `files` names it.
- [ ] **Step 4: Check every other reader of the file list.** Run `grep -n "\.files\b\|file_list()\|sources()" *.py` and, for each use reachable from a deck project (objectives, version snapshots, forward and inverse SyncTeX, export, connector, `folio_mcp.py`), confirm it tolerates a listed `.md` that may not exist; fix by filtering `NOTES_FILE` where it does not. Add a test for each fix.
- [ ] **Step 5: Add the starter file.** The starter deck's `notes.md` is `NOTES_TEMPLATE` with its example section replaced by one keyed to the first titled frame of its `main.tex`; a personal template under `starter/decks/` may carry its own the same way. Update any starter file lists the tests or `scripts/package_clean.py` hold.
- [ ] **Step 6: Run** `python3 -m unittest test_deck_projects test_deck_starter test_deck_templates test_deck_builds test_deck_draft_script -v`. Expected: all pass.
- [ ] **Step 7: Commit** `Present mode: notes.md as a deck-only editable file kept out of compiles`.

### Task 3: Notes helpers

**Files:**
- Create: `lib/notes.ts`, `lib/notes.test.ts`

**Interfaces:**
- Consumes: `Frame` from `lib/deck.ts` (Task 1).
- Produces:

```ts
export type NoteSection = {key: string; body: string};
export type NoteMatch = {byFrame: (string | null)[]; unmatched: string[]};
/** Display text of a TeX title: command names, braces and `$` removed, whitespace collapsed. */
export function plainTitle(tex: string): string;
/** Sections of notes.md: one per `## ` heading; text before the first heading is dropped. */
export function parseNotes(text: string): NoteSection[];
/** byFrame[i] is the notes body of frames[i] or null; unmatched lists the keys that found no frame. */
export function matchNotes(sections: NoteSection[], frames: Frame[]): NoteMatch;
/** Safe HTML for a notes body: paragraphs, `-`/`*` and `1.` lists, **bold**, *italic*, inline `$math$`. */
export function renderNotes(body: string): string;
```

Matching rule: keys, labels and titles are compared after `plainTitle(...)`, lower-cased. Sections are taken in file order. A section goes to the first frame not yet given notes whose label equals the key; failing that, to the first such frame whose title equals the key and is not empty; failing that, its key is added to `unmatched`.

`plainTitle`: turn `\X` for a non-letter `X` into `X`, delete `\name` and `\name*`, delete `{`, `}` and `$`, collapse whitespace, trim.

`renderNotes`: escape `&`, `<`, `>`, `"` before anything else; render math with `katex.renderToString(src, {throwOnError: false, trust: false, strict: 'ignore'})`.

- [ ] **Step 1: Write the failing tests** in `lib/notes.test.ts`.

```ts
const f = (title: string, label = ''): Frame => ({first: 1, last: 1, file: 'main.tex', line: 1, title, label});

test('plainTitle strips TeX markup', () => {
  assert.equal(plainTitle('Why $L^2$ \\emph{fails}'), 'Why L^2 fails');
  assert.equal(plainTitle('  R\\&D \\textbf{ plan } '), 'R&D plan');
});
test('parseNotes splits on level-two headings only', () => {
  const s = parseNotes('reminder\n\n## A\none\n### sub\ntwo\n\n## B\n');
  assert.deepEqual(s, [{key: 'A', body: 'one\n### sub\ntwo'}, {key: 'B', body: ''}]);
});
test('parseNotes tolerates CRLF, closing hashes and trailing spaces', () => {
  assert.deepEqual(parseNotes('## Results ##  \r\nline\r\n'), [{key: 'Results', body: 'line'}]);
});
test('label wins over title', () => {
  const m = matchNotes([{key: 'results', body: 'L'}], [f('Results'), f('Other', 'results')]);
  assert.deepEqual(m, {byFrame: [null, 'L'], unmatched: []});
});
test('title match ignores case, spacing and markup', () => {
  const m = matchNotes([{key: 'why l^2  fails', body: 'T'}], [f('Why $L^2$ \\emph{fails}')]);
  assert.deepEqual(m.byFrame, ['T']);
});
test('repeated titles are taken in order, extras reported', () => {
  const m = matchNotes([{key: 'Demo', body: '1'}, {key: 'Demo', body: '2'}, {key: 'Demo', body: '3'}], [f('Demo'), f('X'), f('Demo')]);
  assert.deepEqual(m, {byFrame: ['1', null, '2'], unmatched: ['Demo']});
});
test('untitled frames are reached only by label', () => {
  const m = matchNotes([{key: '', body: 'a'}, {key: 'cover', body: 'b'}], [f('', 'cover'), f('')]);
  assert.deepEqual(m, {byFrame: ['b', null], unmatched: ['']});
});
test('renderNotes escapes HTML and renders the subset', () => {
  const html = renderNotes('<img src=x onerror=alert(1)>\n\n- **bold** and *it*\n- $x^2$');
  assert.ok(!html.includes('<img'));
  assert.ok(html.includes('&lt;img'));
  assert.match(html, /<ul>.*<strong>bold<\/strong>.*<em>it<\/em>.*katex.*<\/ul>/s);
});
```

- [ ] **Step 2: Run** `node --test lib/notes.test.ts`. Expected: FAIL, module not found.
- [ ] **Step 3: Implement `lib/notes.ts`** to the interfaces above. No React or DOM imports, as in `lib/deck.ts`.
- [ ] **Step 4: Run** `node --test lib/notes.test.ts` and `npx tsc --noEmit`. Expected: PASS.
- [ ] **Step 5: Commit** `Present mode: notes parsing, matching and rendering helpers`.

### Task 4: Keys and the window protocol

**Files:**
- Create: `lib/present.ts`, `lib/present.test.ts`

**Interfaces:**
- Consumes: `DeckBuild` from `lib/deck.ts`.
- Produces:

```ts
export type PresentAction = 'next' | 'prev' | 'first' | 'last' | 'fullscreen';
/** Action for a key event with no modifiers held, or null. */
export function presentAction(event: {key: string; metaKey: boolean; ctrlKey: boolean; altKey: boolean}): PresentAction | null;
/** The page after a move, clamped to 1..pageCount. */
export function presentPage(page: number, action: PresentAction, pageCount: number): number;
export type PresentMessage =
  | {type: 'hello'}                                    // a slides window has (re)loaded and wants the state
  | {type: 'state'; build: DeckBuild; page: number}    // the notes view's answer to hello
  | {type: 'page'; page: number}                       // either side moved
  | {type: 'end'}                                      // the notes view ended presenting: the slides window closes
  | {type: 'bye'};                                     // the slides window is closing
export function channelName(project: string, buildId: string): string;   // `folio-present:${project}:${buildId}`
/** URL of the slides window, keeping the current project. */
export function slidesUrl(project: string, buildId: string, page: number): string;   // `?project=…&present=…&page=…`
```

Keys: `ArrowRight`, `ArrowDown`, `' '`, `PageDown` give `next`; `ArrowLeft`, `ArrowUp`, `PageUp` give `prev`; `Home` gives `first`; `End` gives `last`; `f` and `F` give `fullscreen`. Any of meta, ctrl or alt held gives `null`. `presentPage` returns `page` unchanged for `fullscreen`.

Both windows apply a move to their own page first and then post `{type: 'page'}`; on receiving one they set their page. Neither depends on the other being alive.

- [ ] **Step 1: Write the failing tests**: every key above maps as listed; `presentAction({key: 'ArrowRight', metaKey: true, ctrlKey: false, altKey: false})` is `null`; `presentPage(1, 'prev', 9) === 1`, `presentPage(9, 'next', 9) === 9`, `presentPage(4, 'first', 9) === 1`, `presentPage(4, 'last', 9) === 9`, `presentPage(4, 'fullscreen', 9) === 4`; `channelName('p', 'b') === 'folio-present:p:b'`; `new URLSearchParams(slidesUrl('my deck', 'b1', 3).split('?')[1])` has `project` `my deck`, `present` `b1`, `page` `3`.
- [ ] **Step 2: Run** `node --test lib/present.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement `lib/present.ts`.**
- [ ] **Step 4: Run** the test and `npx tsc --noEmit`. Expected: PASS.
- [ ] **Step 5: Commit** `Present mode: key map and window protocol`.

### Task 5: The slides window and the notes view

**Files:**
- Create: `components/present-slides.tsx`, `components/present-notes.tsx`
- Modify: `components/deck-slide.tsx` (export `pageUrl`), `components/deck-studio.tsx`, `app/page.tsx`, `app/globals.css`

**Interfaces:**
- Consumes: everything Tasks 1 to 4 produce; `api` and `currentProject` from `lib/paper-project.ts`; `frameOfPage` from `lib/deck.ts`.
- Produces: `<PresentSlides />` (no props; reads `present` and `page` from the URL) and `<PresentNotes build={DeckBuild} startPage={number} stale={boolean} onEnd={(page: number) => void} />`.

- [ ] **Step 1: `PresentSlides`.** `app/page.tsx` renders it instead of the chooser when the URL has `present`. It opens `channelName(currentProject(), present)`, posts `hello`, and until a `state` arrives shows plain black. Then: the page image from `pageUrl(build, page, 2400)` in an element fitted to the viewport at the build's aspect ratio on `#000`; the previous image stays until the new one has loaded; an off-screen `<img>` preloads `page + 1`. `presentAction` on `keydown` and a click on the slide (`next`) move the page and post it; `fullscreen` toggles `document.documentElement.requestFullscreen()`. The hint `Press F for full screen` shows until the first key or click and is never rendered again. The pointer is hidden after 3 s without `mousemove`. On `end`, `window.close()`. On `pagehide`, post `bye`.
- [ ] **Step 2: `PresentNotes`.** A fixed full-viewport overlay. On mount it calls `window.open(slidesUrl(...), 'folio-slides')`; if that returns `null` it shows `The slides window was blocked.` with a `Reopen slides` button, which is also shown after a `bye`. It answers `hello` with `state`, follows and posts `page`. It loads `notes.md` through the same file call `deck-studio.tsx`'s `openFile` uses, on mount and on each window `focus`, and computes `matchNotes(parseNotes(content), build.frames)`. Layout as in the spec's sketch: top line (slide `n / total`, `plainTitle` of the title, `step i / k` when the frame has more than one page, wall clock, elapsed time that starts on the first move and resets when clicked); body with `renderNotes` output or `No notes for this slide`; bottom line (`Next: ` and the next frame's plain title, text size down and up stored in `localStorage` under `folio-present-notes-size`, `End`). One line of warning when `unmatched` is not empty: the count and the keys. When `build.mapped` is false: `Notes are unavailable: this build's frames could not be matched to the source.` When `stale`: `Slides are from the last compile; newer edits are not shown.` Keys act through `presentAction` on a capturing window `keydown` listener that calls `preventDefault` and `stopPropagation` for every action except `fullscreen`, which it ignores; clicks do not advance. `End` posts `end` and calls `onEnd(page)`.
- [ ] **Step 3: Wire into `DeckStudio`.** State `presenting: {build: DeckBuild; page: number} | null`. A Present button in the header beside Download (the `Presentation` icon is already imported), disabled without a build with the title `Present (compile first)`. It captures the current `build` and `shownPage`, so a later compile does not change what is presented. While `presenting` is set, the `keyboard` and `arrows` handlers return at once, and `<PresentNotes>` is rendered over the still-mounted studio. `onEnd` clears the state and sets the slide pane to the returned page.
- [ ] **Step 4: Styles** in `app/globals.css` next to the `.deck-*` rules: classes prefixed `present-`. The notes view follows the app's light and dark variables; the slides window is `#000` regardless of theme.
- [ ] **Step 5: Run** `npx tsc --noEmit`, `npm run build`, `node --test lib/*.test.ts`. Expected: all pass.
- [ ] **Step 6: Commit** `Present mode: slides window, notes view and the Present button`.

### Task 6: Run-through and documentation

**Files:**
- Modify: `README.md` (Slide decks), `AGENTS.md` (Decks), `notes/006-deck-mode.md` (one line under Non-goals pointing to 008), `notes/008-present-mode.md` (status line), `notes/000-index.md` (entry for this plan), `~/.claude/skills/folio-latex/SKILL.md`

- [ ] **Step 1: Run-through on a temporary deck** on unused ports, created with `POST /latex-api/projects` and `"kind": "deck"`, in headless Chromium through Playwright, which `scripts/check_portable.mjs` already uses. Open the deck page and a second page at the slides URL in the same browser context, and check each line below. If Playwright's browser is not installed and cannot be, say so and report these as not run.
  - Present opens the slides window on the slide shown in the slide pane.
  - `ArrowRight` in the notes page moves the slides page, and the reverse.
  - The starter's `\pause` frame and its `[<+->]` frame take one advance per step, then move to the next frame.
  - The notes for the starter's example section show on its slide; other slides show `No notes for this slide`.
  - Reloading the slides page returns it to the current page; reloading the deck page leaves the slides page working.
  - With `window.open` stubbed to return `null`, the notes view shows `Reopen slides`.
  - `End` returns to the deck screen with the editor's text unchanged.
- [ ] **Step 2: Documentation.** README: how to present, the keys, the notes file and the matching rule with the label example. `AGENTS.md`: `notes.md` is read and saved like any source through the file routes and `scripts/deck_draft.py --read`, is refused by drafts, and the matching rule. The `folio-latex` skill: the same in two or three lines. Mark 008 as built and add the 006 pointer and the index line.
- [ ] **Step 3: Run the whole suite**: `python3 -m unittest discover -p 'test_*.py'` and `node --test lib/*.test.ts`. Expected: no failures. Report any test that was failing before this branch as such.
- [ ] **Step 4: Commit** `Present mode: documentation and run-through`.
