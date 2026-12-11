# Portable Distribution Verification

Verified on macOS, 2026-09-11, using a disposable copy with neutral papers and
ports separate from the author's working editor.

- Fresh dependency installation, using the npm lockfile and Python requirements.
- 54 unit/integration tests: source version checks, paper isolation, local Git
  restore, assistant state, objectives, allowlists, and clean ZIP verification.
- Actual MCP stdio initialization and tool calls against a temporary backend.
- Tectonic compilation, Poppler rendering, and forward/inverse SyncTeX.
- Actual neutral starter compilation with cached-only TeX resources. First-time
  setup primes both the font test and the starter's 11-point article resources.
- TypeScript check and frontend production build. The build reports an existing
  large-chunk warning; it completes successfully.
- Chrome browser checks: source left/PDF right, compact warm theme, reasoning
  effort selection, ChatGPT disabled by default, Git history, new-paper creation
  and switching, desktop and mobile layout, and no browser exceptions.
- Archive entries compared byte-for-byte with staging and SHA-256 manifest.
  No working manuscripts, imported reference documents, credentials, runtime
  state, Git history, dependency folders, or generated bundles are included.

No AI requests, remote Git pushes, or new account connections were made for these
tests. Each recipient must authenticate their own accounts. External ChatGPT
tunnel permissions, plan availability, Linux distributions, and native Windows
are not certified by these local checks.

## Repeat the Checks

After setup, from this folder:

```sh
.venv/bin/python -m unittest test_package test_paper_projects test_assistant test_connector test_latex_server test_objectives test_objectives_http test_refine
node --test lib/refine.test.ts
.venv/bin/python scripts/check_native.py
npm run typecheck
npm run build
```

The optional `scripts/check_portable.mjs` uses a separately installed Playwright
package and Google Chrome. Point `FOLIO_TEST_URL` at a disposable neutral instance
and `FOLIO_PLAYWRIGHT_PACKAGE` at Playwright's absolute `package.json` path. It
creates a test paper, so never point it at a working installation.

`scripts/check_present.mjs` is the present-mode run-through (notes 008). It
needs the same `FOLIO_PLAYWRIGHT_PACKAGE`, a current `npm run build` and the
primed TeX cache, but no instance: it starts its own API on a temporary
workspace and `vinext start` on free loopback ports, creates a temporary deck
from the starter, drives both windows in headless Chromium, then stops the
servers and deletes the temporary data, also when interrupted (Ctrl-C or
SIGTERM).
