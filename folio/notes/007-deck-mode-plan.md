# Deck Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give Folio a second project kind, a Beamer slide deck, with its own
screen and a private draft loop an agent can use to build and look at slides.

**Architecture:** A `kind` on the project registry selects between the existing
paper screen and a new `DeckStudio` component; the paper screen's code is not
edited. Frame, reveal-step and overflow metadata are computed by a new pure
module `deck.py` after a deck build. One extracted build routine in
`Workspace` serves both the normal compile and a new synchronous draft
endpoint that never publishes its result.

**Tech Stack:** Python 3.14 stdlib HTTP server, Tectonic (`--only-cached`),
`pdftoppm`, Next.js/React with CodeMirror 6, `unittest`, `node --test`.

**Spec:** `notes/006-deck-mode.md`. Read it first; this plan does not repeat
its reasoning.

## Global Constraints

- Work on branch `deck-mode` of `~/dev/overleaf-alt` (default branch `main`).
  Leave the untracked `folio/folio.json.bak` alone. All paths below are
  relative to `folio/`.
- **No visible or behavioural change for paper projects.** Every existing test
  passes with no existing assertion edited. `LatexStudio` in `app/page.tsx` is
  not modified beyond losing `export default`.
- Tests use temporary projects and unused ports. Never a real paper as a
  fixture, never stop or restart the server on 4338/4339, never start AI runs.
- Compile stays `tectonic --only-cached --untrusted --synctex --keep-logs
  --keep-intermediates --reruns 2`, in exactly one place in the code.
- Main file stays `main.tex`; decks use the `<project>/manuscript/` layout.
- Paper entries in `Projects.listing()` keep the exact shape
  `{'id', 'name'}`; only decks add `'kind': 'deck'`.
- The paper rule "never compile automatically after an AI edit" is unchanged.
- Run after each task, from `folio/`:
  `.venv/bin/python -m unittest discover -p 'test_*.py'`,
  `npx tsc --noEmit`, `node --experimental-strip-types --test lib/*.test.ts`.
  The last task also runs `.venv/bin/python scripts/check_native.py` and
  `npm run build`.
- Commit after each task with a message starting `Deck mode:`.

## Review Focus

Each line is pinned by a test in the task named.

1. A deck whose buffer has more or fewer `\begin{frame}` than the last build
   (the author is mid-edit): selection never throws and never points past the
   last built frame. Task 6.
2. `\begin{frame}` inside a `%` comment or after `\verb`-free commented-out
   blocks must not count as a frame, in both the Python and the browser
   counters, or every later slide maps one off. Tasks 3 and 6.
3. A draft requested while a normal compile is running, and two drafts at
   once: each returns its own build, and `latest` ends as the normal build.
   Task 4.
4. A draft overlay naming a file that is not an editable source (`../x`,
   `foliodeck.sty`, an absolute path) is refused with a 400 and writes
   nothing. Task 4.
5. A deck that compiles to zero frames or whose `.nav` is missing or
   unparsable: the build succeeds with the one-frame-per-page fallback and the
   screen renders. Tasks 3 and 7.

---

### Task 1: Project kind

**Files:**
- Modify: `paper_projects.py` (`listing`, `get`, `create`, the `POST /latex-api/projects` branch)
- Modify: `latex_server.py` (`Workspace.__init__` default `self.kind = 'paper'`; `Workspace.discover`)
- Create: `test_deck_projects.py`

**Interfaces:**
- Produces: registry item key `kind` in `{'paper', 'deck'}`, absent meaning
  paper. `Projects.create(name: str, kind: str = 'paper') -> dict` returning
  `{'id', 'name'}` plus `'kind': 'deck'` for decks. `Workspace.kind: str`.
  `POST /latex-api/projects` body `{"name": str, "kind"?: "paper" | "deck"}`.
- Consumes: `starter/deck/` from Task 2. Until it exists the tests create a
  stand-in by patching the starter path, so write `create` to take the starter
  directory from a module-level `STARTERS = {'paper': ROOT/'starter'/'manuscript', 'deck': ROOT/'starter'/'deck'}`.

- [ ] **Step 1: Write failing tests** in `test_deck_projects.py`, reusing the
  `setUp` pattern of `test_paper_projects.py` and patching
  `paper_projects.STARTERS['deck']` to a temp directory holding a one-frame
  `main.tex`:

```python
def test_registry_without_kind_lists_papers_unchanged(self):
    self.assertEqual(self.projects.listing(), [{'id': 'my-paper', 'name': 'My Paper'}])
    self.assertEqual(self.projects.get('my-paper').kind, 'paper')

def test_create_deck_records_kind_and_copies_deck_starter(self):
    with patch.object(Workspace, 'compile'):
        made = self.projects.create('Group meeting', kind='deck')
    self.assertEqual(made['kind'], 'deck')
    self.assertIn({'id': made['id'], 'name': 'Group meeting', 'kind': 'deck'}, self.projects.listing())
    ws = self.projects.get(made['id'])
    self.assertEqual(ws.kind, 'deck')
    self.assertIn('\\begin{frame}', (ws.project / 'main.tex').read_text())
    self.assertIn('deck', (ws.root / 'AGENTS.md').read_text().lower())

def test_create_rejects_unknown_kind(self):
    with self.assertRaises(ValueError):
        self.projects.create('X', kind='poster')

def test_deck_file_list_is_main_plus_inputs_with_no_skip_warnings(self):
    ...  # ws.files == ('main.tex',) and ws.warnings == []

def test_paper_create_still_copies_manuscript_starter(self):
    ...  # create('P') has no 'kind' key in its result or its registry item
```

  Check the first test's expected id against how `setUp` names the initial
  project before asserting on it.

- [ ] **Step 2: Run** `.venv/bin/python -m unittest test_deck_projects -v`. Expected: FAIL (`create` takes no `kind`).
- [ ] **Step 3: Implement.** `listing` adds `kind` only when the item's kind is
  `'deck'`. `get` sets `ws.kind` beside `ws.journal`, then calls
  `ws.discover()` again if the kind is deck. `discover` skips the
  `DEFAULT_EDITABLE` fallback when `self.kind == 'deck'`. `create` validates
  the kind, copies `STARTERS[kind]`, writes the deck `AGENTS.md` text from the
  spec's "Agent draft loop" and reveals paragraphs for decks (paper text
  unchanged), and stores `kind` in the registry item only for decks. The POST
  branch passes `body.get('kind', 'paper')`.
- [ ] **Step 4: Run** the new tests and the full Python suite. Expected: all pass, including the untouched `test_paper_projects.py`.
- [ ] **Step 5: Commit.**

### Task 2: Starter deck, placement command, cache priming, packaging

**Files:**
- Create: `starter/deck/main.tex`, `starter/deck/foliodeck.sty`
- Modify: `scripts/prime_tex_cache.py`, `scripts/package_clean.py`, `test_package.py` (add assertions only)
- Create: `test_deck_starter.py`

**Interfaces:**
- Produces, in `foliodeck.sty`:
  - `\place<overlay>{x}{y}[width]{content}`: top-left corner at fractions
    $(x, y)$ of the slide, origin top-left; `width` is a fraction of the slide
    width, default natural width; the optional `<overlay>` is a Beamer overlay
    specification.
  - When the placed box's right or bottom edge passes the slide edge it writes
    exactly `Package foliodeck Warning: placed box leaves the slide` to the log.
  - When `folio-grid.on` exists in the working directory, every slide gets a
    grid at steps of $0.1$ with labels `0.1` … `0.9` on both axes.
- Produces: `starter/deck/main.tex` with five frames in this order: title;
  aligned derivation; two columns with a figure placeholder drawn in LaTeX (no
  binary asset); reveals (one `\pause` paragraph pair and one
  `\begin{itemize}[<+->]` list, with a comment explaining each); placement
  (two `\place` boxes, the second `\place<2->`). 16:9, navigation symbols off,
  slide numbers on, packages `amsmath, amssymb, bm, graphicx`, a short macro
  block.

- [ ] **Step 1: Write failing tests** in `test_deck_starter.py`. Each compiles
  with the spec's exact Tectonic command into a temp directory and is skipped
  with reason `'Beamer is not in the Tectonic cache; run scripts/prime_tex_cache.py'`
  when the `--only-cached` compile of the starter fails for a missing file:

```python
def test_starter_compiles_offline_with_expected_pages(self):
    # 5 frames; reveals frame has 2 + N steps, placement frame 2: assert the .nav frame count is 5
    # and the page count equals the sum of steps you wrote into the starter

def test_place_warns_when_box_leaves_slide(self):
    # a frame with \place{0.9}{0.5}[0.3]{x}: log contains 'Package foliodeck Warning: placed box leaves the slide'
    # a frame with \place{0.1}{0.1}[0.3]{x}: log does not

def test_overlay_place_is_absent_on_first_step(self):
    # \place<2->{0.5}{0.5}{UNIQUEWORD}: pdftotext of page 1 lacks UNIQUEWORD, page 2 has it

def test_grid_only_with_flag_file(self):
    # pdftotext output contains '0.5' grid label only when folio-grid.on exists
```

- [ ] **Step 2: Run.** Expected: FAIL (no starter).
- [ ] **Step 3: Write `foliodeck.sty` and `main.tex`.** TikZ overlay or
  `textpos`, your choice; measure the box to emit the warning.
- [ ] **Step 4: Extend `scripts/prime_tex_cache.py`** to copy and compile
  `starter/deck` online after the manuscript starter, and run it once:
  `.venv/bin/python scripts/prime_tex_cache.py`. Expected: exits 0.
- [ ] **Step 5: Extend `scripts/package_clean.py`** to ship every file under
  `starter/deck`, and add to `test_package.py` an assertion that the archive
  holds `starter/deck/main.tex` and `starter/deck/foliodeck.sty`.
- [ ] **Step 6: Run** the new tests and the full suite. Expected: pass, none skipped.
- [ ] **Step 7: Commit.**

### Task 3: Frame, step and overflow metadata

**Files:**
- Create: `deck.py`, `test_deck.py`

**Interfaces:**
- Produces (all pure, no I/O):
  - `frame_pages(nav: str) -> list[tuple[int, int]]` from
    `\headcommand {\beamer@framepages {first}{last}}` lines, 1-based pages.
  - `frame_sources(sources: dict[str, str], order: list[str]) -> list[dict]`,
    one `{'file': str, 'line': int, 'title': str}` per `\begin{frame}` in input
    order; `line` 1-based; `title` from `\begin{frame}{…}` or a following
    `\frametitle{…}`, else `''`. A `\begin{frame}` after an unescaped `%` on
    its line does not count.
  - `overflow_pages(log: str) -> set[int]`: the page shipped next after each
    `Overfull \vbox` or `Package foliodeck Warning: placed box leaves the slide`
    line, reading page markers `[n` from the log.
  - `frame_table(nav: str, log: str, sources: dict[str, str], order: list[str], page_count: int) -> dict`
    returning `{'frames': [{'first', 'last', 'file', 'line', 'title'}], 'overflow': [frame_index, …], 'mapped': bool}`
    with 0-based frame indices. When the nav frame count is zero, differs from
    the source frame count, or the ranges do not tile `1..page_count`, it
    returns one frame per page with `file` and `line` `None`, `title` `''`,
    `mapped` `False`, and overflow still attributed by page.

- [ ] **Step 1: Write failing tests** in `test_deck.py`, using as fixtures the
  real `.nav` and log text recorded in the spec's check (three frames with
  ranges `1–3`, `4–4`, `5–5`; `Overfull \vbox` before `[4`):

```python
def test_frame_pages_reads_ranges(self):            # == [(1, 3), (4, 4), (5, 5)]
def test_frame_sources_order_lines_titles(self):    # two files via order; titles 'One', '' …
def test_commented_frame_is_not_counted(self):      # '% \\begin{frame}' ignored, '\\% \\begin{frame}' counted
def test_overflow_attributed_to_next_page(self):    # == {4}
def test_place_warning_counts_as_overflow(self):
def test_frame_table_happy_path(self):              # overflow == [1], mapped True, frames[0]['last'] == 3
def test_frame_table_falls_back_on_count_mismatch(self):  # 5 one-page frames, mapped False, overflow == [3]
def test_frame_table_empty_nav_and_zero_pages(self):      # frames == [], no exception
```

- [ ] **Step 2: Run** `.venv/bin/python -m unittest test_deck -v`. Expected: FAIL (no module).
- [ ] **Step 3: Implement `deck.py`.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 4: Shared build routine, deck metadata, draft endpoint, sized page images

**Files:**
- Modify: `latex_server.py` (`Workspace._compile`, `Workspace.page`, `do_GET` page route, `do_POST`)
- Create: `test_deck_builds.py`

**Interfaces:**
- Consumes: `deck.frame_table` (Task 3), `Workspace.kind` (Task 1).
- Produces:
  - `Workspace._build(sources: dict[str, str], revision: str, *, draft: bool = False, grid: bool = False) -> tuple[dict, str]`
    returning `(metadata, log)` and raising on failure exactly as the body of
    `_compile` does today. It holds the only Tectonic command line. For deck
    workspaces `metadata` gains `frames`, `overflow`, `mapped` from
    `frame_table`; with `draft=True` it gains `'draft': True`; with `grid=True`
    it writes an empty `folio-grid.on` into the build's source directory.
    Paper metadata keys are exactly today's.
  - `Workspace._compile` calls `_build` and then does what it does today
    (`latest.json`, `self.latest`, status fields, `prewarm`). No observable
    change.
  - `Workspace.draft(files: dict[str, str], grid: bool = False) -> dict`:
    synchronous. Validates every key with `self.path(name)` and every value as
    a string of at most 1 000 000 characters, overlays them on
    `self.sources()`, calls `_build(..., draft=True, grid=grid)`, prunes draft
    builds to the 5 most recent, and returns `{'build': metadata, 'log': log[-16000:]}`
    or, on a compile failure or timeout, `{'error': str, 'log': str}`. Raises
    `ValueError('Drafts are for deck projects.')` for papers. Never takes the
    `building` flag, never writes the project directory, `latest.json` or
    `self.latest`, never prewarms.
  - `Workspace.page(identifier, number, width=2400)` with `width` in
    `{320, 1600, 2400}`, else `ValueError('Invalid width.')`. Width 2400 keeps
    the file name `page-{n}.png`; others use `page-{n}-w{width}.png`.
  - `GET /latex-api/build/<id>/page/<n>.png?w=320|1600` (no `w` is today's
    behaviour). This replaces the spec's separate thumbnail route.
  - `POST /latex-api/draft` with body `{"files": {name: text}, "grid": bool}`,
    requiring `X-Folio-Write: 1` like other writes, returning `draft()`'s dict
    with status 200 in both the built and the compile-error case.
  - When a deck build fails and the log shows a file Tectonic could not find
    in its cache, the error string starts with
    `A LaTeX package this deck uses is not cached. Run scripts/prime_tex_cache.py, or compile the deck once online.\n`.

- [ ] **Step 1: Write failing tests** in `test_deck_builds.py`. Stub the
  compiler by patching `subprocess.run` in `latex_server` with a fake that
  writes `main.pdf` (a real small PDF made with `pypdf`), `main.synctex.gz`,
  `main.nav` and `main.log` into the `--outdir`, the way the existing compile
  tests in `test_latex_server.py` fake Tectonic (follow that file's helper if
  one exists):

```python
def test_paper_build_metadata_keys_unchanged(self):
    # keys == {'id','builtAt','revision','seconds','pages','pdfHash'}
def test_deck_build_metadata_has_frames_overflow_mapped(self):
def test_draft_leaves_latest_files_history_and_building_untouched(self):
    # latest id, latest.json bytes, main.tex bytes, versions HEAD all equal before/after; status()['building'] False
def test_draft_overlay_reaches_the_compiler(self):       # fake records source/main.tex content
def test_draft_grid_flag_file_only_when_asked(self):
def test_draft_refuses_non_editable_overlay_names(self): # '../x', 'foliodeck.sty', '/etc/passwd' -> ValueError, no build dir created
def test_draft_refuses_paper_projects(self):
def test_draft_returns_error_dict_on_compile_failure_and_timeout(self):
def test_drafts_pruned_to_five_and_normal_builds_never_pruned(self):
def test_draft_during_compile_and_two_drafts_at_once(self):
    # hold the fake compiler on an Event; start compile(), run two draft() calls in threads, release:
    # three distinct build ids, latest == the normal build's id
def test_page_width_variants_and_invalid_width(self):
def test_uncached_package_error_leads_with_priming_hint(self):
def test_draft_route_over_http(self):                    # 200 with build; 403 without X-Folio-Write
```

- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Extract `_build` from `_compile`**, then run the whole
  existing suite before adding anything else. Expected: PASS with no test
  edited. This is the only change on the paper path; stop and report if any
  existing test needs touching.
- [ ] **Step 4: Implement** deck metadata, `draft`, pruning, page widths, the
  two routes and the cache hint.
- [ ] **Step 5: Run** new tests and the full suite. Expected: PASS.
- [ ] **Step 6: Commit.**

### Task 5: `scripts/deck_draft.py`

**Files:**
- Create: `scripts/deck_draft.py`, `test_deck_draft_script.py`

**Interfaces:**
- Consumes: `POST /latex-api/p/<id>/draft`, `GET …/page/<n>.png?w=1600`, `GET …/file?path=` (Task 4).
- Produces: CLI
  `deck_draft.py <project-id> --out DIR [--file NAME=PATH]... [--slides 3,5 | --slides all] [--step last|all|N] [--grid] [--port N]`.
  `--slides` are 1-based frame numbers, default `all`; `--step` picks which
  page of each frame to fetch, default `last`. Writes
  `DIR/slide-FF-step-SS.png`. Prints one line per frame
  (`3  steps 4  main.tex:41  "The ELBO"  OVERFLOW`) and exits 1 with the log
  tail on a compile error. `--port` defaults to `folio_config.API_PORT`. Also
  `deck_draft.py <project-id> --read NAME` printing a JSON `{"version", "content"}`
  so the agent can read a file with its version.

- [ ] **Step 1: Write failing tests** that start a `LocalHTTPServer` on a free
  port with the Task 4 fake compiler and run the script as a subprocess:
  PNGs named as above exist and are PNG; `--slides 2 --step all` fetches every
  step of frame 2; overflow is printed; a compile error exits 1; Folio offline
  exits 2 with `Folio is offline`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** with `urllib` only.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 6: Browser-side frame helpers

**Files:**
- Create: `lib/deck.ts`, `lib/deck.test.ts`

**Interfaces:**
- Produces:

```ts
export type Frame = { first: number; last: number; file: string | null; line: number | null; title: string };
export type DeckBuild = Build & { frames: Frame[]; overflow: number[]; mapped: boolean };  // Build from components/latex-pdf
export function frameStarts(text: string): number[];            // 1-based lines of uncommented \begin{frame}
export function fileOffset(frames: Frame[], path: string): number | null;  // index of the first built frame in this file
export function frameAtCursor(frames: Frame[], path: string, text: string, line: number): number | null;
export function lineOfFrame(frames: Frame[], index: number, path: string, text: string): number | null;
export function frameOfPage(frames: Frame[], page: number): number;
export function stepPage(frames: Frame[], page: number, delta: 1 | -1, pageCount: number): number;
```

  `frameAtCursor` returns the built frame index for the frame the cursor line
  is in, counting frames in the live `text`; `null` before the first frame,
  when the file has no built frames, or when the index would pass the last
  built frame. `lineOfFrame` is the inverse from the live text, `null` when
  the frame is in another file or no longer present. `stepPage` moves one PDF
  page and clamps to `1..pageCount`.

- [ ] **Step 1: Write failing tests** in `lib/deck.test.ts`: `frameStarts`
  ignores `% \begin{frame}` and counts `\% \begin{frame}`; cursor inside the
  second frame of a second file maps to `offset + 1`; a line typed above frame
  1 does not change the mapping; a buffer with one more frame than the build
  returns `null` for the extra frame; a buffer with fewer frames still maps
  the ones it has; `stepPage` at the last page stays; `frameOfPage` with
  `frames == []` returns `0`; unmapped frames (`file: null`) make
  `frameAtCursor` and `lineOfFrame` return `null`.
- [ ] **Step 2: Run** `node --experimental-strip-types --test lib/deck.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 7: Deck screen, chooser, switcher

**Files:**
- Create: `components/deck-studio.tsx`, `components/deck-slide.tsx`
- Modify: `app/page.tsx` (remove `export default` from `LatexStudio`; add the chooser as the new default export at the end of the file; nothing else)
- Modify: `components/paper-switcher.tsx`
- Modify: the stylesheet that defines `.pdf-paper` (append deck rules only)

**Interfaces:**
- Consumes: `lib/deck.ts` (Task 6); `GET /latex-api/projects` with `kind`
  (Task 1); status `latest` carrying `frames`, `overflow`, `mapped` (Task 4);
  page images with `?w=320` (Task 4); existing `LatexEditor`, `PaperSwitcher`,
  `paperFetch`, `api`, `/inverse`, `/figures/upload`.
- Produces:
  - `export function DeckStudio()` in `components/deck-studio.tsx`.
  - `export function DeckSlide({ build, page, onSelect }: { build: DeckBuild; page: number; onSelect: (page: number, x: number, y: number) => void })`
    and `export function DeckStrip({ build, current, onPick }: { build: DeckBuild; current: number; onPick: (frame: number) => void })`
    in `components/deck-slide.tsx`.
  - Chooser `export default function Home()`: fetches the projects listing,
    renders `<DeckStudio/>` when the current project's kind is `'deck'`,
    `<LatexStudio/>` otherwise (including when the fetch fails), and `null`
    until the fetch settles.

Behaviour, all from the spec's "Deck screen" section:

- Editing state (open, save, 900 ms autosave, local recovery, version
  conflict, 2 s reload poll, ⌘↵ compile, 1.3 s status poll while building) is
  copied from `LatexStudio`, with localStorage keys prefixed `folio-deck-` so
  deck and paper drafts never share a key.
- The slide pane shows one page fitted to the pane at the build's aspect
  ratio, a counter `3 / 12` and, for a frame with more than one page,
  `step 2 / 4`. Selecting a frame shows its last page. Left and right arrows
  (when focus is not in the editor) and the buttons call `stepPage`.
- `DeckStrip` shows each frame's last page at `?w=320`, a `!` badge for frames
  in `overflow`, and a step count badge when `last > first`.
- Thumbnail click selects the frame and scrolls the editor to `lineOfFrame`,
  switching file first when the frame is in another file. Cursor movement
  selects `frameAtCursor` when it is not `null`. A click on the large slide
  calls the existing inverse route.
- When `mapped` is false the strip is one thumbnail per page and thumbnail
  clicks use the inverse route at the page centre.
- Compile errors show the log in the same place and style as the paper
  screen, keeping the last good slides. With no build yet the pane says so.
- Dropping a png, jpg, jpeg, pdf or eps file on the screen posts it to the
  existing upload route and shows `Saved figures/<name>` or, when the name
  exists, `figures/<name> already exists`.
- No Review, Line edits, Refine or Objectives controls.
- `PaperSwitcher`: `Paper` gains `kind?: 'deck'`; deck options render as
  `Name · deck`; the New dialog gains a Paper / Deck choice (default Paper)
  and sends `kind: 'deck'` when Deck is chosen. Props are unchanged.

- [ ] **Step 1: Build the components and chooser.** No unit tests here; logic
  worth testing lives in `lib/deck.ts`.
- [ ] **Step 2: Run** `npx tsc --noEmit` and the lint script. Expected: clean.
- [ ] **Step 3: Verify in a browser on unused ports.** Start a second Folio
  from this branch with a temporary workspace and ports other than 4338/4339
  (`FOLIO_FRONTEND_PORT` and `FOLIO_API_PORT` set the ports; the other
  `FOLIO_<NAME>` variables in `folio_config.py` override `folio.json` keys such
  as the workspace; do not touch the running instance). Create a temporary paper and a deck, then check
  and record each: paper screen identical to `main` (screenshot both); deck
  thumbnails and counts; thumbnail to source and cursor to slide in both
  directions; stepping through the reveals frame; the `!` badge after adding
  `\vspace{20cm}` to a frame; a compile error and recovery; deleting every
  frame (Review Focus 5); figure drop and duplicate drop; switching paper to
  deck and back.
- [ ] **Step 4: Commit.**

### Task 8: Agent loop documentation and final verification

**Files:**
- Modify: `AGENTS.md` (add deck mode to "What must keep working"; add a "Decks" section with the draft loop and the compile-after-save rule for decks)
- Modify: `README.md` (short "Slide decks" section: creating one, reveals, `\place`, priming)
- Modify: `~/.claude/skills/folio-latex/SKILL.md` (a "Decks" section: the five-step loop from the spec with the `deck_draft.py` commands, grid usage, reveal rules, and "look at every changed slide before saving")
- Modify: `notes/000-index.md` (register this plan), `notes/006-deck-mode.md` (note the thumbnail-route deviation from Task 4)

- [ ] **Step 1: Write the documentation.**
- [ ] **Step 2: End-to-end check of the agent loop** against the Task 7 test
  instance, with the real compiler: `deck_draft.py --read main.tex`; move the
  starter's second `\place` box in a scratch copy; draft with `--grid`; read
  the PNG and confirm the box moved and the grid shows; confirm the browser
  preview did not change; save through `POST /file`; compile; confirm the
  browser buffer and preview update. Record what was seen.
- [ ] **Step 3: Run every check** in Global Constraints, including
  `scripts/check_native.py` and `npm run build`. Expected: all pass. Paste the
  summaries into the task report.
- [ ] **Step 4: Commit.** Do not merge or push; leave the branch for review.
