# Refine Sentence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a "Refine sentence" task, first in the Review tab. It sends the
sentence selected in the editor, with its paragraph, to GPT-6.1 Sol and/or Opus
5.5, then shows the old sentence and each rewrite rendered, one line each,
with meaning-change warnings and a tolerant Apply. The pane can be resized.

**Architecture:** A new `refine_store.py` (`Refiner`) runs one CLI subprocess
per selected model, apart from the Chat/Review queue. It keeps the latest round
in `reviews/refine-latest.json` and runs the meaning guard on each result. Three
routes go in `latex_server.py`. On the frontend, the pure logic (paragraph,
render tokens, diff, locate) lives in `lib/refine.ts` and is tested with
`node --test`. The UI is a new `components/refine-panel.tsx`, mounted by
`AssistantPane`. The resize handle and per-paper width live in `app/page.tsx`.

**Tech Stack:** Python 3 stdlib (`subprocess`, `threading`, `unittest`);
React 19 / vinext; KaTeX `0.19.0`; Node 24 type stripping for the TS unit tests.

**Spec:** `notes/002-refine-sentence.md` (read it alongside this plan).

## Global Constraints

- Model ids: `gpt-6.1-sol` (Codex) and `claude-opus-5-5` (Claude CLI).
  Defaults go in `folio.json` as
  `"refine_models": {"sol": "gpt-6.1-sol", "opus": "claude-opus-5-5"}`.
  Read them with `CONFIG.get('refine_models', {...same defaults...})`.
- Effort values are `low|medium|high|xhigh|ultra`, as in the existing select.
  Codex gets the value as is. For Claude, `ultra` becomes `max`; the others
  pass through.
- Refine timeout is **300 s**. Kill with the existing process group
  (`start_new_session=True`, `os.killpg(pid, SIGTERM)`).
- **No `--search`** for Sol. **No `--bare`** for Claude. The Claude prompt
  goes on **stdin**.
- Strip `OPENAI_API_KEY`, `CODEX_API_KEY` and `ANTHROPIC_API_KEY` from the
  child env *(my call: the sign-in is the only auth; an API key in the shell
  must not silently bill the author)*.
- The guard runs only for Refine. The other Review tasks are unchanged.
- No auto-apply. Apply happens only on the author's click.
- New POST routes need `X-Folio-Write: 1` and an allowed `Origin`. The
  existing `do_POST` gate already does this, so place the routes inside it.
- Tests mock both CLIs with fake executables (`FOLIO_CODEX`, `FOLIO_CLAUDE`).
  Tests make **no live model calls**. Use temporary papers only.
- Pane minimum width is 390 px. Editor plus PDF keep at least 360 px. In
  overlay mode (`max-width:1400px`), the cap is the viewport less 24 px.
- Prefs keys go in the existing `folio-prefs:<project>` object:
  `paneWidth` (docked) and `paneOverlayWidth` (overlay).
- Ship list: add `refine_store.py` to `scripts/package_clean.py`'s allowlist
  (line 14). `lib/`, `components/` and `app/` are already shipped as folders.
  Check this in the archive.
- Final verification:
  - `.venv/bin/python -m unittest test_package test_paper_projects test_assistant test_connector test_latex_server test_objectives test_objectives_http test_refine`
  - `node --test lib/refine.test.ts`
  - `.venv/bin/python scripts/check_native.py`
  - `npm run typecheck`
  - `npm run build`

## Review Focus

1. **A model CLI is missing, or signed out** (the `claude` binary is not
   found, or Codex is in API-key mode). That model's line shows a readable
   error. The other model still runs. Pinned in Task 2
   (`test_missing_binary_fails_only_that_model`).
2. **A new round starts while the old one is running.** Old processes are
   killed, and their late output must not overwrite the new round's file.
   Pinned in Task 2 (`test_stale_round_result_is_discarded`).
3. **The model returns `sentence` containing the sentinel markers, or an
   empty string.** The server treats it as a failure for that model rather
   than offering an Apply that would insert junk. Pinned in Task 2
   (`test_empty_or_marked_output_is_rejected`).
4. **The selection spans a `%` comment or an unclosed `$`.** Rendering must
   not throw. The line shows best-effort text. Pinned in Task 3
   (`renderTokens survives unbalanced math and comments`).
5. **The file is switched before Apply.** Apply on a result for `a.tex` while
   `b.tex` is open refuses, with "Open a.tex before applying". Pinned in
   Task 4 (step 4, the `onApply` guard).

---

### Task 1: Meaning guard and prompt builder

**Files:**
- Create: `refine_store.py` (module-level functions only in this task)
- Create: `test_refine.py`
- Modify: `folio.json` (add `refine_models`)

**Interfaces:**
- Produces:
  - `meaning_warnings(old: str, new: str) -> list[str]`
  - `build_prompt(paragraph: str, offset: int, sentence: str, instruction: str) -> str`.
    `offset` is the sentence's start within `paragraph`.
  - `SYSTEM_PROMPT: str`
  - `OUTPUT_SCHEMA: dict` = `{"type":"object","properties":{"sentence":{"type":"string"},"note":{"type":"string"}},"required":["sentence","note"],"additionalProperties":false}`
  - `MARK_OPEN = '<<<SENTENCE>>>'`, `MARK_CLOSE = '<<<END SENTENCE>>>'`

- [ ] **Step 1: Write the failing tests** in `test_refine.py`, class `GuardTests`:

```python
def test_identical_has_no_warnings(self):
    s = r'Trained on $N=10^4$ samples \citep{smith2024}, error is 2\% (Fig.~\ref{fig:a}).'
    self.assertEqual(meaning_warnings(s, s), [])
def test_dropped_citation(self):
    self.assertIn('Dropped citation `smith2024`', meaning_warnings(r'x \citep{smith2024,lee}', r'x \citep{lee}'))
def test_added_citation(self):
    self.assertIn('Added citation `new`', meaning_warnings(r'x \cite{a}', r'x \cite{a,new}'))
def test_number_changed(self):
    self.assertIn('Number changed: `2` → `3`', meaning_warnings('an error of 2 percent', 'an error of 3 percent'))
def test_label_dropped(self):
    self.assertIn('Dropped reference `eq:1`', meaning_warnings(r'see \eqref{eq:1}', 'see above'))
def test_math_whitespace_is_ignored_but_change_is_not(self):
    self.assertEqual(meaning_warnings('$a + b$', '$a+b$'), [])
    self.assertIn('Maths changed', meaning_warnings('$a+b$', '$a-b$'))
def test_reordered_citations_are_fine(self):
    self.assertEqual(meaning_warnings(r'\cite{a,b} x', r'x \cite{b, a}'), [])
def test_prompt_marks_sentence_once(self):
    p = build_prompt('One. Two here. Three.', 5, 'Two here.', 'tighter')
    self.assertIn('One. <<<SENTENCE>>>Two here.<<<END SENTENCE>>> Three.', p)
    self.assertIn('tighter', p)
```

- [ ] **Step 2: Run them to see them fail.** `.venv/bin/python -m unittest test_refine -v`. Expected: `ImportError` / `NameError`.

- [ ] **Step 3: Implement it.**
  - Extract multisets with `collections.Counter`:
    - cite keys: `\\[a-zA-Z]*cite[a-zA-Z]*\*?(\[[^\]]*\])*\{([^}]*)\}`, split on `,` and strip;
    - labels: `\\(ref|cref|Cref|eqref|autoref|label)\{([^}]*)\}`;
    - numbers: `\d+(?:\.\d+)?`, run on the text with math spans removed;
    - math: `\$[^$]+\$` and `\\\((.+?)\\\)`, whitespace removed.
  - Messages:
    - `Dropped citation \`k\``, `Added citation \`k\``;
    - `Dropped reference \`l\``, `Added reference \`l\``;
    - `Number changed: \`a\` → \`b\`` when exactly one number is removed and one added; otherwise `Dropped number \`a\`` / `Added number \`b\``;
    - `Maths changed` (once).
  - `build_prompt`: assert `paragraph[offset:offset+len(sentence)] == sentence`. Insert the markers there. Add the instruction (or "none") under a heading.
  - `SYSTEM_PROMPT` states the four rules from spec §5.2. It also says to return `sentence` without the markers, and `note` as at most one short sentence.
  - Add `refine_models` to `folio.json`.

- [ ] **Step 4: Run the tests to see them pass.** Same command. Expected: `OK`.

- [ ] **Step 5: Commit.** `git add refine_store.py test_refine.py folio.json && git commit -m "Refine: meaning guard and prompt builder"`

---

### Task 2: Refiner runner, routes and Claude isolation

**Files:**
- Modify: `refine_store.py` (add `class Refiner`)
- Modify: `latex_server.py`:
  - construct `Refiner(workspace, assistant)` next to `assistant = Assistant(workspace)` (line ~449);
  - add a GET route near line 482;
  - add POST routes near line 535.
- Modify: `scripts/package_clean.py:14` (allowlist)
- Modify: `test_refine.py`, `test_package.py` (expect `refine_store.py` in the archive)
- Modify: `notes/002-refine-sentence.md` §5.1 (record the isolation finding)

**Interfaces:**
- Consumes: Task 1's functions; `Assistant.codex`; `Assistant.account()`; `Assistant.directory`; `folio_config.executable('claude')`; `workspace.path(name)`.
- Produces:
  - `Refiner.start(data: dict) -> dict` (the round)
  - `Refiner.cancel() -> {'ok': bool}`
  - `Refiner.latest() -> dict` (the round, or `{}`)
  - `Refiner.run_model(round_id: str, name: str) -> None` (synchronous; `start` calls it in one thread per model)
  - HTTP:
    - `POST /latex-api/refine/start`
    - `POST /latex-api/refine/cancel`
    - `GET /latex-api/refine/latest`
  - Request body for start: `{path, paragraph, paragraph_start, sentence, start, end, instruction, models, effort}`.
    - `start` and `end` are file offsets.
    - `paragraph_start` is the file offset of `paragraph[0]`.
  - Round shape:

```json
{"id": "hex", "created": 0.0, "path": "main.tex", "sentence": "...", "start": 0, "end": 0,
 "instruction": "", "effort": "high",
 "results": {"sol": {"status": "running|complete|failed|cancelled", "model": "gpt-6.1-sol",
                     "sentence": "", "note": "", "warnings": [], "error": ""}}}
```

  `results` holds only the selected models. Unselected models are absent, which is how "clear a deselected model's line" (spec goal 8) falls out.

- [ ] **Step 1: Write the failing tests** in `test_refine.py`, class `RefinerTests`.
  - **Fixtures.** Use the temp-paper `setUp` from `test_assistant.py`. Fake CLIs are small Python scripts in the temp dir, pointed to by `FOLIO_CODEX`/`FOLIO_CLAUDE` through `patch.dict(os.environ)`. Each fake:
    - appends `json.dumps(sys.argv[1:])`, plus its stdin and cwd, to `calls.jsonl`;
    - then behaves per a `MODE` env var: `ok`, `fail`, `sleep`, `empty`, `marked`.
  - **Fake Codex.** Writes `{"sentence": ..., "note": ...}` to the path after `-o`.
  - **Fake Claude.** Prints `{"type":"result","is_error":false,"structured_output":{...}}`.
  - **Patch** `Assistant.account` to connected.

```python
def test_start_validates_inputs(self):            # empty sentence, models=[] or ['gpt'], bad effort,
                                                  # paragraph[start-ps:end-ps] != sentence, '../x.tex' → ValueError
def test_codex_command_flags(self):               # argv has '-m','gpt-6.1-sol','-a','never','--sandbox','read-only',
                                                  # 'forced_login_method="chatgpt"','exec','--skip-git-repo-check','--output-schema';
                                                  # '--search' not in argv; stdin contains '<<<SENTENCE>>>'
def test_claude_command_flags_and_isolation(self):# argv has '-p','--model','claude-opus-5-5','--tools','','--output-format','json',
                                                  # '--json-schema','--no-session-persistence','--setting-sources','','--system-prompt';
                                                  # '--bare' not in argv; cwd is not the paper dir and is empty; prompt arrived on stdin;
                                                  # ANTHROPIC_API_KEY absent from child env
def test_effort_ultra_maps_to_max_for_claude_only(self)
def test_results_carry_guard_warnings(self):      # fake returns sentence without the \citep → warnings contains 'Dropped citation `smith2024`'
def test_latest_round_persists_and_reloads(self): # new Refiner(...) on same workspace returns same latest(); a 'running' entry left
                                                  # by a crash reloads as 'failed' with 'Interrupted by server restart.'
def test_new_round_replaces_and_cancels_old(self):# MODE=sleep, start round A, start round B → A's process killed, latest().id == B
def test_stale_round_result_is_discarded(self):   # run_model(A.id, 'sol') finishing after B started leaves latest() == B unchanged
def test_missing_binary_fails_only_that_model(self): # FOLIO_CLAUDE='/nonexistent' → opus 'failed' with error mentioning claude; sol 'complete'
def test_empty_or_marked_output_is_rejected(self):# MODE=empty and MODE=marked → status 'failed'
def test_timeout_kills_and_fails(self):           # patch refine_store.TIMEOUT = 1, MODE=sleep → 'failed', error mentions 300 s limit text
def test_refine_does_not_block_review_queue(self):# a running review job in assistant.jobs() does not make Refiner.start raise
def test_http_routes(self):                       # on a free port via latex_server.handler(ws): POST without X-Folio-Write → 403;
                                                  # GET refine/latest → {} before any round
```

  In `test_package.py`, assert that `refine_store.py` is in the built archive.

- [ ] **Step 2: Run them to see them fail.** `.venv/bin/python -m unittest test_refine test_package -v`. Expected: the new tests fail.

- [ ] **Step 3: Implement `Refiner`.**
  - **Locking.** Use one `threading.RLock`. `self.round` is the in-memory latest round. `self.processes` is `{name: Popen}`.
  - **Storage.** Write `reviews/refine-latest.json` atomically (tmp + `replace`).
  - **Starting a round.**
    1. Validate.
    2. Call `cancel()`.
    3. Write the new round.
    4. Spawn one daemon thread per model, running `run_model`.
  - **`run_model` steps.**
    1. Build the command per the Global Constraints and spec §5.1.
    2. Run with `cwd`/`-C` set to a fresh `tempfile.TemporaryDirectory()`, and with `start_new_session=True`.
    3. Call `communicate(prompt, timeout=TIMEOUT)` with `TIMEOUT = 300`.
    4. Parse the output, validate it, and call `meaning_warnings`.
    5. Under the lock, write the result **only if `self.round['id'] == round_id`**.
  - **Codex sign-in.** Codex requires `assistant.account()['connected']`. Otherwise the sol entry fails with the existing message.
  - **Claude binary.** Find it with `executable('claude')`. Note that the user's shell wraps `claude` in a function, but `subprocess` uses the real binary on `PATH`. When none is found, fail with `"Claude CLI not found. Set FOLIO_CLAUDE or .folio/tool_paths.json."`.
  - **Failure messages.** On timeout: `"No answer within 300 s; try again or lower the effort."`. On a non-zero exit: the stderr tail, at most 600 chars.
  - **Request limits.** Sentence 1–4,000 chars, paragraph at most 20,000, instruction at most 2,000.

- [ ] **Step 4: Resolve Claude CLAUDE.md isolation without a model call** (spec §5.1, "Open").
  - Check `command claude --help`, and the Claude Code docs (a `claude-code-guide` agent may do the lookup), for what `--setting-sources ""` does and doesn't suppress, and for any flag or env var that disables memory files (user `~/.claude/CLAUDE.md`, and the cwd's ancestors).
  - If a documented switch exists that leaves OAuth alone (that is, it does not alter `HOME` or the keychain), add it to the command and to `test_claude_command_flags_and_isolation`.
  - Record the finding, and any residual, as a dated bullet in note 002 §5.1, replacing the "Open" bullet.
  - **Do not** run a live model call to check. The author may approve one later.

- [ ] **Step 5: Add the routes and the allowlist entry.**
  - GET `refine/latest` returns `refiner.latest()`.
  - POST `refine/start` returns `refiner.start(body)`.
  - POST `refine/cancel` returns `refiner.cancel()`.
  - Add `refine_store.py` to `scripts/package_clean.py`.

- [ ] **Step 6: Run the tests to see them pass.** `.venv/bin/python -m unittest test_refine test_assistant test_latex_server test_package -v`. Expected: `OK`.

- [ ] **Step 7: Commit.** `git add refine_store.py latex_server.py scripts/package_clean.py test_refine.py test_package.py notes/002-refine-sentence.md && git commit -m "Refine: per-model runner for Sol and Opus with routes"`

---

### Task 3: Frontend pure logic (`lib/refine.ts`) and KaTeX

**Files:**
- Create: `lib/refine.ts`, `lib/refine.test.ts`
- Modify: `package.json` / `package-lock.json` (`npm install --save-exact katex@0.19.0`; 0.19.1 is under two weeks old), `tsconfig.json` (add `"allowImportingTsExtensions": true`, which is valid because `noEmit` is on), `THIRD_PARTY.md` (KaTeX, MIT)

**Interfaces:**
- Produces:
  - `paragraphAround(doc: string, from: number, to: number): {text: string; start: number}`
  - `type Token = {key: string; html: string; space: boolean}`. `key` is the comparison text. `space` means whitespace precedes the token.
  - `renderTokens(src: string): Token[]`
  - `diffTokens(a: Token[], b: Token[]): [boolean[], boolean[]]` (changed flags)
  - `locateSentence(doc: string, sentence: string, start: number): number | null`
- Constraint: use erasable TS syntax only (no `enum`, no parameter properties), so that Node 24 can strip the types. Import as `./refine.ts`.

- [ ] **Step 1: Write the failing tests** with `node:test` and `node:assert/strict`:

```ts
test('paragraph stops at blank lines', () => {
  const doc = 'A.\n\nB one. B two.\n\nC.'; const i = doc.indexOf('B two');
  assert.deepEqual(paragraphAround(doc, i, i + 6), {text: 'B one. B two.', start: 4});
});
test('paragraph stops at \\section and display environments', () => {
  const doc = '\\section{X}\nAlpha beta.\n\\begin{equation}\nx\n\\end{equation}\nGamma.';
  assert.equal(paragraphAround(doc, doc.indexOf('beta'), doc.indexOf('beta') + 4).text, 'Alpha beta.');
});
test('selection across a blank line takes both blocks', () => {
  const doc = 'One.\n\nTwo.'; assert.equal(paragraphAround(doc, 0, doc.length).text, 'One.\n\nTwo.');
});
test('renderTokens: cite, ref, emph, escapes, dashes, unknown macro', () => {
  const keys = renderTokens('See~\\citep{a,b} and \\cref{fig:x}, \\emph{very} 2\\% -- \\foo{bar} \\baz.').map(t => t.key);
  assert.deepEqual(keys, ['See', '[a, b]', 'and', '[fig:x],', 'very', '2%', '–', 'bar', '\\baz.']);
});
test('math is one token rendered by KaTeX', () => {
  const [t] = renderTokens('$N = 10^4$'); assert.equal(t.key, '$N=10^4$'); assert.match(t.html, /katex/);
});
test('renderTokens survives unbalanced math and comments', () => {
  assert.doesNotThrow(() => renderTokens('half $x + 1 % trailing comment'));
});
test('diffTokens flags only changed words', () => {
  const [a, b] = diffTokens(renderTokens('it is good enough here'), renderTokens('it is sufficient here'));
  assert.deepEqual(a, [false, false, true, true, false]); assert.deepEqual(b, [false, false, true, false]);
});
test('locateSentence: offsets, then nearest occurrence, else null', () => {
  assert.equal(locateSentence('xx S. yy', 'S.', 3), 3);
  assert.equal(locateSentence('S. mid S. end', 'S.', 6), 7);
  assert.equal(locateSentence('nothing', 'S.', 0), null);
});
```

- [ ] **Step 2: Run them to see them fail.** `node --test lib/refine.test.ts`. Expected: a module-not-found failure.

- [ ] **Step 3: Implement `lib/refine.ts`.**
  - **Paragraphs.** Scan outward from `from`/`to` for `\n\s*\n`, a line starting with `\(sub)*section`/`\chapter`/`\paragraph`, or `\begin{`/`\end{` lines. Trim the result, and adjust `start`.
  - **Tokens.**
    - Math spans (`$…$`, `\(…\)`) are atomic tokens: KaTeX `renderToString(…, {throwOnError: false})`, with `key` = source with whitespace removed.
    - An unclosed `$` renders as escaped literal text.
    - `%…` to end of line is dropped.
    - Every other word becomes HTML per spec §5.3. `key` is its plain text, and HTML is escaped.
  - **Diff.** Run a token-level LCS on `key`.
  - **Locating the sentence.** Check `doc.slice(start, start + sentence.length) === sentence`, else find the nearest `indexOf` occurrence by `Math.abs(i - start)`, else `null`.
  - **Remaining dependencies.** Add KaTeX's CSS import in Task 4. Add the `THIRD_PARTY.md` entry here.

- [ ] **Step 4: Run the tests to see them pass.** `node --test lib/refine.test.ts`, then `npm run typecheck`. Expected: all pass, and tsc exits 0.

- [ ] **Step 5: Commit.** `git add lib/refine.ts lib/refine.test.ts package.json package-lock.json tsconfig.json THIRD_PARTY.md && git commit -m "Refine: paragraph, rendering, diff and locate helpers with KaTeX"`

---

### Task 4: Refine panel in the Review tab

**Files:**
- Create: `components/refine-panel.tsx`
- Modify: `components/assistant-pane.tsx`:
  - the Task select at line 54: add `<option value="refine">Refine sentence</option>` first;
  - the `mode` default at line 33 becomes `'refine'`;
  - when `mode==='refine'`, render `<RefinePanel …/>` in place of the instruction/submit/Requests block.
- Modify: `app/page.tsx:373-375`: pass `onApplyRefine` into `AssistantPane`.
- Modify: `app/research.css` (append the `.refine-*` rules)

**Interfaces:**
- Consumes: Task 2's routes and round shape; Task 3's helpers; the existing `api()` from `assistant-pane.tsx` (export it); `Selection = {from:number;to:number;text:string}`.
- Produces:
  - `RefinePanel({path, document, selection, effort, onSave, onApply})`, where `onApply: (round: Round, model: string) => void` throws an `Error` with a user-facing message on refusal.
  - `page.tsx` implements `onApply`. It refuses if `recovery || switching`. It refuses with `'Open ' + round.path + ' before applying this edit.'` if the path differs. It calls `locateSentence(state.current.content, round.sentence, round.start)`; on `null` it throws `'The sentence changed since the request; edit it by hand or refine again.'`. It then replaces that span through the same editor-replace path that `onInsert` uses, so that autosave, the version check and the Git snapshot apply.

- [ ] **Step 1: Build the component.** Order and copy follow spec §5.4:
  1. A Sol/Opus/Both segmented control (three `Button`s with `aria-pressed`). Remember the choice in `localStorage` key `folio-refine-models:<project>`; the default is Both.
  2. A scope line: `Selected sentence · ${path}` or `Select a sentence in the editor`.
  3. A textarea with the placeholder `How should it change? (optional)`.
  4. A **Refine** or **Regenerate** button. It is disabled when the selection is empty or a model is running.
  5. **Cancel** while running.
  6. The results block, Old first and then `Sol 6.1` and `Opus 5.5`:
     - each line is `<div className="refine-line" title={plain}>` of tokens, wrapping changed ones in `<del>`/`<ins>`;
     - running shows `LoaderCircle`; failed shows `.research-error`;
     - warnings show as a `.refine-warning` list under the line;
     - `note` shows in `<small>`;
     - **Apply** sits beside each completed line, and the applied line gets `.applied`.

  How the parts behave:
  - **On press:**
    1. `await onSave()`.
    2. Capture `{from,to,text}` and `paragraphAround`.
    3. POST `refine/start`.
  - **Regenerate** reuses the captured original from the current round (spec goal 7: the *same original sentence*), not the live selection.
  - **Polling.** Poll `refine/latest` every 1500 ms while any result is `running`. Load it once on mount.
  - **Imports.** Import `katex/dist/katex.min.css` here.
- [ ] **Step 2: Add the CSS.**
  - `.refine-line{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-family:Georgia,serif;font-size:.8rem}`;
  - a `.refine-wrap` modifier, `white-space:normal;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical`. Add it when a `ResizeObserver` sees `scrollWidth > clientWidth`, so a line that fits stays on one line, a narrower pane wraps (spec §5.4), and only very long selections are cut with an ellipsis after 3 lines. The `title` tooltip keeps the full text.
  - `del{background:#f6d9d3}`, `ins{background:#d6ead9;text-decoration:none}`, with dark-theme variants from the existing tokens.
- [ ] **Step 3: Check that it builds.** `npm run typecheck && npm run build`. Expected: both exit 0.
- [ ] **Step 4: Manual check with a mocked backend only.**
  1. Start a temp paper on an unused port, with `FOLIO_CODEX`/`FOLIO_CLAUDE` pointed at the Task 2 fake scripts (`MODE=ok`). This is not a real AI review (AGENTS.md).
  2. Select a sentence and press Refine. Both lines render, with KaTeX maths and the diff highlights.
  3. Apply one. The source updates, and the line is marked applied.
  4. Switch the file and Apply the other. The refusal message appears (Review Focus 5).
  5. Edit the sentence and Apply. The refusal message appears.
  - Never touch the author's live server on 4338/4339.
- [ ] **Step 5: Commit.** `git add components/refine-panel.tsx components/assistant-pane.tsx app/page.tsx app/research.css && git commit -m "Refine: Review tab panel with model toggle, rendered diff and tolerant Apply"`

---

### Task 5: Resizable pane with per-paper width

**Files:**
- Modify: `app/page.tsx`:
  - the `Prefs` type: add `paneWidth?: number; paneOverlayWidth?: number`;
  - state: the width;
  - the handler: copy the splitter pattern near line 321;
  - the `AssistantPane` mount: pass `width` and `onResizeStart`.
- Modify: `components/assistant-pane.tsx:47` (the `<aside>` gets `style={{width}}` and a first child `<div className="research-resize" role="separator" aria-orientation="vertical" aria-label="Resize assistant pane" onPointerDown={onResizeStart}/>`)
- Modify: `app/research.css`:
  - `.research-pane{position:relative}` (docked);
  - `.research-resize{position:absolute;left:0;top:0;bottom:0;width:7px;cursor:col-resize}`, with a hover tint;
  - the overlay `width:min(400px,…)` rule must no longer override the inline width. Drop `width` from the media rule and clamp in JS.

**Interfaces:**
- Consumes: `readPrefs()`/`writePrefs()` (`app/page.tsx:38-39`).
- Produces: `clampPaneWidth(px: number, available: number, overlay: boolean): number`, exported from `lib/refine.ts` so it is unit-testable.
  - Docked: `max(390, min(px, available - 360))`.
  - Overlay: `max(390, min(px, available - 24))`.
  - When `available` is too small for the minimum, return `min(390, available - 24)`.

- [ ] **Step 1: Write the failing test** in `lib/refine.test.ts`:

```ts
test('clampPaneWidth keeps 390 min and 360 for editor+PDF', () => {
  assert.equal(clampPaneWidth(200, 1600, false), 390);
  assert.equal(clampPaneWidth(1500, 1600, false), 1240);
  assert.equal(clampPaneWidth(1500, 1200, true), 1176);
});
```

- [ ] **Step 2: Run it to see it fail.** `node --test lib/refine.test.ts`. Expected: `clampPaneWidth` is not exported.
- [ ] **Step 3: Implement it.**
  1. Add `clampPaneWidth`.
  2. Handle the drag: on pointer down, track `pointermove` on `window`; width = `window.innerWidth - event.clientX - 12` (12 is the right margin), clamped.
  3. On pointer up, save `paneWidth` or `paneOverlayWidth` (overlay mode = `matchMedia('(max-width:1400px)').matches`).
  4. On load and on `resize`, re-clamp the stored width.
  5. Default to 390 (docked) and 400 (overlay) when nothing is stored.
- [ ] **Step 4: Run the checks.**
  - `node --test lib/refine.test.ts && npm run typecheck && npm run build`. Expected: all pass.
  - Manual check on the temp server: drag wider, reload, and the width is restored for that paper only. Switch to another paper and it keeps its own width.
- [ ] **Step 5: Commit.** `git add app/page.tsx components/assistant-pane.tsx app/research.css lib/refine.ts lib/refine.test.ts && git commit -m "Folio: drag-resizable assistant pane, width remembered per paper"`

---

### Task 6: Docs and full verification

**Files:**
- Modify: `README.md`, and `docs/share/README.md` (a paragraph on Refine sentence: what it sends, to which models, the guard, and that the `claude` CLI must be signed in)
- Modify: `VERIFICATION.md` (add `node --test lib/refine.test.ts` to the checklist, if it lists commands)
- Modify: `notes/002-refine-sentence.md` (status line: "Implemented <date>, see note 003")

- [ ] **Step 1: Update the docs** with the facts above. No new claims beyond what was built.
- [ ] **Step 2: Run every check in the Global Constraints "Final verification" list.** Expected: all pass. Paste the summary lines in the hand-off.
- [ ] **Step 3: Build the package and inspect it.** Run `.venv/bin/python scripts/package_clean.py`, then list the archive. `refine_store.py` must be present. There must be no `reviews/refine-latest.json`, no `.folio` and no `.superpowers`.
- [ ] **Step 4: Commit.** `git add README.md docs/share/README.md VERIFICATION.md notes/002-refine-sentence.md && git commit -m "Docs: Refine sentence"`

**Untested account workflows to report at hand-off:** real Sol and Opus calls
through the UI. The 2026-11-02 smoke calls covered the CLI flags only. Also
report the `claude` sign-in-expired path.
