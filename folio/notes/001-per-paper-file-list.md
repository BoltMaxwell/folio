# Handoff: derive the editable file list per paper

Written 2026-11-02 from the surrogate-skill-paper session, after adding
`sections/appendix_cases.tex` to the editor dropdown took three edits and a
server restart. This is a design note for a Folio session; nothing here has
been implemented.

## 1. The problem

The list of files the editor can open is a single global tuple, `EDITABLE`,
read once from `folio.json` at import time (`folio_config.py:10`). It is used
in six places:

| where | what it does |
|---|---|
| `latex_server.py:92` (`Workspace.path`) | rejects any path not in the list |
| `latex_server.py:100` (`Workspace.sources`) | reads every listed file, at startup and before every compile |
| `latex_server.py:133` (`Workspace.status`) | returns the list as `files`, which `app/page.tsx:354` renders as the dropdown |
| `latex_server.py:252` (PDF click to source) | only maps a click back to a file in the list |
| `latex_server.py:88` and `objectives_store.py:49` | objectives are scoped to listed files |
| `paper_projects.py:64` (`Projects.create`) | touches every listed file in a new paper |

Three consequences follow.

1. **Every paper, and the stub workspace, must contain every listed file.**
   `Workspace.sources` is called in `__init__` for the default workspace at
   `workspace/manuscript`, so the API refuses to start if any listed file is
   missing there. Placeholder files for `sections/harness.tex` (2026-10-22)
   and `sections/appendix_cases.tex` (2026-11-02) exist in the stub for this
   reason only.
2. **Adding a section to a paper means editing Folio.** The author inputs a
   new file in `main.tex`, compiles fine, and then cannot open it in the
   editor until `folio.json` is changed and the API restarted. The restart
   interrupts any compile or assistant job in flight.
3. **Labels live in a third place.** `app/page.tsx:41` has a hard-coded map
   from path to display name that still describes a two-bibliography
   template (`manuscript.tex`, `materials_and_methods.tex`,
   `methods_references.bib`). It was showing `references.bib` as
   "Introduction references" until today; it now says "Bibliography".

The current `folio.json` list is specific to one paper (seven files under
`sections/`), which is the clearest sign the setting is at the wrong level.

## 2. Proposal

Treat `main.tex` as the index it already is, and compute the list per
project.

1. **Derive `files` from the main file.** On `Workspace` construction, and
   again whenever `main.tex` is saved, walk `\input{...}` and
   `\include{...}` recursively from the project's main file, in document
   order, and append the targets of `\bibliography{...}` with `.bib` added.
   Resolve `\input{sections/foo}` to `sections/foo.tex`. Skip anything
   inside a comment. Store the result on the `Workspace` instance and use it
   wherever `EDITABLE` is used now.
2. **Derive labels from the files.** The label is the first `\section`,
   `\section*`, `\chapter` or `\appendix`-following `\section` title in the
   file, with TeX markup stripped and truncated to about 40 characters;
   `main.tex` is "Main" and a `.bib` is "Bibliography". Return
   `files` as a list of `{path, label}` from `status` and delete the map in
   `app/page.tsx`.
3. **Keep an optional per-paper override.** A `.folio.json` in the paper's
   manuscript directory (or a `folio` key in the project registry entry) may
   add `extra_files` (edited but not input, such as a macros file) and
   `labels` (path to name). The global `editable` in `folio.json` becomes
   the fallback for a project whose main file inputs nothing, and the only
   list the stub workspace has to satisfy.
4. **Validate the derived list with the existing rules.** `\input` can
   point anywhere, so every derived path still has to be relative, free of
   `..`, end in `.tex` or `.bib`, and resolve inside the project without
   crossing a symlink (`folio_config.py:16` and `Workspace.path`). A path
   that fails is dropped with a warning in the status log, not an exception.
5. **Stop reading every file at startup.** `project_revision` should hash
   the derived list for the project being opened, not a global list against
   the stub workspace, so the stub no longer needs placeholders and a
   missing file is a per-project 404 rather than a server crash.

## 3. What stays the same

- Per-request project selection (`?project=` and `Projects.get`) is already
  per `Workspace`; the change is confined to how a `Workspace` learns its
  file list.
- Path allowlisting, symlink rejection, loopback binding, and the
  source-version conflict checks are untouched. The allowlist simply
  becomes the derived list instead of a config tuple.
- `Projects.create` keeps copying the neutral starter; it touches the
  starter's own inputs rather than the global list.

## 4. Touch list

| file | change |
|---|---|
| `latex_server.py` | add `discover_sources(main_path)` and `source_label(path)`; replace the six `EDITABLE` uses with `self.files`; recompute on save of the main file; `status` returns `{path,label}` pairs |
| `folio_config.py` | keep `EDITABLE` as `DEFAULT_EDITABLE`, the fallback |
| `objectives_store.py` | take the list from the `Workspace`, not the module |
| `paper_projects.py:64` | touch the starter's inputs, not `CONFIG['editable']` |
| `app/page.tsx:41,354` | drop the `labels` map; render `file.label` |
| `assistant_store.py:268` | unchanged, it already receives `job['sources']` |
| `scripts/check_native.py`, `scripts/package_clean.py` | use the fallback list or a fixture main file |
| `test_latex_server.py` | fixtures with a main file inputting two sections and a bib; cases for a commented-out input, an input with no extension, a `..` path, and a bib with two targets |

## 5. Testing, per AGENTS.md

Use a temporary paper and unused ports (`FOLIO_API_PORT`,
`FOLIO_FRONTEND_PORT`); never a real paper as a fixture. Run the unit and
HTTP tests, `scripts/check_native.py`, TypeScript checking and the frontend
build. Check that the surrogate-skill-paper project, once reopened, lists
`sections/appendix_cases.tex` without any entry for it in `folio.json`, and
that the stub placeholders under `workspace/manuscript/sections/` can be
deleted.

## 6. Not in scope

Watching the filesystem for new files, editing files outside the input
graph, and multi-root projects. `notes/` should be added to the exclusions
in `scripts/package_clean.py` if it is not already covered by the allowlist.
