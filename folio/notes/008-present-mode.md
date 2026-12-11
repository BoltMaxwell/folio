# 008 Present mode and speaker notes

Design, 2026-12-10. Status: built 2026-12-10 on branch `present-mode` from the plan in [009](009-present-mode-plan.md), and run through headless with `scripts/check_present.mjs`. Checked once against the code by a reviewer; the points it raised are settled below as the assistant's calls. Since this was written, the deck templates left the repository (`starter/decks/` is personal and git-ignored), so only the plain starter ships a `notes.md`.

This reverses one non-goal of [006 Deck mode](006-deck-mode.md): "A presenter
view, speaker-notes UI, or in-app full-screen presenting. The author presents
the downloaded PDF." Everything else in 006 stands.

## Intent

The user wants to give a talk straight from Folio: slides full screen on the
projector, clicking through so that reveal lines appear one at a time, and
their speaker notes on the laptop screen. They do not need to see the slide on
the laptop, only the notes. The notes must not clutter `main.tex`; they live in
a separate file in the deck project.

## Goals

1. A Present button on the deck screen starts presenting the last compiled
   build.
2. The slides are shown in their own window with nothing but the slide, fitted
   to the screen on black, and can go full screen.
3. Each advance shows the next PDF page, so a frame with reveals plays one step
   per click and then moves on to the next frame, exactly as the slide pane's
   arrows already do.
4. A notes view shows the notes for the current slide and follows the slides
   window. Advancing works from either window, because the keyboard focus will
   usually be on the laptop, not the projector.
5. Notes live in `notes.md` in the deck project, one section per slide, editable
   in Folio's editor and by an agent.
6. Presenting works on one screen too: the slides window alone, full screen.

## Non-goals

- A slide preview, next-slide preview or thumbnail in the notes view. The user
  said they do not need to see the slide.
- Notes per reveal step. Notes are per slide (decided by the user).
- Placing the two windows on the right screens automatically. The user drags the
  slides window to the projector once.
- Transitions, a laser pointer, drawing on slides, a blank-screen key, remote
  control from a phone.
- Notes embedded in the PDF, or any `\note` in the sources.
- Presenting paper projects.

## Anti-goals

- Anything that makes the audience see Folio's interface, a cursor, a hint that
  never goes away, or a flash of white between slides.
- A reveal that reflows the slide. This is already guaranteed by how reveals are
  written (006); present mode must show the compiled pages untouched.
- Notes silently attached to the wrong slide after slides are reordered,
  inserted or removed.

## Approaches

1. **Two browser windows kept in step (chosen).** Present opens a slides window;
   the deck tab itself turns into the notes view. The two exchange the current
   page over a `BroadcastChannel`. It uses what Folio already has (page images,
   the step logic), needs one `window.open` per click so popup blocking is not
   an issue, and works in any current browser. Cost: the user drags the slides
   window to the projector and presses a key for full screen.
2. **Beamer notes and an external presenter.** Write `\note{...}` in the frames
   and present the PDF with pdfpc or Skim. Rejected: the notes sit in the tex
   source, which the user ruled out, and presenting leaves Folio.
3. **One click, windows placed by the browser.** Chrome's Window Management API
   can open the slides full screen on the second display. Rejected for now: it
   is Chrome-only and needs a permission prompt. It can be added on top of
   approach 1 later without changing it.

The user handed the how to the builder; approach 1 is the assistant's pick.

## Design

### Starting and stopping

- The deck header gains a Present button. It is disabled with a reason in its
  tooltip when there is no build. If the editor has changes newer than the
  build, presenting still starts and the notes view says the slides are from the
  last compile.
- Present opens the slides window on the slide currently shown in the slide
  pane, and covers the deck screen with the notes view. The deck screen stays
  mounted underneath so the editor keeps its state (the paper screen's
  line-edit review is the model; the deck screen has no overlay of its own
  yet). While the notes view is up, the deck screen's own window key handlers
  (compile on Cmd-Enter, the slide pane's arrow walking) are suspended.
- Presenting is pinned to the build it started with. A compile that finishes
  meanwhile changes nothing until presenting is ended and started again.
- "End" in the notes view closes the slides window and returns to the deck
  screen. Closing the slides window by hand leaves the notes view up with a
  "Reopen slides" button.

### Slides window

- Black background, the current page image fitted to the window, nothing else.
- Before the first full-screen, a small hint ("Press F for full screen") that
  disappears on the first key or click and never returns.
- The pointer hides after a few seconds without movement.
- The next page's image is loaded ahead so that advancing never flashes.

### Notes view

A sketch:

```
 7 / 23   Results                          step 2 / 4        12:41   00:08:15
 ──────────────────────────────────────────────────────────────────────────
 Pause after the second line appears.

 - The error bars are one standard deviation over five seeds.
 - Do not read the table.

 ──────────────────────────────────────────────────────────────────────────
 Next: Limitations                              [ A- ] [ A+ ]   [ End ]
```

- Top line: slide number of total, the slide's title, the step counter when the
  frame has reveals, the wall clock, and elapsed time. Elapsed time starts on
  the first advance; clicking it resets it.
- Body: the notes for the current slide in large type, scrolling if long. A
  slide with no notes shows a quiet "No notes for this slide".
- Bottom line: the next slide's title, text size down and up (remembered), End.
- If some notes match no slide, a one-line warning says how many and names
  them.

### Pace clock

Added 2026-12-10 at the user's request. A line `time: 20` (minutes, or `12:30`)
above the first heading of `notes.md` sets the talk's time limit $T$. With $N$
slides, each gets $T/N$, so slide $k$ should be finished by $kT/N$. A third
clock in the top line shows elapsed time minus that moment: `+` when behind,
`−` when ahead, ticking with the other two. It is red when more than one minute
behind (the user's threshold) and the normal ink colour otherwise. Reveal steps
do not count as slides. Without a `time:` line the clock is not shown.

### Keys

In either window: Right, Down, Space, PageDown and a click on the slide advance;
Left, Up and PageUp go back; Home and End go to the first and last page. In the
slides window, F toggles full screen. PageDown and PageUp are what presentation
clickers send. The notes view does not advance on click, so text can be
selected and scrolled.

### The notes file

`notes.md` at the root of the deck project:

```
Anything before the first heading is ignored. Use it for reminders to yourself.

## results
Pause after the second line appears.

- The error bars are one standard deviation over five seeds.

## Why operator learning
Open with the failure case.
```

- Each level-two heading is a key, and the text up to the next level-two
  heading is that slide's notes.
- A key matches a frame in this order: a frame whose Beamer label equals the key
  (`\begin{frame}[label=results]`), otherwise a frame whose title equals the
  key. Titles are compared as plain text: on both sides, command names
  (`\textbf`, `\alpha`), braces and `$` are removed, whitespace is collapsed
  and case is ignored, so `Why $L^2$ \emph{fails}` matches the key
  `Why L^2 fails`. The same plain text is what the notes view shows as the
  slide's title and as "Next:". A frame with no title (a title page, a plain
  frame) can only be reached by a label. Labels are optional;
  the user adds one only where a title is missing, repeated, or likely to
  change. (The user accepted title matching and asked for keys; reading "key" as
  an optional Beamer label is the assistant's interpretation.)
- When several frames share a title and none is labelled, the $k$-th section
  with that key goes to the $k$-th such frame.
- Sections that match nothing are reported in the notes view, never dropped
  silently and never attached by position.
- Notes are rendered as light Markdown: paragraphs, bullet and numbered lists,
  bold and italic. Inline `$...$` math is rendered with KaTeX, which Folio
  already ships. There is no Markdown renderer in the project; this subset is
  small enough for a hand-written one in the notes helpers, and that is
  preferred over a new dependency.
- The notes are read when presenting starts and again whenever the notes view
  regains focus.

### Editing notes

- For deck projects, `notes.md` appears in the editor's file dropdown as
  "Speaker notes" and is saved and autosaved like the other sources. Version
  snapshots already cover `.md` files. It is never an input to the compile.
- This needs server work, because today every editable file must be `.tex` or
  `.bib`, must exist, and is passed to the compile: `source_problem` and
  `SOURCE_SUFFIXES` (`latex_server.py`), a second suffix check in
  `folio_config.py`, `discover()` which skips missing files, `source_label`
  which has no way to say "Speaker notes", and `sources()` which hands every
  listed file to the compile. The rule to implement: in a project of kind
  deck, the exact name `notes.md` is always in the file list with the label
  "Speaker notes", whether or not it exists; reading it when it is missing
  returns a short template and the first save creates it; it is left out of
  what the compile and the draft endpoint receive. No other `.md` name is
  accepted, and none at all in a paper project.
- The starter deck ships a `notes.md` with one worked section; personal templates
  under `starter/decks/` may carry their own.
- `AGENTS.md`, the README and the `folio-latex` skill describe the file and the
  matching rule so an agent can write notes.

### Build metadata

Each entry of a deck build's `frames` gains `label`: the value of `label=` in
the frame's options, or an empty string. The current scan (`_file_frames` in
`deck.py`) only looks at the option list to step over it on the way to a
`{Title}`; it needs a real read of the bracketed list after `\begin{frame}`
and its optional `<...>`: split on commas outside braces, take the `label` key,
strip braces and spaces from its value. This must work with no title group
(`\begin{frame}[label=results]`), with other options (`[plain,label=x]`,
`[label=x,fragile]`) and with a braced value (`[label={a,b}]`). When a build is unmapped
(`mapped: false`, see 006), present mode still shows slides and steps, and the
notes view says notes are unavailable for this build and why.

## Constraints

- Folio is a browser app with a single page (`app/page.tsx`) that picks its
  screen from the project kind. The server accepts only `.tex` and `.bib` as
  editable sources today (`SOURCE_SUFFIXES` in `latex_server.py`); `notes.md`
  is the one exception and only for deck projects.
- Page images already exist per build at several widths (006, 007).
- No new dependencies unless one is clearly needed for the Markdown rendering.

## Left to the builder

- How the slides window is addressed (a query parameter on the existing page or
  a new route) and what the two windows send each other beyond the page number.
- Which page-image width the slides window requests, from the widths the
  server offers (320, 1600, 2400).
- The exact wording of hints and warnings.

## Verification

- `deck.py`: labels are read from frame options in each of the forms listed
  under Build metadata, and ignored inside comments.
- Notes helpers (pure, tested like `lib/line-edits.test.ts`): parsing sections,
  label before title, repeated titles in order, unmatched sections reported,
  text before the first heading ignored.
- Server: `notes.md` is editable in a deck project and refused in a paper
  project; other `.md` files are refused everywhere; a missing `notes.md`
  reads as the template and is created by the first save; a compile and a draft
  of a deck with a `notes.md` do not receive it. The project export already
  takes every non-dot file, so `notes.md` is included without change.
- In a browser, with the starter deck: Present opens the slides window; arrows
  in either window move both; a frame with `\pause` and one with `[<+->]` play
  one step per advance; F goes full screen; End returns to the deck screen with
  the editor as it was.
