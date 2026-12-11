# 006 — Deck mode: slide decks in Folio

2026-12-07. Design, approved 2026-12-07; built on branch deck-mode. Background and the tool comparison that
led here: `~/presentations/slide-tooling/notes/001-slide-tooling-options.md`.

## Intent

The author makes math-heavy talks. PowerPoint is a poor shared workspace for a
human and an agent: the file is opaque, equations corrupt, and an agent cannot
see what it produced. Folio already solves the same problem for papers. Deck
mode gives Folio a second kind of project, a slide deck, compiled from LaTeX
Beamer, where:

- the author rewords text and swaps figures in the source with a live slide
  preview, and
- the agent does placement ("move this box over a bit") by building a private
  draft, looking at the rendered slide, and iterating until it is right, before
  the author sees anything change.

The author has never used Beamer and does not need the screen to resemble it.
Beamer is the engine, not the interface.

## Goals

1. A deck is a project kind beside papers, created and switched to from the
   same project switcher.
2. A deck screen: source editor, the current slide large at its true aspect
   ratio, a strip of slide thumbnails, compile, PDF download.
3. Clicking a slide (strip or large view) moves the editor to that slide's
   source; moving the cursor into a frame selects that slide.
4. An agent draft loop: compile unsaved source to a draft build that does not
   replace the author's preview or touch files on disk, and fetch any slide of
   that draft as an image, optionally with a coordinate grid drawn over it.
5. Placement by numbers: a starter command that puts content at an $(x, y)$
   position on the slide, so a move is a one-number edit.
6. Slides whose content runs off the slide are flagged on their thumbnail.
7. Appear-on-click reveals (requested by the user, 2026-12-07): lines of a slide
   appear one at a time while presenting, written once in one frame. Nothing
   fancier than appearing.

## Non-goals

- Animations beyond appear-on-click: no motion, fades or transitions.

- Dragging elements in the preview. Placement is the agent's job.
- A presenter view, speaker-notes UI, or in-app full-screen presenting. The
  author presents the downloaded PDF.
  Reversed by [008 Present mode and speaker notes](008-present-mode.md).
- `.pptx` export. Decks that must be PowerPoint use the python-pptx route
  (`building-pptx-decks` skill, `latex_omml.py`).
- Review, Refine, Line edits and Objectives for decks. They are hidden.
- Exposing the draft loop through the ChatGPT MCP bridge. Claude Code drives it
  over HTTP with a script; the bridge can follow later.
- Automatic detection of two placed boxes overlapping each other. LaTeX does
  not report it. The agent catches it by looking at the draft image.

## Anti-goals

- **Any visible or behavioural change to the paper side.** The author has tuned
  it. A paper project must render the same screen from the same code as today,
  and every existing test must pass unmodified.
- The agent's iterations flickering the author's preview or rewriting the file
  under their cursor.
- A deck that only builds with network access, or a compile path that drops
  `--only-cached --untrusted`.

## Constraints

- `AGENTS.md` "What must keep working" holds in full. Its testing rules apply:
  temporary projects, unused ports, never a real paper as a fixture, never stop
  the running server (the author's Folio is live on 4338/4339).
- `main.tex`, `main.pdf` and `main.synctex.gz` are hard-coded through the
  compile and SyncTeX paths. Decks keep `main.tex` as the main file and the
  `<project>/manuscript/` layout so none of that changes.
- Tectonic runs `--only-cached`. Everything the deck starter loads must be in
  the Tectonic cache before first compile.
- The repository is `~/dev/overleaf-alt`, branch `main`, clean. Work happens on
  a branch `deck-mode`; the untracked `folio/folio.json.bak` is left alone.
- "Never compile automatically after an AI edit" stays the rule for papers.
  Decks differ, see below.

## Approaches

1. **Decks as plain papers.** A deck is a paper whose `main.tex` is Beamer.
   Near-zero code, but the author gets tall-page scrolling, paper-only panels,
   and the agent gets no draft loop.
2. **Deck branches inside the existing editor screen.** Less new code, but each
   branch sits in `app/page.tsx`, the file the author has tuned, so it is the
   likeliest to disturb papers.
3. **A separate deck screen reusing existing parts. Chosen by the author.** The
   paper screen component is untouched; a chooser renders it or the new deck
   screen by project kind. More new code, strongest isolation.

## Design

### Project kind

- Registry items in `.folio/projects.json` gain an optional `kind`, `'paper'`
  or `'deck'`. Absent means `'paper'`, so the existing registry needs no
  migration.
- `Projects.listing()` adds `kind: 'deck'` to deck entries only; paper entries keep
  today's exact shape, so the existing listing test and paper payload are unchanged.
  The chooser treats a missing kind as paper. `Projects.create`
  accepts a kind; `POST /latex-api/projects` takes an optional `kind` in its
  body and validates it.
- A deck is created from a new `starter/deck/` instead of
  `starter/manuscript`, into the same `papers/<id>/manuscript/` layout, with a
  deck-specific project `AGENTS.md` (below). It gets per-project Git history
  like a paper.
- The workspace knows its kind (`ws.kind`), set where `journal` is set today.

### Starter deck

`starter/deck/` holds `main.tex` and `foliodeck.sty`.

- `main.tex`: 16:9 Beamer, a plain quiet theme with navigation symbols off and
  slide numbers on, `amsmath`, `amssymb`, `bm`, `graphicx`, a short macro block
  the author can replace with a paper's, and four example frames: title, an
  aligned derivation, two columns with a figure placeholder, and one frame
  using the placement command.
- Reveals use Beamer's own overlays, which is exactly "one frame in the source,
  one PDF page per click": `\pause` between lines, or `\begin{itemize}[<+->]`
  to reveal a list item by item. The author edits the frame once; the compiler
  produces the steps. Any PDF viewer then presents them as successive pages.
  The starter includes one frame showing both forms, with a comment. The deck
  `AGENTS.md` tells the agent to use reveals that keep the hidden content's
  space reserved (`\pause`, `[<+->]`, `\onslide`, `\uncover`) and not `\only`,
  so nothing shifts between clicks, and `\place` accepts an overlay
  specification (`\place<2->{x}{y}{...}`) so a placed box can appear on a click.
- `foliodeck.sty`: the placement command and the grid.
  - `\place{x}{y}[width]{content}` puts content with its top-left corner at
    $(x, y)$, both fractions of the slide width and height in $[0, 1]$, origin
    top-left. Fractions, not lengths, so a deck survives an aspect-ratio
    change and "a bit to the right" is `+0.02`.
  - When a file named `folio-grid.on` exists in the build directory, every
    slide is overlaid with a labelled grid at steps of $0.1$. Only draft
    builds ever create that file.
- The implementation of `\place` (TikZ overlay or `textpos`) is the builder's
  choice. Whatever it loads must be added to the cache priming script.

### Compile and frames

What a compile runs is unchanged. After a successful build of a deck, the
build's metadata gains:

- `frames`: one entry per frame with its first and last PDF page (overlays make
  a frame span several pages), its source file and the line of its
  `\begin{frame}`, and its title if one can be read cheaply.
- `overflow`: the frame indices where content left the slide: LaTeX's
  `Overfull \vbox` warnings for flowed content, and a warning `\place` itself
  writes to the log when the box it placed extends past the slide on either axis
  (absolutely placed content raises no LaTeX warning of its own).

Page ranges come from Beamer's `.nav` file, which `--keep-intermediates`
already preserves. Source lines come from scanning the sources for
`\begin{frame}` in input order. Overflow comes from `Overfull \vbox` warnings
in the log, attributed to the page shipped next (both checked on 2026-12-07 with
Folio's exact compile command: `main.nav` is written to the output directory with
one `\beamer@framepages{first}{last}` per frame, and the overfull warning precedes
its page's `[n` marker in `main.log`). If a count mismatch makes the
mapping untrustworthy (frames generated by a macro, `\againframe`), the build
still succeeds and falls back to one frame per page with source lines from
SyncTeX; the screen must work in that state.

Paper builds do not compute any of this and their metadata is unchanged.

Thumbnails: a new route serves a small PNG per page
(`/build/<id>/thumb/<n>.png`, about 320 px wide, cached like page images). The
strip shows the last page of each frame, since that is the fully revealed
slide. (As built, 2026-12-07: there is no separate thumbnail route; the strip
uses the page-image route with a width, `/build/<id>/page/<n>.png?w=320`, each
width rendered and cached on its own; `deck_draft.py` fetches `?w=1600`.)

### Deck screen

`app/page.tsx` keeps `LatexStudio` exactly as it is but stops exporting it as
the default. The new default export is a small chooser: it reads the selected
project's kind from the projects listing and renders `LatexStudio` or the new
`components/deck-studio.tsx`. Until the kind is known it renders nothing
rather than flashing the wrong screen.

```
┌ [project ▾]  Deck name            Compile ⌘↵   PDF ↓ ┐
│ main.tex ▾               │                           │
│                          │    ┌───────────────────┐  │
│  \begin{frame}{The ELBO} │    │                   │  │
│    \begin{align*}        │    │   current slide   │  │
│      ...                 │    │      16:9         │  │
│    \end{align*}          │    │                   │  │
│  \end{frame}             │    └───────────────────┘  │
│                          │   ‹  3 / 12  ›            │
│                          │  ▢  ▢  ▣  ▢  ▢! ▢  ▢  ▢   │
└──────────────────────────────────────────────────────┘
```

- Left: the existing `LatexEditor`, file dropdown, autosave and version-conflict
  behaviour, all as on the paper screen.
- Right: the current slide fitted to the pane, previous and next, and the
  thumbnail strip. `!` marks an overflowing frame. A frame with reveals shows
  its last step (everything visible) when selected, with a small step counter
  (`step 4 / 4`); the left and right arrow keys and the previous/next buttons
  walk through the steps and on into the neighbouring frame, as a presentation
  would. Thumbnails always show the fully revealed slide and carry a small count
  when a frame has more than one step.
- Frame to source and back is computed in the browser from the live buffer, not
  from compiled line numbers: frame $n$ is the $n$-th `\begin{frame}` in input
  order, so typing does not shift the mapping before the next compile. With the
  cursor outside any frame the current slide stays put. If the buffer has more or
  fewer frames than the last build, slides past the end are simply not selectable
  until the next compile.
- Clicking a thumbnail selects that frame and scrolls the editor to its
  `\begin{frame}`. Clicking inside the large slide uses the existing inverse
  SyncTeX route for a precise jump. Moving the cursor into another frame
  selects that frame's slide.
- Compile on ⌘↵ and the button, as today. No compile on save.
- A compile error shows the log where the paper screen shows it and keeps the
  last good slides.
- Dropping an image file on the screen stores it in the project through the
  existing figure upload route and inserts nothing; the author types the
  `\includegraphics`. If that route turns out to be paper-specific, the builder
  adds a minimal deck upload instead and says so.
- Same warm theme and components. Light reuse over new styling.
- The project switcher marks decks and offers "New deck" beside new paper.
  This is the one shared component that changes.

### Agent draft loop

New endpoint, deck projects only: `POST /latex-api/p/<id>/draft`.

- Body: `files`, a map from editable file name to full replacement text
  (possibly empty, meaning "what is on disk"), and `grid`, a boolean.
- It builds from a copy of the project with those files overlaid, exactly as a
  normal compile does, plus `folio-grid.on` when asked. It runs synchronously
  and returns the build id, the frame and overflow metadata, and the tail of
  the log, or the error.
- It never writes the project directory, never updates `latest`, never sets
  the building flag the author's screen watches, and takes the `X-Folio-Write`
  header like other writes. Draft builds live beside normal builds so the
  existing page-image route serves their slides; old drafts are pruned to the
  most recent few per project.

`scripts/deck_draft.py` wraps it for Claude Code: given a project id, zero or
more `name=path` file overlays, a list of slides and an optional `--grid`, it
posts the draft, downloads those slides as PNGs (about 1600 px wide) into a
directory the caller names, and prints the frame table and any overflow.

The loop the agent follows, written into the deck project's `AGENTS.md` and the
`folio-latex` skill:

1. Read the current file and its version through the API.
2. Edit a scratch copy. Run `deck_draft.py` with it, with the grid on when
   judging position. Read the PNGs.
3. Repeat until the slide is right: nothing clipped, nothing overlapping,
   nothing flagged as overflow, aligned with its neighbours.
4. Save once through `POST /file` with the version read in step 1, so the
   conflict check and Git snapshot run. If the author edited meanwhile the save
   is refused; re-read, re-apply, re-check.
5. Trigger one normal compile so the author's preview shows the result. For
   decks this is expected, and the deck `AGENTS.md` says so; the paper rule is
   unchanged.

The paper screen already polls the open file every 2 s and reloads the buffer
when it has no unsaved edits (`app/page.tsx:209-224`). The deck screen does the
same, so the author sees the agent's save arrive without a conflict.

### Cache priming

`scripts/prime_tex_cache.py` is extended to prime `starter/deck` as well.
Deck creation stays asynchronous like paper creation. When a deck build fails
because a package is not cached, the error shown on the deck screen leads with
this line, ahead of the raw TeX log:

> A package this deck uses is not in the offline TeX cache, or its name is
> misspelt. To fetch it, compile once online: run `tectonic --untrusted main.tex`
> in a copy of the deck's manuscript folder. scripts/prime_tex_cache.py restores
> only the starter's packages.

## Testing

All existing checks in `AGENTS.md` pass unmodified. New unit tests, on
temporary projects and unused ports:

- a registry without `kind` lists every project as a paper; creating a deck
  records `kind: 'deck'` and copies the deck starter;
- the starter deck compiles under `--only-cached` (skipped with a clear reason
  if the cache is not primed);
- frame metadata for a fixture with an overlay frame: page ranges, source
  lines, and the fallback when the counts disagree;
- an overflowing fixture frame is reported in `overflow`;
- a fixture frame with `\pause` and one with `[<+->]` yield the expected number
  of steps, and the starter's `\place<2->` box is absent on step 1;
- a draft build leaves `latest`, the project files and the Git history
  untouched, honours overlays, and draws the grid only when asked;
- the draft route refuses paper projects.

The deck screen is checked in a browser against a temporary deck on unused
ports: thumbnails, both directions of slide-to-source navigation, overflow
mark, compile error state, and switching to a paper and back. The paper screen
is compared before and after on a temporary paper.

## Decisions after review

A reviewer read this against the code on 2026-12-07. These are the author of
this note's calls, not the user's, unless marked.

- **One build routine, two callers.** The body of `Workspace._compile` (copy the
  project, overlay sources, run Tectonic, write metadata) is extracted into one
  function used by both the normal compile and the draft, so there is a single
  copy of the `--only-cached --untrusted` command line. The normal compile's
  observable behaviour (`latest`, `latest.json`, status fields, prewarm) is
  unchanged and stays covered by the existing tests. This is the only edit to
  code on the paper path in the backend.
- **The deck screen duplicates the paper screen's editing state logic** (save,
  autosave debounce, local recovery, conflict handling, reload poll; about 150
  lines in `app/page.tsx`) rather than extracting a shared hook, because
  extracting would mean editing `LatexStudio`. The cost is that a later fix to
  that logic has to be made twice.
- The draft handler catches compiler failures and timeouts itself and returns
  them as the error; the generic handler would otherwise drop the connection.
  Draft builds are marked in their metadata so pruning never touches a normal
  build.
- A deck does not fall back to the global `editable` list from `folio.json`
  when `main.tex` has no `\input`; its file list is `main.tex` plus whatever it
  inputs. Otherwise the deck log would open with five "skipped file" warnings.
- The figure upload route is generic and is reused. A duplicate file name must
  produce a clear "already exists" message on the deck screen, not the current
  misleading 503.
- `scripts/package_clean.py` and its test are extended so a packaged Folio
  ships `starter/deck`. Existing assertions stay; new ones are added.

## Left to the builder

- How `\place` and the grid are implemented in LaTeX.
- Internal names, where the frame parsing lives, how drafts are pruned.
- The chooser's loading state and how the deck screen shares code with the
  paper screen without editing `LatexStudio`.
- Thumbnail and draft image sizes, within reason.
- Updating `README.md`, `AGENTS.md` ("What must keep working" gains deck mode),
  the `folio-latex` skill, and `notes/000-index.md`.

## As built

Where the build on branch `deck-mode` differs from, or settles, the design above:

- Thumbnails use the page-image route with a width, `/build/<id>/page/<n>.png?w=320`,
  rather than a separate thumbnail route (noted inline above).
- A cursor between two frames (after one `\end{frame}`, before the next
  `\begin{frame}`) selects the earlier frame rather than leaving the slide
  unchanged.
- Clicking the large slide jumps to the frame's start (its `\begin{frame}` line)
  and keeps the shown step, because Beamer's SyncTeX records only the frame's end.
  Inverse SyncTeX is used only for builds whose frames are not mapped to source.
- Decks written with `\frame{...}` or with `\maketitle` outside a frame
  environment fall back to one slide per page without source mapping.
- Deck templates (added 2026-12-07, branch `deck-templates`): the New dialog
  lists the plain starter plus each folder of `starter/decks/`; the first is
  `purdue-me`, matched against the ME-2023 widescreen PowerPoint template with
  TeX Gyre Heros standing in for Acumin Pro. Templates are left out of the
  packaged Folio.
