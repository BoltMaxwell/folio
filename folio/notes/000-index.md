# Notes index

Design and handoff notes for Folio. One numbered file per topic.

- [001 Per-paper file list](001-per-paper-file-list.md) — the editor dropdown comes from a global `editable` tuple that every paper and the stub workspace must satisfy; derive it from `main.tex` inputs per project, with labels from section titles and an optional per-paper override
- [002 Refine sentence](002-refine-sentence.md) — Review tab task: select one sentence, get Sol 6.1 and/or Opus 5.5 rewrites with paragraph context, rendered and stacked one per line with a meaning-change warning; resizable pane
- [003 Refine sentence plan](003-refine-sentence-plan.md) — six-task implementation plan for note 002: meaning guard, `refine_store.py` runner for Sol and Opus with routes, `lib/refine.ts` helpers with KaTeX, Review-tab panel, resizable pane, docs and verification
- [004 Line-edit review mode](004-line-edit-review-mode.md) — handoff: a header toggle that flips to a full-screen, whole-section line-edit review (original vs refinement, click to accept, editable boxes, fact-check notes, one-save apply, regenerate the undecided); prototype was a claude.ai artifact used on the surrogate-skill paper
- [005 Line edits plan](005-line-edits-plan.md) — six-task plan for note 004: `run_cli` factored out of Refine, `line_edits.py` helpers (prose blocks, tolerant span location, colon/semicolon check, macros, one-pass apply, Sol/Opus merge), per-file session store with one-save submit, cite chips and tally helpers, the full-screen component, header toggle and mobile tab
