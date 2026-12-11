# Folio

A local LaTeX writing workspace: source on the left, compiled PDF on the right,
with paper-specific review through Codex and Claude, optional ChatGPT access, and Git version history. Each copy uses its owner's accounts.

## Start Here

1. Extract the ZIP into a writable folder. Keep the whole `folio` folder together.
2. Install Node.js 22.13+, Python 3.10+, Git, Tectonic, and Poppler. On macOS with
   Homebrew: `brew install node python git tectonic poppler`. Install Xcode
   Command Line Tools with `xcode-select --install` if no C compiler is available.
   On Linux, use your distribution's tools plus the official Tectonic installer;
   building the bundled SyncTeX source needs a C compiler and zlib development headers.
3. Open a terminal in `folio` and run `python3 scripts/setup.py --install`, or
   double-click **Setup Folio.command** on macOS. This downloads dependencies,
   primes TeX resources, and tests compilation/navigation on a temporary document.
4. Double-click **Open Folio.command**, or run
   `.venv/bin/python launch_latex_studio.py`.
5. Open <http://127.0.0.1:4338/>. Keep the launcher terminal open; Ctrl-C stops it.

No AI account is needed for the editor or PDF compiler. Set up optional accounts
using [Personal Connections](PERSONAL_CONNECTIONS.md). macOS is verified; Linux
uses the same POSIX workflow but has not been tested on every distribution.
Native Windows is not supported; WSL is not verified.

## Papers and Files

The first paper is **My Paper**, a neutral article under `workspace/manuscript`.
The toolbar's **New paper** button creates independent papers under `papers/`.
Each has separate sources, conversations, revisions, and ChatGPT project IDs.
The starter deliberately contains no research, author details, or proprietary
journal files. To use a journal template, add its officially supplied class and
style files to that paper's `manuscript` folder and update `main.tex`.

`folio.json` defines the initial workspace and new-paper directory. Each paper's
editable files come from its own `main.tex`: every `\input`/`\include` (followed
recursively, in document order) plus the `\bibliography` files, labelled by their
first section title. Saving `main.tex` or compiling refreshes the list, so a new
section needs no restart. A `.folio.json` in the paper's `manuscript` folder may
add `extra_files` (edited but not input, such as a macros file) and `labels`
(path to name). The `editable` list in `folio.json` is used only when `main.tex`
inputs nothing. Change the initial-paper name before the first launch;
after launch the local `.folio/projects.json` registry holds project names and
paths. Moving an already-used folder requires updating those absolute registry
paths while Folio is stopped. Do not copy another person's registry.

The compiler uses cached TeX resources with untrusted mode enabled. New packages
may require explicitly downloading additional TeX resources outside the editor.
Compilation errors retain the last successful PDF and do not discard source.

## Slide decks

The **+** button beside the project menu creates a paper or, with **Deck
(slides)** chosen, a slide deck. A deck is a Beamer presentation in `main.tex`
and opens on its own screen: source on the left, the current slide on the right,
a strip of every slide below. Click a slide to jump to its source; moving the
cursor into a frame selects its slide. Saving does not compile; press **⌘↵** or
**Recompile**.

A reveal is written once and becomes one PDF page per click. `\pause` and
`[<+->]` keep the hidden lines' space, so nothing moves between clicks (so do
`\onslide` and `\uncover`; avoid `\only`, which makes the slide jump):

```latex
\begin{frame}{Result}
  The claim.

  \pause
  The evidence, on the next click.

  \pause
  \begin{itemize}[<+->]
    \item Then one item per click.
    \item And the next.
  \end{itemize}
\end{frame}
```

`\place{x}{y}[width]{...}` puts a box with its top-left corner at fractions of
the slide, measured from the top-left; the width is a fraction of the slide
width. Add an overlay to make it appear on a click:

```latex
\place{0.08}{0.25}[0.4]{A box placed by its top-left corner.}
\place<2->{0.55}{0.55}[0.35]{A second box that appears on a click.}
```

A frame with reveals shows `step 2 / 3` beside the slide counter; the arrow keys
and the arrows beside it walk through the clicks. A number on a thumbnail is the
frame's click count, and **!** means its content runs off the slide. Dropping an
image on the deck screen stores it in the deck's `figures/` folder; write the
`\includegraphics{figures/name.png}` yourself. To present elsewhere, download
the PDF and show it full screen in any PDF viewer: each click is the next page.

### Presenting

**Present** (the screen icon beside Download; compile first) opens the slides in
a window of their own, on the slide shown in the slide pane, and turns the deck
tab into the speaker-notes view. Drag the slides window to the projector and
press **F** there to make it full screen; a projector-only talk works the same
with just that window. The slides window shows the compiled pages on black and
nothing else, so a reveal plays one click at a time exactly as in the PDF.
Presenting keeps the build it started with: edits and compiles made meanwhile
show after **End** and a new **Present**, and the notes view says when the
editor is newer than the slides.

Keys work in either window: **→**, **↓**, **Space** and **Page Down** (what a
clicker sends) advance, and so does a click on the slide in the slides window;
**←**, **↑** and **Page Up** go back; the **Home** and **End** keys go to the
first and last page; **F** toggles full screen in the slides window. The notes
view shows the slide number, title, step, the clock and the elapsed time (it
starts on the first move; click it to reset), and a pace clock when the notes
set a time limit (below), then the notes in large type, the
next slide's title, **A-** / **A+** for the text size and the **End** button,
which closes the slides window and returns to the deck screen. If the slides
window is closed or the browser blocks it, the notes view offers **Reopen
slides**. If the deck tab is reloaded during a talk, the slides window keeps
working on its own, and pressing **Present** again reconnects the notes (from
the slide shown in the slide pane).

Speaker notes live in `notes.md` in the deck, shown in the editor's file menu as
**Speaker notes**. It is saved and versioned like the other files but never
compiled. The plain starter ships one with an example section; in a deck without
the file, the first save creates it. One `##` heading per slide, and the text
under it is that slide's notes; anything above the first heading is ignored,
except a line `time: 20` (minutes; `time: 12:30` also works), which sets the
talk's time limit. The limit is split evenly over the slides, and the pace clock
shows how far the elapsed time is past (`+`) or short of (`−`) the moment the
current slide should be finished; it turns red when more than a minute behind. A
line starting `## ` always starts a section, even inside a code fence:

```markdown
Reminders to myself go here.

## Result
Pause after the evidence appears.

- Error bars are one standard deviation over five seeds.

## results-table
Do not read the table out.
```

A heading matches a frame by its Beamer label first, then by its title. The
title is compared as plain text, ignoring case, commands, braces and `$`, so
`## Why L^2 fails` matches `\begin{frame}{Why $L^2$ \emph{fails}}`. A label is
written in the frame's options, `\begin{frame}[label=results-table]{Results}`;
add one when a title is missing, repeated or likely to change. A slide with no
title (the title page, a plain frame) can only get notes through a label. When
several frames share a title, the first section with that heading goes to the
first of them, the second to the second, and so on. A section that matches no
slide is named in a warning line in the notes view, never attached elsewhere.

Notes are light Markdown: paragraphs, `-` and `1.` lists, `**bold**` and
`*italic*`, and inline math as `$...$`. A line with two `$` signs is always
read as math and there is no escape, so write amounts as "5 dollars". The notes
view rereads `notes.md` whenever it regains focus, so notes edited in another
tab show on the next return.

### Deck templates

With **Deck (slides)** chosen, the New dialog offers a **Template** list: the
plain starter, then every folder in `starter/decks/`. A template is a folder
holding `template.json` (`{"name": "Shown name"}`), a `main.tex` of example
slides, and whatever that look needs beside it (a `.sty` file, logo images, a
copy of `foliodeck.sty`), optionally with a `notes.md` of example speaker notes.
Its folder name (lowercase letters, digits, hyphens) is its id. A new deck gets
a copy of the folder, so later changes to a template do not touch existing
decks. Templates are personal: they tend to carry an institution's logo, so
`starter/decks/` is git-ignored and is not included in the packaged Folio. Add
your own folders there. After adding a template, run
`.venv/bin/python scripts/prime_tex_cache.py` once so its fonts and packages are
cached.

### Figure kit

Every starter deck carries `foliofig.sty`: icons and diagram parts drawn with
TikZ, so a schematic is deck source in the deck's own fonts rather than a
pasted image. Each icon is a node, so arrows attach to it by name:

```latex
\begin{tikzpicture}
  \node[icon=flask, caption=Experiments] (exp) at (0,0) {};
  \node[icon=robot, caption=Agent] (agent) at (3,0) {};
  \draw[flow] (exp) -- (agent);
\end{tikzpicture}
```

- **Icons:** `flask pages robot person gear funnel bell graph network database
  plot magnifier chip bulb field server clock terminal checkbox check cross`.
- **Parts:** `flow`, `thin flow`, `dashed flow` (arrows), `block`, `callout`,
  `badge`, `lbl`, `note`, `brace`, `\figpanel{(a)(b)}` (grey panel behind
  nodes), `\codewindow{name}{x,y}{lines}`.
- **Size and colour:** `icon scale=0.6` before `icon=`; `thumbnail=0.35` on a
  `tikzpicture` for a small copy of a whole figure; icons fill with the colour
  `figfill` (`\colorlet{figfill}{...}` for the deck, `icon fill=...` for one).
- **Reveals:** `\onslide<2->{...}` inside the picture.

`starter/figure-gallery.tex` holds five example frames showing all of it;
paste them into any deck to see the kit in that deck's look. The copies of
`foliofig.sty` and `foliocat.sty` are kept identical by `test_figure_kit.py`;
edit the ones in `starter/deck/` and copy them to the templates. A new icon is one
`fig/<name>/.pic` entry, drawn within about 1 cm by 1.2 cm around the origin,
plus its name in the gallery and in the test's list. Existing decks keep the
copy they were created with.

**Category-theory parts** are in `foliocat.sty`, which a new deck carries but
leaves commented out in its preamble (`% \usepackage{foliocat}`); it builds on
`foliofig` and loads `tikz-cd`. `starter/category-gallery.tex` shows each part.

- **Wiring diagrams:** `\wbox{f}{0,0}{$f$}{2}{1}` is a box named `f` with ports
  `f-in1`, `f-in2`, `f-out1`; `\wouter{F}{(f)(g)}{1}{1}` the outer box, with
  ports `F-in1`, `F-out1`; `\draw[wire] (f-out1) to[thru] (g-in1);` a wire;
  `\wloop{g-out1}{f-in1}{0.75}` feedback; `dot` copies a wire; `directed` adds
  an arrow.
- **String diagrams:** `state`, `effect`, `dot`, `discard` and `wbox`. They read
  left to right; `flow up` on the `tikzpicture` turns ports and triangles to
  read bottom to top, as in categorical probability.
- **Polynomials:** `\corolla{p}{0,0}{3}` (root `p`, leaves `p-1`..`p-3`), with
  `fwd` and `bwd` arrows for a lens. **Polyboxes**, as in Niu and Spivak and in
  Reimer and Bilionis: `\polybox{p}{0,0}{directions}{positions}`,
  `\polyside{p}{$p[-]$}{$p(1)$}`, `\polymap{p}{q}{$f_1$}{$f^\sharp$}`,
  `\polyloop{p}{$\sigma$}` for a section, `cell` for coordination-state cells,
  `wavy` for a harness-class arrow, `cell width=30mm` for wide contents.
- **Harness figures:** `\socket{name}{x,y}{icon}{Label}`,
  `\interface{a}{b}{out}{in}` (the paired arrows of $T + B\,y^{O}$),
  `outlined` / `outlined=figgreen` blocks, `tensor`, `\capsule{name}{Title}{(a)(b)}`.
- **Nets and operator diagrams:** `species`, `transition`, `junction`,
  `uwd box`, `var`, `op`; `\figzoom{small}{big}` for a close-up.
- A `tikzcd` inside a frame needs `ampersand replacement=\&` (write `\&`
  between cells) or a `[fragile]` frame.

Decks also compile from cached TeX resources. Setup primes everything the
starter deck uses (`.venv/bin/python scripts/prime_tex_cache.py` repeats it). A
package the deck has not used before, or a misspelt package name, fails with a
message that says so: the script only covers the starters, so fetch a new package
by compiling a copy of the deck's `manuscript` folder once online with
`tectonic --untrusted main.tex`.

## Refine sentence

The **Review** pane takes the PDF's place while it is open; the sparkle button in the
header switches between them, and the button beside the night mode toggle downloads
the last compiled PDF. In the **Review** pane, pick the **Refine sentence** task, select a sentence in the
source, and click **Refine**. Folio sends the whole paragraph as context, with your sentence
marked, and asks for a rewrite of only that sentence. The Sol/Opus/Both toggle
picks the model: Sol runs through the `codex` CLI and Opus through the `claude`
CLI, each using the model ids in `folio.json` under `refine_models`. Both CLIs
must be signed in with your own account; `OPENAI_API_KEY`, `CODEX_API_KEY` and
`ANTHROPIC_API_KEY` are removed from their environment, so an API key in your
shell is never used. A run is stopped after 300 seconds.

The pane shows the old sentence and each model's version, word-diffed. A meaning
guard compares the two and warns when cite keys, labels, numbers or maths
changed; it only warns and never blocks. Nothing is written to the paper until
you click **Apply** on a version. Only the latest round is kept, in
`reviews/refine-latest.json` in the paper's `reviews` folder. The pane can be
dragged wider; the width is remembered per paper.

## Paragraph flow and other review tasks

The **Review** pane has three more tasks, run on your selection, or on the whole
file if nothing is selected. The same Sol/Opus/Both toggle applies, and with Both the
answers appear one under the other. Opus gets read-only file tools, so it can open
the paper's files, figures and any linked research project; like Sol, it cannot change
them. **Paragraph flow** comments on how
paragraphs connect and in what order, without rewriting. **Edit & polish** rewrites
the passage for flow and returns a replacement you compare before applying.
**Review figure** checks a figure already in the paper and proposes a caption.

## Line edits

The **Line edits** button in the header replaces the workspace with a full-screen
review of the open source file. Click **Generate** and Sol, Opus or both read the
file's prose (not the preamble, comments, figures, tables, captions or lists) and
suggest light rewrites of the sentences that read choppy or unclear. Each item shows
the original line with removed words struck through and the suggestion below with
added words highlighted; click the suggestion to accept it, or **Edit** to change it
first. Suggestions that use a colon or semicolon, or whose sentence cannot be found
exactly once in the file, are dropped and counted in the footer. With both models an
item has a Sol/Opus switch. Your choices are kept in the paper's `line-edits` folder
until you submit. **Submit** saves the editor, then applies every accepted sentence
in one save and one history entry, skipping any whose text has changed since
(marked **Text changed**); it never compiles, but offers **Recompile**.
**Regenerate undecided** asks again for the items you have not accepted, and
**Start over** discards the suggestions. A run is stopped after 900 seconds.

## Accounts, Costs, and Privacy

Folio contains no hosted model service, paid API integration, account login,
tunnel key, Git remote, or private manuscript. Codex is optional and requires
your own eligible ChatGPT access; Opus is optional and requires your own signed-in
`claude` CLI. ChatGPT's separate browser conversation can
access a paper through your own private tunnel; it is not embedded in the editor.

Folio does not purchase credits or call a model API with an API key. Your provider's
plan limits, tunnel availability, and charges still apply; this package does not
promise that third-party services are free. Stop setup if a service asks for a
purchase you do not want. Setup downloads public software and TeX dependencies.
AI requests share the relevant manuscript context with the selected service.

ChatGPT access starts **off**. When you enable it, requested edits are applied
automatically with local Git history; stale versions and unsaved drafts are
protected. Sol and Opus propose edits for acceptance. Keep independent backups.
Never expose ports 4338 or 4339 publicly, paste credentials into paper text, or
share your working folder after it contains private content. Generate a clean
distribution using `python3 scripts/package_clean.py /tmp/folio-share-new`.

## Troubleshooting

- `python3 scripts/setup.py` checks native prerequisites without installing or logging in.
- Missing dependencies: rerun setup with `--install`. It never removes a workspace.
- Port in use: choose a different pair, for example
  `FOLIO_FRONTEND_PORT=4348 FOLIO_API_PORT=4349 .venv/bin/python launch_latex_studio.py`.
  Give the same `FOLIO_API_PORT` to the ChatGPT connector terminal.
- Missing tool on PATH: set `FOLIO_TECTONIC`, `FOLIO_PDFTOPPM`, `FOLIO_SYNCTEX`,
  `FOLIO_NODE`, or `FOLIO_CODEX` to the executable, or use `.folio/tool_paths.json`
  for compiler tools. Keep machine-specific settings out of Git.
- Logs are in `.folio/logs`; review and redact them before sharing.
- A failed compile usually names the missing package or LaTeX error. Source is
  preserved. `python scripts/check_native.py` tests the native toolchain separately.

The editor theme, source/PDF split, reasoning-effort selector (default High),
and existing writing tools are included. See [Third-party components](THIRD_PARTY.md)
for upstream notices. This distribution does not assign a new software license.
