# Review, LaTeX, and delivery workflow

## Contents

1. Preserve the review record
2. Read and triage comments
3. Plan and revise
4. Maintain a rebuttal ledger
5. Compile and inspect
6. Freeze and deliver
7. Red-text protocol

## 1. Preserve the review record

- Treat every annotated PDF as immutable.
- Never overwrite a reviewed or previously frozen PDF.
- Give each clean successor a stable new filename or review number.
- Preserve historical response notes and unrelated author edits.
- Make a self-contained source variant before an experimental rewrite when the
  author wants immediate rollback.

## 2. Read and triage comments

- Inspect every page, including pages with only marks or handwritten notes.
- Use `scripts/extract_pdf_annotations.py` for machine-readable annotations.
- Render image-only scans and inspect them at original or sufficient
  resolution.
- Distinguish:
  - questions requiring an answer;
  - actionable manuscript edits;
  - general writing rules;
  - approvals or checkmarks;
  - cancelled or struck-out notes;
  - highlights without an instruction.
- Enumerate all active comments before editing when the review is extensive.
- Preserve stable comment identifiers and one-to-one traceability. Group
  repeated comments only after every original comment is represented.
- If the author requests review one comment at a time, present the highest-value
  unresolved comment, explain its exact PDF context, and wait for the decision.

## 3. Plan and revise

- Prepare a dependency-ordered plan before addressing broad comments.
- Repair mathematical claims before editing the abstract or introduction that
  summarizes them.
- Apply comments in reader order: prerequisites, definitions, constructions,
  examples, results, abstract, and introduction as appropriate.
- Answer every question explicitly, including questions whose manuscript fix
  is straightforward.
- Make surgical edits by default.
- Respect the author's current scope. Do not address comments from a version or
  section still under review when asked to wait.
- Treat the comment's wording as an editorial instruction. Do not insert it as
  if the paper's reader had seen the review conversation.

## 4. Maintain a rebuttal ledger

Record at least:

- stable comment identifier;
- page and passage;
- concise summary of the reviewer concern;
- decision or interpretation;
- response to the reviewer;
- exact manuscript change or reason for no change;
- verification status.

For an external rebuttal, state the reviewer's point first and the response
directly below it. Do not claim that a concern was resolved until the source,
compiled PDF, and relevant proof or example agree.

## 5. Compile and inspect

After every source change:

1. compile the entry point with `scripts/compile_latex.py` or the project's
   Makefile;
2. inspect the LaTeX log for errors, warnings, undefined references, duplicate
   labels, and overfull or underfull boxes;
3. render every affected page with `scripts/render_pdf.py`;
4. inspect typography, page breaks, clipping, equations, labels, hyperlinks,
   and figures;
5. rerender after the final patch.

For a broad revision, render and inspect every page or a complete contact sheet.
An old render never validates new source.

## 6. Freeze and deliver

- Remove red text and editorial markup before creating a clean external-review
  copy.
- Compile without unresolved diagnostics.
- Confirm that the PDF opens, has the expected page count, and contains the
  intended revision.
- Freeze a new immutable copy with
  `scripts/freeze_review_copy.py` only after visual QA.
- Report the exact PDF path, affected pages to read first, source-variant path
  when relevant, and any remaining uncertainty.
- Update the project status record after a major accepted structural or
  mathematical decision, not after every exploratory edit.

## 7. Red-text protocol

- Use red text only when the author asks to review proposed wording in red.
- Keep all still-proposed text red across iterations until the author accepts
  it.
- Before beginning a new red revision, accept earlier red material only when
  instructed.
- Distinguish manuscript redlining from PDF annotations; neither changes the
  status of the other automatically.
- Remove all review coloring when the author accepts the text or asks for a
  clean review PDF.
