# overleaf-alt: Folio

This repo holds **Folio**, a local, single-user Overleaf-style LaTeX workspace
unpacked from `folio-app.zip`. Source editor on the left, compiled PDF on the
right, click-to-source SyncTeX, per-paper Git history, and a loopback HTTP API
that lets an agent (Claude Code, Codex, ChatGPT) read and edit the manuscript
safely. Everything runs on `127.0.0.1`; nothing is hosted.

The upstream docs live in `folio/` (`README.md`, `PERSONAL_CONNECTIONS.md`,
`CHATGPT_CONNECTOR.md`, `VERIFICATION.md`, `AGENTS.md`). This file is the
short, machine-specific guide for this checkout, plus how to drive Folio from
Claude Code and how it compares with the latexmk + Skim workflow.

## Layout

```
folio/
  launch_latex_studio.py   starts the API (port 4339) and the UI (port 4338)
  latex_server.py          loopback HTTP API: files, compile, SyncTeX, history
  paper_projects.py        multi-paper routing  (/latex-api/p/<id>/...)
  folio_mcp.py             MCP server (stdio) exposing the same API as tools
  folio.json               initial paper name, papers directory, editable files
  workspace/manuscript/    the default paper ("My Paper")
  papers/<id>/manuscript/  papers created with "New paper" (gitignored)
  starter/manuscript/      neutral template copied into every new paper
  .folio/                  runtime state, logs, build cache, project registry
  .agents/skills/math-paper-writing/   bundled house-style writing skill
```

## Setup (verified on this Mac, 2026-09-14)

Prerequisites: Node 22.13+, Python 3.10+, Git, Tectonic, Poppler. On this
machine everything except Tectonic was already present (Node 24 via nvm,
Homebrew Python 3.14, MacTeX's `synctex`, Poppler's `pdftoppm`).

```sh
brew install tectonic                 # the only missing piece here
cd folio
python3 scripts/setup.py              # check prerequisites only
python3 scripts/setup.py --install    # venv + npm ci + prime TeX cache + native check
```

Setup creates `folio/.venv`, runs `npm ci`, downloads the TeX resources the
starter needs, and compiles a test document. It touches nothing outside
`folio/`. Rerun with `--install` if a dependency goes missing.

## Run

```sh
cd folio
.venv/bin/python launch_latex_studio.py            # opens http://127.0.0.1:4338/
.venv/bin/python launch_latex_studio.py --no-browser
```

Keep that terminal open; Ctrl-C stops both servers. Logs are in
`folio/.folio/logs/{api,interface}.log`. To run a second copy or avoid a port
clash, set `FOLIO_FRONTEND_PORT` and `FOLIO_API_PORT` (they must differ).

## Using the editor

- **Files.** The file picker shows the allowlisted sources from `folio.json`:
  `main.tex`, `manuscript.tex`, `materials_and_methods.tex`, `results_body.tex`,
  `references.bib`, `methods_references.bib`. Only these are editable in the UI
  and through the API. Add other names to `folio.json` before launch; they must
  be `.tex` or `.bib`, and `main.tex` must stay.
- **Save and compile.** Edits autosave about a second after you stop typing.
  Saving does not compile. Press ⌘↵ or click **Recompile**. Tectonic runs with
  `--only-cached --untrusted`, so a package that was never downloaded fails the
  build; the last good PDF is kept and the error log is shown.
- **Navigation.** Click a paragraph or equation in the PDF to jump to its
  source line (inverse SyncTeX). Line numbers are remapped if you edited since
  the last build. Forward search highlights the PDF from the cursor.
- **Version history.** Every save is a local Git commit inside the paper's
  `manuscript/` directory, authored `Folio <folio@localhost>`. The **Version
  history** panel restores any file from any commit as a new commit. Nothing
  is pushed; to back up, add your own private remote (see
  `folio/PERSONAL_CONNECTIONS.md`).
- **New paper.** The toolbar's **New paper** copies `starter/manuscript` into
  `papers/<16-hex-id>/manuscript`, registers it in `.folio/projects.json`, and
  opens it at `/?project=<id>`. Each paper has its own Git history, build
  cache, conversations, and objectives.
- **Figures and references.** `manuscript/figures/` holds PNG/JPEG/PDF/EPS
  files; the UI can upload and format them. The references pane resolves a DOI
  to a BibTeX entry.
- **Journal templates.** Drop the journal's `.cls`/`.sty`/`.bst` into the
  paper's `manuscript/` folder and update `main.tex`. New packages may need a
  one-off `tectonic` run outside the app to populate the cache.
- **Objectives** is a per-paper checklist board. **Document chat** is a Codex
  session over the current paper (needs `codex login`, optional). The
  **ChatGPT** panel is an OpenAI-tunnel bridge to the MCP server (optional,
  off by default).

## Driving Folio from Claude Code

The global skill `~/.claude/skills/folio-latex/` is the reference. Its helper
`scripts/folio.py` wraps the API and needs only the system `python3`:

```sh
F=~/.claude/skills/folio-latex/scripts/folio.py
python3 $F projects                                   # ids and names
python3 $F read  -p <id> manuscript.tex               # content + version hash
python3 $F edit  -p <id> manuscript.tex --find 'old' --replace 'new'
python3 $F compile -p <id> --wait                     # blocks; nonzero on LaTeX error
python3 $F page  -p <id> 1 -o /tmp/p1.png             # render a page to look at
python3 $F forward -p <id> manuscript.tex 12          # line -> page/x/y
python3 $F history -p <id> manuscript.tex             # Git log for the file
```

Why go through the API instead of editing files on disk: the API does an
optimistic version check so it never clobbers text sitting unsaved in the
browser, and it takes the Git snapshot that the Version history panel relies
on. The browser polls every two seconds and picks up API saves automatically.

**Raw API** (all on `http://127.0.0.1:4339/latex-api/`, prefix
`p/<id>/` to target a non-default paper; POSTs need header
`X-Folio-Write: 1` and JSON bodies):

| Method | Path | Purpose |
|---|---|---|
| GET | `projects` | list papers |
| GET | `status` | building flag, error, log tail, `latest` build metadata |
| GET | `file?path=` | `{path, content, version}` |
| POST | `file` | `{path, content, version}` save with version check |
| POST | `compile` | start a build (async; poll `status`) |
| GET | `build/<id>/page/<n>.png` | rendered page (2400 px wide) |
| GET | `build/<id>/manuscript.pdf` | the PDF |
| GET | `forward?build=&path=&line=` | SyncTeX source to PDF |
| GET | `inverse?build=&page=&x=&y=` | SyncTeX PDF to source (x, y in 0..1) |
| GET | `history?path=` | Git log; POST `history/restore` restores |
| GET | `export` | zip of the manuscript folder |

**MCP option.** `folio/folio_mcp.py` is a stdio MCP server with
`folio_context`, `folio_read_source`, `folio_view_figure`, `folio_view_page`,
and `folio_propose_edit`. It only works when the paper's ChatGPT panel toggle
"Allow ChatGPT manuscript access" is on (the connector is what the MCP calls
into), and it has no compile tool, so the CLI helper above is the more
complete route. To attach it anyway:

```sh
claude mcp add folio -- /Users/boltm/dev/overleaf-alt/folio/.venv/bin/python /Users/boltm/dev/overleaf-alt/folio/folio_mcp.py
```

## Folio versus latexmk + Skim

The Skim workflow (used in `surrogate-skill-paper` and
`decomposing-harness-paper`): Claude edits `.tex` files in a normal Git repo,
`make watch` runs `latexmk -pvc`, and Skim auto-reloads the PDF. Folio replaces
the viewer and the build loop with a browser app and adds an API. They solve
overlapping but different problems.

| | latexmk + Skim | Folio |
|---|---|---|
| Editing surface | any editor, plain files | CodeMirror in the browser, allowlisted files only |
| Build | full TeX Live, latexmk, any engine, any package | Tectonic, cached packages only, `main.tex` fixed root |
| Preview | Skim, auto-reload on PDF change | in-page PDF, manual ⌘↵ or API compile |
| SyncTeX | Skim ⇄ editor (⌘-click) | click PDF ⇄ source, plus HTTP endpoints an agent can call |
| Agent access | file edits + shell `make` | HTTP/MCP with version check, unique-passage edits, page PNGs |
| History | your own Git repo and commits | automatic per-save commits, restore panel |
| Multi-paper | one repo per paper | many papers in one app, switch in the toolbar |
| Collaboration | Git remote | none built in (still local Git) |
| Extra tooling | none | objectives board, figure formatter, DOI lookup, Codex/ChatGPT panes |

**Use latexmk + Skim when**

- The paper needs a journal or conference class, biblatex/biber, minted,
  TikZ externalization, or any package outside Tectonic's cache. Full TeX Live
  is already installed here and just works.
- The repo has its own `Makefile`, CI, `AGENTS.md` rules, and collaborators
  pulling from GitHub. Folio's auto-commits would litter that history.
- You want the agent to see the PDF as a file and run whatever checks it
  likes (chktex, pdftotext, custom scripts) without an app in the loop.
- You are already in an editor with LaTeX tooling (VS Code + LaTeX Workshop).

**Use Folio when**

- You want an Overleaf-like single window for a solo paper: type, ⌘↵, read.
- An agent should edit the paper while you are also typing in it. Folio's
  version check refuses stale writes and surfaces conflicts instead of
  silently overwriting either side.
- You want the agent to *look at the rendered page* it just changed. The
  page-PNG endpoint plus SyncTeX forward search give it "compile, render the
  page containing line N, inspect" without Skim, AppleScript, or pdftoppm
  glue.
- You want every agent edit recorded and revertible from a UI, with no
  chance of an accidental push.
- You want to give a browser-only model (ChatGPT via tunnel, or a WebMCP-
  aware browser) scoped access to the manuscript.

**Does it replace Skim for agentic writing?** For a new solo paper that fits
the article class and standard packages, yes, and the experience is better:
the agent compiles and reads its own output through one API and you watch
the PDF update in the browser. For the existing GitHub-backed paper repos
with full-TeX-Live builds, keep latexmk + Skim; Folio's fixed file allowlist
and cached-only Tectonic would fight the existing setup. The two can coexist:
Folio for drafting, then export the zip into the paper repo for the final
journal build.

## Troubleshooting

- Stopping Folio from a script: send SIGINT, not SIGTERM. `pkill -INT -f
  launch_latex_studio.py` triggers the launcher's cleanup; a plain `kill`
  leaves the API and UI processes running on 4338/4339 (find them with
  `lsof -nP -iTCP:4339 -sTCP:LISTEN`).
- `Port 4338/4339 is occupied`: another Folio (or the dev server) is running.
  Stop it or set `FOLIO_FRONTEND_PORT`/`FOLIO_API_PORT`.
- `Run npm ci first`: setup did not finish; rerun `scripts/setup.py --install`.
- Build fails on a missing `.sty`: Tectonic runs cached-only. Compile the
  document once by hand with `tectonic --untrusted main.tex` in a copy of the
  manuscript folder to download the package, then recompile in Folio.
- `Another window changed this file`: the browser and an agent both saved.
  Reload the file in the browser (the API save won) or re-read before writing.
- The MCP tools return "connector is paused": flip the ChatGPT toggle on for
  that paper.
- Verify the whole install with the commands in `folio/VERIFICATION.md`.
