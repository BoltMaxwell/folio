# Third-party components

The npm lockfile records exact frontend dependencies. Their upstream licenses
remain applicable; dependency installation supplies their package notices.
The app uses React, Vinext/Vite, CodeMirror, Tailwind, Base UI/shadcn-style
components, and Lucide icons. KaTeX 0.19.0 (MIT, https://github.com/KaTeX/KaTeX)
renders maths in the Refine sentence preview. The Python backend uses pypdf and Pillow; the
optional ChatGPT connector uses the MCP Python SDK. Tectonic and
Poppler are separately installed native tools, not bundled binaries.

SyncTeX source is retained from https://github.com/jlaurens/synctex at commit
ded1157dd1e747479c2680da69dff9dc29985561 (TeXLive2026.1). Only the C source,
headers, version file, and LICENSE needed for a local build are included.
See vendor/synctex/LICENSE and copyright notices in those source files for
the MIT license terms. No upstream Git history or sample PDFs
are included. The portable packaging changes do not modify that C source.

No new license is asserted for the app's original code by this packaging task.
The owner should choose one before a public open-source release.

The bundled math-paper-writing skill comes from PredictiveScienceLab's
codex-skills repository and describes Ilias Bilionis's writing conventions:
https://github.com/PredictiveScienceLab/codex-skills/tree/main/skills/math-paper-writing
Its original instructions and attribution are retained. No additional license
is asserted for that material. The OpenAI tunnel client is installed separately
by each recipient from the official release, with that release's own notices.
