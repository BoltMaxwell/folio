# Handoff: "Line edits" review mode, a whole-section screen behind one button

Written 2026-11-06 from a working session on the surrogate-skill paper.
Status: proposed, not started. Calls marked *(my call)* were made by Claude,
not the author. Everything else is what the author asked for or approved by
using it.

## 1. Where this comes from

The author asked Claude to "go through the methodology and beautify any
atrocious or choppy sentences". They wanted to see each original sentence next
to its refinement, click the ones they liked, and submit. Claude built that as
a claude.ai artifact page outside Folio, and the author has used it on two
sections:

- Methodology: 40 sentences over two rounds, 38 applied.
- Introduction: 47 sentences, 19 applied so far. The undecided ones will be
  regenerated later.

After the second round the author said: "I like this workflow and app … I want
to see it implemented as a button I can switch to flip to this screen."

So this note specifies the same workflow inside Folio, as a full screen the
author toggles to and from the editor.

The working prototype is the artifact
`https://claude.ai/artifact/BXNRjQD7M34St2Ur9vfQqN` (the methodology review).
It is private to the author's account. Read it for the exact look. The
scratchpad sources that generated it are gone.

## 2. How it differs from Refine sentence (notes 002 and 003)

| | Refine sentence (002) | Line edits (this note) |
|---|---|---|
| Unit | one selected sentence | every sentence in a section (`.tex` file) |
| Trigger | select in CodeMirror, press Refine | press the Line edits button, pick a file |
| Output | one or two rewrites, apply one | a list, accept many, then submit once |
| Where | Review tab inside the right pane | its own full screen replacing editor and PDF |

Reuse 002's pieces where they fit: the meaning guard, the word diff with
KaTeX rendering in `lib/refine.ts`, and the model runner in
`refine_store.py`. Line edits is a batch view over the same idea.

## 3. The screen, as the author used it

1. **Header.** Section name, one line of instructions, and three tool
   buttons: Accept all, Clear all, Show LaTeX source.
2. **Items grouped by subsection.** The `\subsection` title is the group
   heading. For the introduction, which has no subsections, use paragraph
   groups with short topic names.
3. **Each item** has:
   - a number;
   - the **original**, rendered, with removed words struck through in red;
   - the **refinement** as a large clickable box, with added words tinted.
     Clicking toggles accepted, which shows a green inset edge and the
     label "Accepted".
   - an **Edit** link under the box. It swaps the box for a textarea
     holding the raw LaTeX, with **Done** and **Reset to suggestion**.
     Editing accepts the item automatically, and the diff is recomputed
     against the edited text. Edited items get a "Your edit" badge.
     *The author asked for this specifically* ("I want to be able to edit
     your edits in their little box").
   - a one-line **note** explaining the change, in muted text. Notes are
     also where fact checks go, for example "runs are not containerized,
     Section 3 describes sandbox-exec capsules". The author found these
     useful, so they are a required part of each suggestion.
4. **Sticky bottom bar** with the tally ("19 of 47 accepted, 2 edited"), a
   status line and **Submit**.
5. **Rendering.** `\cite{a,b}` shows as a small "[2 refs]" chip, `~` as a
   space, and paper macros such as `\guided` as their text. Math goes through
   KaTeX as in 002.
6. **Drafts survive a reload** *(my call; worked well)*. Accepted ids and
   edits persist per paper and file until submit.

## 4. Applying

Submit applies all accepted items to the file through Folio's normal save
path, so the version check, the git snapshot and the browser refresh all
happen. The prototype could not do this, so Claude had to apply the changes
afterwards.

- Each item stores its **exact original source span**, which can cover
  several source lines joined with `\n`. Before applying, check that every
  span occurs exactly once in the current file. A span that has changed
  since generation (the author edited it meanwhile, as happened twice in
  the introduction) is skipped and listed as stale, never force-applied.
- Apply all accepted items in one save, so they form one history commit,
  then offer Recompile. Never compile automatically (Folio rule).
- Unaccepted items are left exactly as written.

## 5. Generating suggestions

- **On demand only.** Generation runs when the author presses Generate on
  the screen. There is no background AI work (`AGENTS.md`).
- **Scope.** Prose sentences only. Skip comments, `figure`/`table`
  environments, captions and itemize scaffolds. The first version skipped
  author-written comments and bullet scaffolds, and that was right.
- **Author's style rules.** Pass them in the prompt, and check every
  suggestion against them after generation:
  - **no colons and no semicolons** in suggestions. The author rejected
    most of the first methodology round partly for leaning on them. Split
    into two sentences or use a comma.
  - American spelling.
  - Light touch, close to the author's own voice. A heavy rewrite got
    rejected.
  - Never change a number, citation key or `\ref`.
  - Flag facts instead of silently fixing them.
- **Regenerate the undecided.** The author's next step is "regenerate later
  with what hasn't been decided". So a Regenerate action should rerun only
  the items that are neither accepted nor applied, against the live file,
  and keep the decided ones. Mark regenerated items with a "Revised" badge,
  as the prototype did.
- Model choice can reuse 002's Sol / Opus / Both toggle *(my call)*.

## 6. The button

The author asked for "a button I can switch to flip to this screen".

- Put a toggle in `studio-header`'s `header-actions`, next to Publication
  objectives, labeled **Line edits** with an icon *(my call: lucide
  `ListChecks` is taken, so maybe `PenLine`)*.
- When on, the editor and PDF grid are replaced by the Line edits screen
  for the current source file. When off, the author returns to the same
  file and scroll position.
- The state persists through `writePrefs` like the assistant pane.
- Mobile: add a third choice to `mobile-tabs`.

## 7. Data shape

The prototype's submitted document, which is a good starting schema:

```json
{ "version": 2,
  "accepted": [1, 3, 6],
  "edits": { "3": "edited LaTeX" },
  "text": { "1": "final LaTeX for every accepted id" },
  "submittedAt": "ISO time" }
```

Items, as generated:

```json
{ "id": 1, "sec": "Principles of building skills",
  "orig": "exact source span", "ref": "suggested LaTeX",
  "note": "why / fact check", "revised": false }
```

Store a session per paper and file under `.folio/` *(my call)*. It records
the items, the decisions and the file version they were generated
against.

## 8. Verification

Follow `AGENTS.md`. Test on a temporary paper on an unused port, never the
real one, and never start real AI runs just to test the UI. Stub the
runner with fixed items.

Tests to cover:
- unique-span detection, including multi-line spans;
- stale-span skipping;
- the one-save apply and its history entry;
- the colon and semicolon check;
- the TypeScript check and the frontend build.

Report the account-dependent model run as untested.
