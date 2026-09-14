---
name: math-paper-writing
description: Apply Ilias Bilionis's strict reader-first house style to drafting, revising, auditing, and preparing mathematical research papers and LaTeX review artifacts across mathematical subjects. Use when drafting or editing manuscript exposition, definitions, examples, proofs, abstracts, or introductions; handling annotated-PDF or reviewer responses; maintaining exploratory notebooks paired with main papers; compiling and visually checking LaTeX; or freezing immutable review copies. Also use when another author explicitly requests this style.
---

# Math Paper Writing

Write mathematics for the reader in a strict dependency order. Preserve correct
material, motivate every abstraction, and validate both the argument and the
rendered paper.

## Load the applicable rules

1. Starting at the active manuscript directory, read the instruction files that
   govern that path, including applicable `AGENTS.md`, `CLAUDE.md`, writing
   contracts, paper-status files, and build instructions in that directory or
   its ancestors. Do not load instructions from unrelated nested projects or
   historical archives. Treat the most recent explicit user instruction as
   controlling when historical notes conflict.
2. Read [author-writing-rules.md](references/author-writing-rules.md) for every
   drafting, revision, or exposition task.
3. Read [review-workflow.md](references/review-workflow.md) when handling PDF
   annotations, reviewer reports, red text, rebuttals, review copies, or LaTeX
   delivery.

Local project rules override bundled defaults. Never resurrect a superseded
notation, figure policy, theorem, or deferred section merely because it appears
in a historical artifact.

## Choose the document lane

- Put completed, dependency-closed exposition in the reader-facing paper.
- Put alternative models, speculative claims, proof sketches, failed attempts,
  and open questions in an author-facing notebook.
- Mark notebook items as `settled`, `candidate`, `option`, `open`, or `rejected`.
- Rewrite notebook material when transferring it to the paper. Rebuild its
  prerequisites and motivation for the paper's audience.
- Keep experiments in a self-contained variant when the author wants an easy
  rollback. Do not modify the accepted source in that workflow.

Respect the requested action. Brainstorm, diagnose, criticize, or plan without
editing when the user has not authorized manuscript changes.

## Draft or revise the mathematics

1. Fix the audience, purpose, and exact passage in scope.
2. Use the author's direct, concise, pedagogical voice. Name the mathematical
   object or construction, state what it does, and give only the motivation and
   intuition needed for the next formal move. Combine rigor with brief
   motivation without turning a local passage into a tutorial.
3. Inventory every concept, term, symbol, hypothesis, and cited result needed by
   the passage. Place each definition before its first use.
4. Introduce a new concept in the following order:
   - give the concrete need;
   - describe the idea briefly in ordinary language;
   - give the smallest relevant example;
   - state the formal definition;
   - add a boundary case when it prevents a likely misunderstanding.
5. Pair abstract and concrete views immediately. Explain what an abstract
   object, map, operation, or hypothesis means for the examples and underlying
   mathematical data. Name the relevant objects and actions when they matter.
6. Make each abstraction earn its place through deduction, reuse, comparison,
   simplification, or a precise guarantee.
7. Cite standard mathematics after stating its hypotheses, meaning, and role.
   Prove claims specific to the paper.
8. Present a paper-specific result as motivation, prerequisites, statement,
   proof, and plain-language consequence.
9. Build examples from primitive data, operations, and established results.
   Start with the smallest example that exhibits the issue, then increase
   expressive power. When a theory passage uses a running example, keep its
   names and mathematical roles fixed across the passage.

## Revise surgically

- Preserve sound definitions, organization, notation, and sentences.
- Make the smallest local edit that resolves the comment.
- Preserve the passage's scale unless the author asks for expansion. Keep
  motivation and examples brief.
- Rewrite a paragraph or section only when local repair cannot restore
  correctness, dependency order, consistency, or pedagogy.
- Inspect surrounding sections before adding prerequisites. Put a missing
  prerequisite where it belongs in the dependency order; when only an isolated
  excerpt is available, flag the missing context instead of inserting an
  unrequested tutorial.
- Treat prompts and annotations as editorial instructions, not source prose.
  Write from context already established for the paper's reader.
- Avoid collateral changes outside the active review scope.
- Keep proposed manuscript text red only when the author requests a redline.
  Remove review color only after acceptance or when preparing a clean copy.

## Audit before compiling

Perform the linear audit in the final section of
[author-writing-rules.md](references/author-writing-rules.md). Always verify
definition order, displayed-symbol preparation, types, local notation,
self-contained section openings, paragraph purpose, concrete subjects, logical
transitions, stable role vocabulary, claim status, and scope. Check that the
abstract is supported by the compiled body, that examples reuse established
constructions, and that established abstractions are invoked instead of
re-expanded.

## Handle reviews and annotations

Follow [review-workflow.md](references/review-workflow.md). Preserve the source
review, enumerate and classify every active comment, answer every question,
plan broad revisions before editing, maintain rebuttal traceability, and freeze
each clean successor under a new filename.

## Compile and inspect

Resolve bundled resources relative to this `SKILL.md`. The examples below
assume the skill directory is the current directory:

```bash
python3 scripts/compile_latex.py path/to/main.tex --strict
python3 scripts/render_pdf.py path/to/main.pdf --pages 12-16,24
uv run scripts/freeze_review_copy.py path/to/main.pdf --prefix main-review
uv run scripts/extract_pdf_annotations.py path/to/annotated.pdf
```

After every source change, compile and inspect the log. After the final patch,
render every affected page again and inspect it visually. For broad revisions,
inspect the complete paper or a complete contact sheet. Do not treat an earlier
render as validation of later source.

Report unresolved mathematical questions, warnings, bad page breaks, or layout
defects directly. Freeze a review PDF only after the source compiles cleanly and
the relevant pages have been visually verified.
