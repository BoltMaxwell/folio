# Line edits Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A **Line edits** header toggle that swaps the editor and PDF for a full-screen, whole-file sentence review. You click suggestions to accept them, edit them in place, and submit them all as one save.

**Architecture:** A new backend module, `line_edits.py`, holds two things:

- **Pure helpers:** prose extraction, span location, the style check, macros, applying spans, and merging.
- **A `LineEdits` store:** one JSON session per paper and file under `<paper root>/line-edits/`.

The store runs the model CLIs through a `run_cli` function factored out of `refine_store.Refiner.call`. It applies accepted items through `Workspace.save`, so a submit gets the usual version check, `Before …` snapshot and Git commit. On the frontend, `components/line-edits.tsx` renders the session using the existing `renderTokens`/`diffTokens` from `lib/refine.ts`. That module gains a cite-chip option and a macro option. `app/page.tsx` adds the toggle.

**Tech Stack:** Python stdlib server with `unittest`; React 19/vinext, TypeScript, KaTeX, and lucide icons.

**Spec:** `notes/004-line-edit-review-mode.md`

## Global Constraints

- Generation runs **on demand only** (the Generate or Regenerate button). There is no background AI work.
- The app **never compiles automatically**. After a submit it offers Recompile.
- Every write goes through `Workspace.save(path, content, version, message)`. Never write the file directly.
- POST routes keep the `X-Folio-Write: 1` check and the origin check. GET and POST routes resolve the path through `workspace.path()`, which enforces the allowlist and symlink rejection.
- Model CLIs run like Refine sentence does. They start from an empty scratch directory with `STRIP_ENV` removed. Sol runs `-a never --sandbox read-only`. Opus runs `--tools ''` with `--setting-sources ''` and `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`/`AUTO_MEMORY=1`.
- Suggestions follow these style rules: **no colons and no semicolons** (enforced by a post-check); American spelling; a light touch; never change a number, citation key or `\ref`; flag facts in the note instead of fixing them.
- Scope is prose only. Skip comments, `figure`/`table` environments (starred too), `tabular`, `algorithm`, verbatim-like environments, captions, `itemize`/`enumerate`/`description`, and anything before `\begin{document}`.
- Tests use temporary papers and fake CLIs. Never use a real paper and never run a real model. Report the real model run as untested.
- Copy:
  - Button label: `Line edits`.
  - Tally: `{a} of {n} accepted, {e} edited`, followed by `, {p} applied` when $p>0$.
  - Item badges: `Accepted`, `Your edit`, `Revised`, `Applied`, `Text changed`.

## Decisions this plan makes (not in note 004)

1. **The model chooses which sentences to suggest.** The server sends the prose blocks. The model returns items only for sentences worth changing. This keeps the light touch, and leaving a sentence out means "fine as is".
2. **Spans are located tolerantly, then stored exactly.** The model's `orig` is matched with any run of whitespace standing for any run of whitespace. If it matches exactly once, inside a prose block, the stored `orig` becomes the exact file text. Anything else is dropped and counted.
3. **Items failing the colon/semicolon check are dropped.** The status line counts them. They are not shown.
4. **Both models.** Items from the two models that cover the same span merge into one item with two `options`, and the screen shows a Sol/Opus switch. Items whose spans overlap without being equal keep the first model's item (Sol first).
5. **Decisions are stored server-side** in the session. This lets them survive a reload or a browser switch until submit. The frontend posts them with a 400 ms debounce.
6. **After a submit**, applied items stay in the list, locked and marked `Applied`. Stale items lose their acceptance and are marked `Text changed`.
7. **Regenerate.** It sends only the undecided items whose span still occurs exactly once, and asks for a new suggestion for exactly those spans. A new suggestion replaces the old one in place, keeping its id, with `revised: true`. If the model declines, the old suggestion stays. Undecided items whose span is gone are removed. **Start over** discards the session.
8. **Timeout.** A whole-file run gets 900 s, against 300 s for one sentence. The file limit is 150,000 characters.

## Data shapes

```json
{ "path": "sections/intro.tex", "version": "<digest at generation>", "created": 0.0,
  "status": "running | complete | failed | cancelled", "effort": "high",
  "jobs": { "sol": { "status": "running", "model": "gpt-6.1-sol", "error": "", "items": [] } },
  "dropped": { "style": 0, "unmatched": 0 },
  "items": [ { "id": 1, "sec": "Principles", "orig": "exact span", "revised": false, "applied": false, "stale": false,
               "options": [ { "model": "sol", "ref": "LaTeX", "note": "why / fact check", "warnings": [] } ] } ],
  "decisions": { "accepted": [1], "edits": { "1": "edited LaTeX" }, "choices": { "1": 0 } },
  "submissions": [ { "version": 2, "accepted": [1], "edits": {}, "text": { "1": "final" },
                     "applied": [1], "stale": [], "submittedAt": "ISO time" } ] }
```

## Review Focus

1. **Whitespace drift.** The model copies `orig` with a reflowed line break or doubled space. The span must still be found and stored as the exact file text. (Task 2, `test_locate_span_tolerates_reflowed_whitespace`)
2. **A sentence that occurs twice in the file.** It must never be applied to either occurrence. It is dropped at generation and is stale at submit. (Task 2, `test_apply_skips_repeated_and_missing_spans`)
3. **Colons inside `\ref{fig:a}`, `\cite{a:b}`, `$a:b$` or `\url{…}`.** These must not trip the colon check. (Task 2, `test_style_check_ignores_colons_in_keys_and_maths`)
4. **Unsaved editor text in the same file.** When the author presses Submit, the buffer is saved first. Spans are then checked against disk, and the editor reloads the applied file. (Task 6, headless check)
5. **A server restart during generation.** The session must load with `status: failed` and "Interrupted by server restart.", not stay running forever. (Task 3, `test_restart_marks_running_session_failed`)

---

### Task 1: Factor the CLI runner out of `Refiner`, and update `AGENTS.md`

**Files:**
- Modify: `refine_store.py` (`Refiner.call`, lines 212–273)
- Modify: `AGENTS.md` (rewrite for the current app)
- Test: `test_refine.py`

**Interfaces:**
- Produces: `run_cli(assistant, name: str, model: str, effort: str, system: str, prompt: str, schema: dict, track: Callable[[Popen], None], timeout: int = TIMEOUT) -> dict` in `refine_store.py`.
  - `name` is `'sol'` or `'opus'`. `track(proc)` is called once the process starts; the caller registers the process there and may raise `ValueError('Cancelled.')`.
  - On timeout it raises `ValueError(f'No answer within {timeout} s; try again or lower the effort.')`. With the default 300 that is exactly `TIMEOUT_MESSAGE`.

- [ ] **Step 1:** Add `test_run_cli_timeout_parameter` to `RefinerTests`, using `MODE=sleep`:
  - `refine_store.run_cli(self.assistant, 'opus', 'claude-opus-5-5', 'high', 'S', 'P', OUTPUT_SCHEMA, lambda p: None, timeout=1)` raises `ValueError`;
  - the error message contains `'within 1 s'`.
- [ ] **Step 2:** Run `.venv/bin/python -m unittest test_refine -k run_cli`. Expected: an AttributeError failure.
- [ ] **Step 3:** Move the body of `Refiner.call` into `run_cli`. `Refiner.call` becomes `build_prompt` plus `run_cli(...)` with a `track` that does the existing lock, `current()` check and `processes[...]` registration.
- [ ] **Step 4:** Run `.venv/bin/python -m unittest test_refine`. Expected: every existing test still passes, plus the new one.
- [ ] **Step 5:** Rewrite `AGENTS.md`:
  - **Functional surfaces:** the source/PDF editor, objectives, the Review pane (Refine sentence, Paragraph flow, Edit & polish, Review figure; it takes the PDF's place), Line edits, the PDF download, the ChatGPT MCP bridge, and multi-paper routing.
  - **Models:** AI runs (Sol through the Codex CLI, Opus through the `claude` CLI) are read-only and on demand. They produce proposals that only the author applies, through `Workspace.save`.
  - **Checks:** name the exact commands in this plan's Task 6.
  - **Write-ups:** they go in `notes/NNN-*.md`, registered in `notes/000-index.md`.
  - Keep every security and packaging rule.
- [ ] **Step 6:** Commit with the message `Refine: factor run_cli out of Refiner; AGENTS.md: describe the current app`.

### Task 2: Pure helpers in `line_edits.py`

**Files:**
- Create: `line_edits.py`
- Test: `test_line_edits.py`

**Interfaces:**
- Produces:
  - `prose_blocks(text: str) -> list[dict]` returns `{'sec': str, 'start': int, 'end': int, 'text': str}`. These are blank-line-separated paragraphs outside the skipped scope. `sec` is the latest `\subsection` title, else `\section`, else `''`. Offsets are in code points, `text == source[start:end]`, and heading, `\label` and `\begin{document}` lines are excluded.
  - `locate_span(text: str, orig: str) -> tuple[int, int] | None` gives the unique match of `orig` with whitespace runs matching `\s+`, and `None` for zero or more than one match. A match must not start or end inside a word.
  - `style_problems(latex: str) -> list[str]` returns `['colon']`, `['semicolon']`, both, or `[]`. Before checking it removes maths (`$…$`, `\(…\)`, `\[…\]`), the arguments of cite/ref/label/url/href commands, and `\;` and `\:`.
  - `paper_macros(sources: dict[str, str]) -> dict[str, str]` collects zero-argument `\newcommand`, `\renewcommand`, `\providecommand` (with or without braces around the name) and `\def\name{…}`. The key is the name without the backslash. A balanced-brace body is kept; a macro with `[n]` arguments is skipped.
  - `apply_spans(text: str, finals: dict[int, tuple[str, str]]) -> tuple[str, list[int], list[int]]` takes `finals` as `id → (orig, final)` and returns `(new_text, applied_ids, stale_ids)`. A span counts only if it occurs exactly once, using exact `str.count`. Spans that overlap an earlier applied span are stale. Replacement runs right to left. The id lists come back sorted.
  - `merge_items(per_model: dict[str, list[dict]]) -> list[dict]` takes per-model `{sec, orig, start, end, ref, note, warnings}` lists, in the order `sol` then `opus`. It returns items sorted by `start`, with ids from 1 and `options` as in the data shape. Equal spans join; overlapping spans keep the first.

- [ ] **Step 1:** Write `test_line_edits.py` with class `HelperTests`, holding these tests and assertions:
  - `test_prose_blocks_skip_scope`. The source has a preamble, `%` lines, a `figure` with a `\caption`, an `itemize`, a `\section{Intro}`, two prose paragraphs, and a `\subsection{Detail}` paragraph. Expect exactly 3 blocks, with `sec` values `['Intro', 'Intro', 'Detail']`, no block containing `caption`, `\item` or `%`, and `src[b['start']:b['end']] == b['text']` for every block.
  - `test_locate_span_tolerates_reflowed_whitespace`. The file contains `'We train\nthe model  quickly.'`; `locate_span(file, 'We train the model quickly.')` gives the span of that exact substring.
  - `test_locate_span_rejects_repeats_and_partial_words`. A sentence present twice gives `None`; `'rain the'` inside `'train the'` gives `None`.
  - `test_style_check_ignores_colons_in_keys_and_maths`. `r'See Fig.~\ref{fig:a} and \cite{a:b}, with $f:X\to Y$ and \url{http://x}.'` gives `[]`; `'Two parts: one.'` gives `['colon']`; `'One; two.'` gives `['semicolon']`.
  - `test_paper_macros`. `\newcommand{\guided}{guided search}` and `\newcommand\fast{\textbf{fast}}` give `{'guided': 'guided search', 'fast': r'\textbf{fast}'}`; `\newcommand{\f}[1]{#1}` is absent.
  - `test_apply_spans_multiline_and_one_pass`. Two spans, one of them over two lines, give both ids applied and the expected text.
  - `test_apply_skips_repeated_and_missing_spans`. A repeated span and a missing span give `stale == [2, 3]` and the text unchanged at those spans.
  - `test_merge_joins_equal_spans_and_drops_overlaps`. Sol and Opus on the same span give 1 item with 2 options; an Opus span overlapping a different Sol span is dropped; ids are `1..n` in file order.
- [ ] **Step 2:** Run `.venv/bin/python -m unittest test_line_edits`. Expected: ImportError.
- [ ] **Step 3:** Implement the six functions in `line_edits.py`, with the signatures above.
- [ ] **Step 4:** Run `.venv/bin/python -m unittest test_line_edits`. Expected: 8 tests OK.
- [ ] **Step 5:** Commit with the message `Line edits: prose extraction, span location, style check and apply helpers`.

### Task 3: `LineEdits` store and HTTP routes

**Files:**
- Modify: `line_edits.py` (add constants, prompt and class)
- Modify: `latex_server.py` (`handler`: construct `LineEdits(workspace, assistant)`; add the routes below)
- Modify: `scripts/package_clean.py`, only if its source allowlist lists Python modules by name (add `line_edits.py`)
- Test: `test_line_edits.py` (class `StoreTests`, reusing `test_refine.FAKE` with a `FAKE_ITEMS` env var holding JSON for `{"items": [...]}`)

**Interfaces:**
- Consumes: `run_cli` (Task 1), all of Task 2, `meaning_warnings`, `MODELS`, `EFFORTS` and `STRIP_ENV` from `refine_store`, and `Workspace.save` and `Workspace.file`.
- Produces:
  - **Constants:** `OUTPUT_SCHEMA = {items: [{sec, orig, ref, note}]}` (all strings, all required, `additionalProperties: false`), `TIMEOUT = 900`, `FILE_LIMIT = 150_000`, and `SYSTEM_PROMPT`, which states the style rules from Global Constraints verbatim plus "Copy orig exactly from the blocks. Return only sentences worth changing. Use the subsection title as sec, or a short topic name when there is none."
  - **Class `LineEdits(workspace, assistant)`:**
    - `session(path) -> dict` returns the session plus `'macros': paper_macros(workspace.sources())`, or `{}`.
    - `start({path, models, effort, mode})` takes `mode` as `'all'` or `'undecided'` and returns the session. If a run is already going for that path it raises `ValueError('Line edits are already running for this file.')`.
    - `cancel({path})`.
    - `decide({path, accepted: list[int], edits: dict[str, str], choices: dict[str, int]})` validates against existing, non-applied ids, with each edit at most 20,000 characters.
    - `submit({path})` returns `{'session': …, 'file': <save result or current file>, 'applied': [ids], 'stale': [ids]}`.
    - `discard({path})`.
  - **Storage:** `workspace.root / 'line-edits' / (sha256(path)[:16] + '.json')`, written atomically.
  - **Save message:** `f'Line edits: {len(applied)} sentences in {path}'`.
  - **Routes:**

    | Method | Route | Body or query | Calls |
    |---|---|---|---|
    | GET | `/latex-api/line-edits` | `?path=` | `session` |
    | POST | `/latex-api/line-edits/start` | as `start` | `start` |
    | POST | `/latex-api/line-edits/cancel` | `{path}` | `cancel` |
    | POST | `/latex-api/line-edits/decide` | as `decide` | `decide` |
    | POST | `/latex-api/line-edits/submit` | `{path}` | `submit` |
    | POST | `/latex-api/line-edits/discard` | `{path}` | `discard` |

- [ ] **Step 1:** Write `StoreTests`, with a temporary paper whose `main.tex` holds two prose paragraphs, a fake CLI and a patched account. Tests:
  - `test_generate_keeps_valid_items_and_counts_dropped`. Fake items: 1 valid, 1 with a colon, 1 whose `orig` is absent, 1 identical to its `orig`. Expect 1 item, `dropped == {'style': 1, 'unmatched': 2}`, and `status == 'complete'`.
  - `test_prompt_holds_blocks_and_rules`. The fake call's stdin contains each prose block and `'no colons and no semicolons'`, but no `figure` text. Expect `--output-schema` for codex and `--json-schema` for claude.
  - `test_both_models_merge_options`. Two items over the same span give one item with `len(options) == 2`.
  - `test_submit_applies_once_with_one_history_commit`. Accept 2 items, with an edit on one. After `submit`, the file text equals the expected text, `versions.history('main.tex')[0]['message'] == 'Line edits: 2 sentences in main.tex'`, the history grows by at most 2 entries (the `Before …` snapshot only when the tree was dirty), the items show `applied: True`, and the decisions are cleared.
  - `test_submit_skips_stale`. Edit the file after generation so one accepted span is gone. Expect `stale == [that id]`, the other item applied, and the stale item marked `stale: True` and no longer accepted.
  - `test_regenerate_only_undecided`. Accept item 1, then `start(mode='undecided')`. The fake stdin contains item 2's `orig` but not item 1's; item 2 comes back with `revised: True` and the same id; item 1 is unchanged.
  - `test_restart_marks_running_session_failed`. Write a session with `status: 'running'`, then construct a new `LineEdits`. Expect `failed` and `'Interrupted by server restart.'`.
  - `test_decide_validates`. An unknown id, an applied id and an edit of 20,001 characters each raise `ValueError`.
  - `test_http_routes`. POST without `X-Folio-Write` gives 403; GET on an unlisted path gives 400; `start` with `models: []` gives 409; GET for a path with no session gives `{}`.
- [ ] **Step 2:** Run `.venv/bin/python -m unittest test_line_edits`. Expected: the new tests fail.
- [ ] **Step 3:** Implement the class and routes. Run each model in a thread, as `Refiner` does. Store each model's validated items in `jobs[name]['items']`. When the last job ends, set `items` from `merge_items` (or, for `undecided`, splice the new options into the kept items by span) and set `status` to `complete`, or to `failed` if every job failed.
- [ ] **Step 4:** Run `.venv/bin/python -m unittest discover -p 'test_*.py'`. Expected: OK, including `test_package`.
- [ ] **Step 5:** Commit with the message `Line edits: per-file session store, generation runner and one-save submit`.

### Task 4: Frontend helpers

**Files:**
- Modify: `lib/refine.ts`. `renderTokens(src, opts?: {citeChip?: boolean; macros?: Record<string, string>})`.
  - With `citeChip`, a cite renders as `<span class="cite-chip">[N refs]</span>`, or `[1 ref]` for a single key. The token key stays `\cite{keys}`.
  - With `macros`, a bare macro in the table renders its body through `run`, to a depth of at most 4. Its key stays the macro name.
- Create: `lib/line-edits.ts`, with the types for the data shape above and:
  - `finalText(item, decisions): string`, which returns the edit if one exists, else the chosen option's `ref`;
  - `tally(items, decisions): {accepted: number; total: number; edited: number; applied: number}`, where `total` excludes applied items;
  - `tallyText(t): string`, using the copy from Global Constraints;
  - `groups(items): {sec: string; items: Item[]}[]`, consecutive runs by `sec`, with `''` shown as `Untitled`;
  - `acceptAll(items, decisions)` and `clearAll(decisions)`, which skip applied and stale items.
- Test: `lib/line-edits.test.ts` (run with `node --experimental-strip-types --test lib/refine.test.ts lib/line-edits.test.ts`)

- [ ] **Step 1:** Write the tests:
  - `renderTokens('a \\citep{x,y} b', {citeChip: true})` includes a token whose html contains `[2 refs]` and whose key is `\citep{x,y}`.
  - `renderTokens('\\guided works', {macros: {guided: 'guided search'}})` gives keys `['\\guided', 'works']`, with the first html containing `guided search`.
  - `tallyText` for 47 items with 19 accepted and 2 edited gives `'19 of 47 accepted, 2 edited'`.
  - `finalText` prefers the edit, then `choices[id]`.
  - `acceptAll` skips applied and stale items.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the tests and `npx tsc --noEmit`. Expected: pass, and exit 0.
- [ ] **Step 5:** Commit with the message `Line edits: cite chips, paper macros and tally helpers`.

### Task 5: The Line edits screen

**Files:**
- Create: `components/line-edits.tsx`
- Modify: `app/research.css` (screen styles; reuse the `del`/`ins` colours from `.refine-line`)

**Interfaces:**
- Consumes: Task 3 routes, Task 4 helpers, and `CHOICES`, `LABELS` and `MODELS_KEY` from `components/refine-panel.tsx`. The effort comes from localStorage `'folio-effort:' + currentProject()`, defaulting to `high`.
- Produces: `LineEditsScreen({path, files, onOpenFile, onSave, onSubmitted, onCompile}: {path: string; files: {path: string; label: string}[]; onOpenFile: (p: string) => Promise<boolean>; onSave: () => Promise<boolean>; onSubmitted: (path: string) => void; onCompile: () => void})`.

- [ ] **Step 1:** Build the screen as a `<section className="line-edits pane" aria-label="Line edits">`:
  - **Header:**
    - The file select, which calls `onOpenFile`.
    - One line of instructions: "Click a suggestion to accept it. Edit to change it. Submit applies every accepted sentence in one save."
    - The Sol/Opus/Both group.
    - **Generate** (no session), or **Regenerate undecided** plus **Start over** (session exists). Both call `onSave()` first.
    - **Cancel** while running.
    - **Accept all**, **Clear all**, and a **Show LaTeX source** toggle with `aria-pressed`.
  - **Groups:** an `<h3>` per group with the items under it. Each item has:
    - its number;
    - the original line, with removed words in `<del>`;
    - a `<button className="line-edit-box" aria-pressed={accepted}>`, with added words in `<ins>`, the label `Accepted` when on, and an inset green edge in CSS;
    - when there are two options, a Sol/Opus switch;
    - an Edit link that opens a textarea of the final LaTeX with **Done** and **Reset to suggestion**. Done with changed text sets the edit and accepts the item; Reset removes the edit;
    - its badges and meaning-guard warnings;
    - its note in muted text.
  - **States:** applied items render locked and dimmed. Show LaTeX source swaps the rendered lines for `<pre>` blocks of the raw `orig` and final text.
  - **Polling:** poll `line-edits?path=` every 1.5 s while `status === 'running'`.
  - **Decisions:** post them with a 400 ms debounce after each change.
  - **Sticky footer:** `tallyText`, the status line (running per model, the dropped counts as "{n} suggestions dropped for a colon or semicolon" and "{n} could not be matched to the file", and errors), and **Submit**. Submit is disabled with 0 accepted or while running. It calls `onSave()`, then `line-edits/submit`, then `onSubmitted(path)`, and shows "Applied {a}. Skipped {s} whose text changed: #ids." with a **Recompile** button that calls `onCompile`.
- [ ] **Step 2:** Run `npx tsc --noEmit`. Expected: exit 0.
- [ ] **Step 3:** Commit with the message `Line edits: full-screen review component`.

### Task 6: Toggle, mobile tab, docs and verification

**Files:**
- Modify: `app/page.tsx`, `app/globals.css`, `README.md`, `docs/share/README.md` (keep the two READMEs identical)

**Interfaces:**
- Consumes: `LineEditsScreen` (Task 5).
- Produces: `Prefs.lineEdits?: boolean`.

- [ ] **Step 1:** In `page.tsx`:
  - Add `lineEdits` state, restored from prefs, with `showLines(open)` writing the prefs.
  - Add a `<Button variant="outline" className="plan-toggle" aria-pressed={lineEdits}>` with `PenLine` and `<span>Line edits</span>` just before Publication objectives.
  - When on, the workbench gets class `lines-open` and renders `<LineEditsScreen>` beside the hidden workspace. Hide the workspace with `.lines-open>.latex-workspace{visibility:hidden;position:absolute;inset:0}`, so the editor and PDF keep their scroll positions.
  - `onSubmitted` calls `openFile(path)` when `path === state.current.path`.
  - `onCompile` is `compile`.
  - In `.mobile-tabs`, add a third button, `Line edits`. The PDF and Source buttons call `showLines(false)`. Find in PDF and objective solutions also close it.
- [ ] **Step 2:** In both READMEs, add a Line edits paragraph after Refine sentence covering on demand only, one save per submit, and Recompile being left to the author.
- [ ] **Step 3:** Run the headless check against a temp paper on ports 4438/4439 with the fake CLIs. It checks:
  - generation renders the items;
  - clicking accepts;
  - Edit, then Done, shows `Your edit`;
  - reload keeps the decisions;
  - an unsaved buffer typed in the editor before Submit is saved first;
  - Submit applies the items, the editor shows the new text, and the history gains one `Line edits:` commit;
  - a stale item is listed;
  - Recompile is offered but not run;
  - toggling off returns to the same file and scroll position;
  - the mobile tab works at 800 px;
  - there are no console errors.
- [ ] **Step 4:** Run all checks:

  | Check | Command | Expected |
  |---|---|---|
  | Python tests | `.venv/bin/python -m unittest discover -p 'test_*.py'` | OK |
  | Typecheck | `npx tsc --noEmit` | exit 0 |
  | Frontend tests | `node --experimental-strip-types --test lib/refine.test.ts lib/line-edits.test.ts` | pass |
  | Build | `npm run build` | "Build complete" |
  | Native check | `.venv/bin/python scripts/check_native.py` | PASS |

- [ ] **Step 5:** Commit with the message `Line edits: header toggle, mobile tab and docs`. Report that the real Sol and Opus runs are untested.
