# Design: "Refine sentence" in the Review tab, with Sol and Opus

Written 2026-11-02 from a brainstorming session with the author.
Status: Implemented 2026-11-02, see note 003. Calls marked *(my call)* were
made by Claude, not the author; everything else is what the author asked for.

## 1. Intent

The author reads the compiled PDF, finds a sentence that reads rough, and
wants a better version of exactly that sentence. A better version keeps the
technical meaning unchanged and makes the paragraph flow better. So the
model must see the whole paragraph, but change only the one sentence.

The author also wants to compare models. Asking GPT-6.1 Sol (through Codex)
and Claude Opus 5.5 about the same sentence, side by side, shows two
different refinements to choose between.

Success: select a sentence, press one button, and within a minute or so see
the old sentence and one or two rewrites, each rendered as it would read
(not as LaTeX source), one line each. Then apply one with a click, or ask
again with a note, or edit by hand.

## 2. Goals

1. **"Refine sentence" is the first task** in the Review tab's Task list,
   and the default.
2. **The sentence comes from the source editor selection.** The author
   selects it in CodeMirror. Clicking in the PDF is not part of this; SyncTeX
   resolves only to a line, and the PDF has no text layer.
3. **Paragraph context.** The prompt carries the paragraph that contains the
   selection, with the selected sentence marked. The model returns a
   replacement for the sentence only.
4. **Model toggle: Sol / Opus / Both.** It is a segmented control next to the
   Task select, shown only for this task. With Both, the two run
   concurrently and each result appears when its model finishes *(my call)*.
5. **Layout A, stacked (chosen by the author from mockups).** The old
   sentence is on top, then "Sol 6.1" and "Opus 5.5" beneath it, one line
   each when the pane is wide enough. Words that changed are highlighted:
   struck through on the old line, shaded on the new *(my call; the author
   saw it in the mockup and did not object)*. Each new line has an
   **Apply** button.
6. **Rendered, quick version (the author's choice).** Render in the pane,
   with no TeX compile. Inline maths renders properly. Citations show as
   their keys (`[smith2024]`). Unknown macros degrade gracefully (see §5.3).
7. **An instruction box above the results, for regenerating.** The author
   types how it should change ("tighter", "less passive") and submits. The
   selected models rewrite the *same original sentence* again with that
   note. The box is optional on the first run too.
8. **Only the latest round is kept on screen.** A regeneration replaces the
   previous lines, including clearing a model's line if that model was
   deselected for the new round *(my call)*. There is no history browser
   for earlier rounds.
9. **The pane can be dragged wider.** The left edge of the Paper workspace
   pane gets a drag handle, so a sentence can sit on one line. The width is
   remembered per paper with the existing `readPrefs`/`writePrefs` (key
   `folio-prefs:<project>`) *(my call; the author did not ask for
   persistence)*. The width applies to the whole pane, on every tab. The
   overlay mode under 1400 px stores its own width *(my call)*.

## 3. Non-goals

- Picking the sentence by clicking the PDF.
- Exact PDF-identical typesetting (real citation numbers, custom macro
  output).
- A history of earlier refinement rounds.
- Refining more than one sentence per request. Multi-sentence selections
  are allowed but treated as one "sentence" span.
- Any change to the other Review tasks, Chat, Figures, or References.

## 4. Anti-goals (would be a failure even if it "works")

- **Changing technical meaning:** numbers, claims, citations, labels, maths
  or units. The prompt must forbid it. The highlighting exists partly so
  the author can spot it.
- **Writing to the source without the author's click.** Results are
  proposals until Apply, like the existing Review flow. No auto-apply.
- **Losing or overwriting author text.** Apply must refuse if the source
  changed since the request (see §5.5). Saves keep going through the
  existing version check and Git snapshot.
- **Background AI work.** A model runs only when the author presses the
  button (AGENTS.md).
- **Breaking the existing Codex review tasks.** Their model stays whatever
  Codex defaults to; only Refine sentence pins models.

## 5. How it works

### 5.1 Models and how they are called

Both run as local CLI subprocesses under the author's own sign-in. There
are no API keys and no hosted proxy.

| | Sol | Opus |
|---|---|---|
| binary | `codex` (existing lookup in `assistant_store.py:25`) | `claude`, via `folio_config.executable('claude')` (`FOLIO_CLAUDE` env, `.folio/tool_paths.json`, then `PATH`) |
| model id | `gpt-6.1-sol` | `claude-opus-5-5` |
| auth | ChatGPT sign-in, as now (`forced_login_method="chatgpt"`; API-key env vars stripped) | Claude sign-in (OAuth/keychain). **Do not use `--bare`**: it ignores OAuth and needs `ANTHROPIC_API_KEY` |
| tools | Read-only sandbox, `-a never`. **Drop `--search`** for this task; the paragraph is in the prompt | `--tools ""` (no tools at all) |
| structured output | `--output-schema` file, as now | `--json-schema` with `--output-format json`; read `structured_output` from the result |
| persistence | new session per round | `--no-session-persistence` |
| effort | the existing effort select | the same select, mapped to `--effort` (`low/medium/high/xhigh`; `ultra` maps to `max`, Opus only) *(my call)* |

Model ids are settings, not constants. Defaults go in `folio.json` as
`"refine_models": {"sol": "gpt-6.1-sol", "opus": "claude-opus-5-5"}`
*(my call)*. Verified 2026-11-02: after `codex update` to 0.166.0,
`codex debug models` lists `gpt-6.1-sol`. The installed `claude` is 2.1.316.
**Not yet verified:** that either model accepts a real request with these
flags. The author approved (2026-11-02) one short live call per model, on
a made-up sentence, to confirm the model ids, the flags, and that the
`claude` isolation keeps OAuth. Tests themselves still mock both CLIs.

**Smoke results, 2026-11-02.** One call each, on a made-up sentence, from an
empty scratch directory, with effort `low`.

- **Sol.** `codex -m gpt-6.1-sol -a never --sandbox read-only -c
  forced_login_method="chatgpt" -C <dir> exec --skip-git-repo-check --json
  --output-schema <file> -o <file> -`. Exit 0 in 7.5 s, schema-valid output,
  about 19k input tokens (Codex's own system prompt). Codex does not echo the
  model in its events, but it accepted the id without error. **The rewrite
  dropped `\citep{smith2024}`**, which is exactly what §5.2a exists to flag.
- **Opus.** `claude -p --model claude-opus-5-5 --tools "" --output-format json
  --json-schema '<schema>' --no-session-persistence --effort low
  --setting-sources "" --system-prompt '<rules>'`. Exit 0 in 6 s, with
  `structured_output` present, `modelUsage` showing only `claude-opus-5-5`,
  and OAuth working under `--setting-sources ""`.
  - **Send the prompt on stdin**: with no stdin, the CLI waits 3 s and warns.
  - **Memory-file isolation, resolved 2026-11-02 without a model call.**
    The smoke call used about 4,400 input tokens for a prompt of about 150
    tokens, so the user's `~/.claude/CLAUDE.md` might have been loaded. Two
    sources were checked.
    - **Docs** (`code.claude.com/docs/en/memory` and `/env-vars`). They
      document `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1` as "prevent loading any
      CLAUDE.md memory files into context, including user, project, and
      auto memory files". They also document
      `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`. They do not say that
      `--setting-sources ""` skips the user `CLAUDE.md`. They only say that
      excluding `project` or `local` drops project rules and
      `CLAUDE.local.md`.
    - **CLI 2.1.316.** `claude --help` lists `--safe-mode` (all
      customisations off, auth unchanged). It also confirms that `--bare`
      never reads OAuth or the keychain. In the installed bundle, the
      user/managed memory loader returns early when
      `CLAUDE_CODE_DISABLE_CLAUDE_MDS` is set.

    The runner now sets both environment variables on the `claude` child,
    and keeps `--setting-sources ""` and an empty temporary `cwd`. Neither
    variable touches `HOME`, the keychain or OAuth. `--safe-mode` was not
    added, because the documented variables are narrower.

    **Residual, not verified.** With no live call, there is no measurement
    of how much the input token count drops. Some of the 4,400 tokens are
    probably Claude Code's own fixed overhead. The approved one-call smoke
    could confirm this and that OAuth still works with the two variables
    set.
  - Opus kept the citation and escaped the `%` (the test sentence had a
    bare `%`).

**Isolation of the `claude` call.** It should not pick up the author's
global hooks, skills, or CLAUDE.md, or the paper's own `CLAUDE.md`/
`AGENTS.md`. Run it with its working directory set to an empty temporary
directory, pass `--setting-sources ""` (or the narrowest value that still
keeps OAuth working), and give the instructions with `--system-prompt`.
The builder must confirm OAuth still works under those flags. If it does
not, use the narrowest isolation that does, and record it here.

Concurrency *(my call)*: refine rounds are separate from the Chat/Review
queue. A Chat or Review job running does not block Refine, and vice versa.
The one-running-job rule (`assistant_store.py:192`) stays for those tasks.
A round runs at most one job per selected model. Starting a new round
cancels any unfinished jobs from the previous one, and Cancel stops both.
Only the latest round is stored, as one JSON file per paper under
`reviews/refine-latest.json`, so a page reload still shows it. Refine uses
a 300 s timeout and the existing process-group kill.

### 5.2 Prompt and output contract

The frontend sends:

- `paragraph`: the source paragraph around the selection. That is the
  blank-line-delimited block of the current document containing the
  selection, also stopping at `\section`-level commands and
  `\begin{...}`/`\end{...}` of display environments *(my call)*.
- `sentence`: the selected source text, captured with its offsets at the
  moment Refine is pressed. Changing the editor selection afterwards does
  not clear the results; Apply uses the captured offsets *(my call)*.
  Selection rules *(my call)*: an empty selection disables the button.
  A partial sentence, or several sentences, is sent as is. A selection
  that crosses a blank line takes all the blocks it touches as the
  paragraph. Selections inside a comment or display maths are allowed, and
  the model is told what the span is.
- `instruction`: the box contents, possibly empty.
- `models`: `["sol"]`, `["opus"]` or both.
- `path` and the selection's start, end and paragraph start (code points),
  for Apply. *(Amended 2026-11-02: no document `version` is sent. The
  server never reads the file, and Apply uses the tolerant locate of §5.5
  instead of a version check.)* Leading and trailing whitespace is trimmed
  from the selection first, so a selection that ends on a newline or
  starts on a blank line still sits inside its paragraph.

Both models get the same system and user text. The user text contains the
paragraph, with the sentence marked by sentinel tokens. The rules:

- rewrite only the marked sentence, to read and flow better within the
  paragraph;
- keep its technical meaning, numbers, maths, citations (`\cite*` keys),
  `\ref`/`\cref` labels, and units exactly;
- return LaTeX source that is valid in place;
- follow the author's instruction if there is one.

Output schema: `{"sentence": string, "note": string}`. The server adds `warnings: string[]` from §5.2a. `note` is a short,
optional explanation, shown in small text under that model's line
*(my call)*.

### 5.2a Meaning guard (warn, Refine only)

The author decided that after each rewrite, the **server** compares the old
and new sentence source. It checks these multisets:

- citation keys, from every `\cite*` command, split on commas;
- `\ref`/`\cref`/`\Cref`/`\eqref`/`\autoref`/`\label` labels;
- numbers, as digit runs including decimals;
- inline maths spans, normalised by removing whitespace.

Anything missing or added becomes a warning in the result. For example:
"Dropped citation `smith2024`", "Number changed: `2` → `3`", "Maths changed".
The warning shows as a visible flag on that model's line. **Apply still
works.** This guard applies only to the Refine sentence task. The other
Review tasks are allowed to change citations, numbers and maths, and they
get no such check.

### 5.3 Rendering ("quick")

Add KaTeX (an exact, pinned npm version) *(my call; nothing is installed
now)*. A small converter turns the sentence source into HTML:

- `$...$` and `\(...\)` go to KaTeX inline, with `throwOnError: false`.
- `\emph`, `\textit`, `\textbf`, `\texttt` and `\textsc` become their HTML
  equivalents.
- `\cite`, `\citep`, `\citet` and friends become `[key1, key2]`.
- `\ref`, `\cref`, `\Cref`, `\eqref` and `\autoref` become `[label]`.
- `~` becomes a space; `\%`, `\&`, `\_` and similar become the literal
  character; ``` `` ``` and `''` become curly quotes; `--` and `---` become
  dashes.
- Any other `\macro{arg}` shows `arg`, and a bare `\macro` shows the macro
  name in muted monospace.

The diff runs on words of the *rendered text*. Highlight the changed spans
on the old line (struck) and on each new line (shaded).

### 5.4 Layout

- Inside the Review tab, when Task is Refine sentence, from top to bottom:
  1. the Task select;
  2. the Sol / Opus / Both toggle;
  3. a scope line: "Selected sentence · <file>", or "Select a sentence in
     the editor", with the button disabled;
  4. the instruction box;
  5. the **Refine** button (it reads **Regenerate** once a round exists);
  6. the results block: Old, then one line per model.
- Results lines use `white-space: nowrap` with horizontal overflow hidden
  behind an ellipsis, and the full text in a tooltip. When the pane is
  narrower than the sentence, lines wrap instead *(my call)*. A model that
  is still running shows a spinner; one that fails shows its error on that
  line.
- **Pane resize.** A 6–8 px handle on the left edge of `.research-pane`
  (CSS in `app/research.css`, now fixed at `width:390px`). The minimum
  width is 390 px. The maximum keeps at least 360 px for the editor and
  PDF combined. The overlay mode under 1400 px is resizable too, capped at
  the viewport less 24 px. The existing source/PDF splitter (`app/page.tsx`,
  drag handler near line 321) is the pattern to copy.
- Refine rounds do not add rows to the "Requests" list *(my call)*, which
  keeps it for the review-style tasks.

### 5.5 Apply

Apply replaces the original sentence with that model's sentence, and it
**tolerates edits elsewhere in the file** *(my call)*. The author may keep
writing while the models run, and autosave changes the file version on
every keystroke, so a whole-file version check would refuse almost every
time. Apply locates the sentence like this:

1. If the text at the stored offsets still equals the original sentence,
   replace it there.
2. Otherwise, find exact occurrences of the original sentence in the
   current document and use the one nearest the stored start offset.
3. If none remain (the author edited the sentence itself), refuse with a
   message and change nothing.

This replaces the existing `indexOf`-must-be-unique rule for this task
only. A repeated sentence is fine, because offsets disambiguate it. The
Refine button saves first, as `submit()` already does with `onSave`. Saving then follows the existing autosave, version check and Git
snapshot path. After Apply, the results block stays, with the applied line
marked *(my call)*. *(Amended 2026-11-02:)* once one line of a round is
applied, every Apply in that round is disabled ("One line per round. To use another, undo (⌘Z) and select the
sentence again"). The original sentence is gone from the file by then, so a
second Apply would fall to step 2 and could overwrite another occurrence.
The lock lives in the tab's `sessionStorage`, so it survives a reload but
not a new tab; there, a second Apply can still reach step 2 when an
identical copy of the original sentence exists elsewhere in the file.

## 6. Constraints (AGENTS.md and Folio conventions)

- Loopback only; origin checks and `X-Folio-Write` on the new POST
  endpoint(s).
- Read-only model runs that return proposals. No remote push, purchases or
  hosted model proxy.
- Keep the compact warm theme. The new controls reuse the existing
  `Button`, select, and research-pane styles.
- Tests use temporary papers and unused ports, and **mock both CLIs**. No
  live model calls in tests.
- Verification after building: unit and HTTP tests,
  `scripts/check_native.py`, `npm run typecheck`, and `npm run build`.
- New source files that ship go into `scripts/package_clean.py`'s
  allowlist.

## 7. Left to the builder

- Endpoint shape: extend `assistant/start` with `mode: "refine"`, or add a
  `refine/start`. Also how per-model results are polled.
- The exact paragraph-boundary heuristic beyond §5.2's rules.
- The word-diff algorithm.
- The converter's coverage beyond the list in §5.3.
- Where the effort mapping and model ids are read, as long as defaults live
  in `folio.json`.
