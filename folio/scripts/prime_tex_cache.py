"""Explicit first-time TeX resource download using only a neutral document."""
import subprocess
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from folio_config import executable

with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    mathematical_fonts = r'\(\mathbf{x}+\boldsymbol{\theta}+\mathbb{R}+\mathcal{L}+\sum_i x_i^2\)'
    sizes = ''.join(
        r'{\fontencoding{OT1}\fontfamily{cmr}\fontsize{' + str(size) + '}{' + str(size * 1.3) +
        r'}\selectfont Roman \textbf{Bold} \textit{Italic} ' + mathematical_fonts + r'\par}'
        for size in (5, 6, 7, 8, 9, 10, 11, 12, 14, 17)
    )
    (root / 'warmup.tex').write_text(
        r'\documentclass{article}\usepackage{geometry,amsmath,amssymb,booktabs,hyperref,fix-cm}'
        r'\begin{document}Local editor setup. '
        r'\textbf{Bold text} \textit{Italic text} \texttt{Monospace text}. '
        r'\section{Mathematical font resources}'
        r'\(\mathbf{x}+\boldsymbol{\theta}\in\mathbb{R}^3, '
        r'\mathcal{L}=\sum_{i=1}^{N}\|\mathbf{x}_i\|^2, '
        r'\widetilde{\mathbf{u}},\widehat{I},\nabla\cdot\mathbf{u}, '
        r'\operatorname{diag}(\mathbf{h}),\varepsilon,\mu\mathrm{m}\). '
        r'\[\begin{cases}1,&x=0,\\\frac{1}{1+x^2},&x\ne0.\end{cases}\]'
        r'\begin{tabular}{lc}\toprule Symbol & Value\\\midrule $x$ & 1\\\bottomrule\end{tabular}'
        + sizes + r'\end{document}'
    )
    subprocess.run([executable('tectonic'), '--untrusted', '--synctex', 'warmup.tex'],
                   cwd=root, check=True)
    # Cache the actual starter too, including its document-class size option.
    starter = root / 'starter'
    shutil.copytree(Path(__file__).resolve().parents[1] / 'starter/manuscript', starter)
    subprocess.run([executable('tectonic'), '--untrusted', '--synctex', 'main.tex'],
                   cwd=starter, check=True)
    # And the starter deck, with and without its draft grid, so decks build offline.
    deck = root / 'deck'
    shutil.copytree(Path(__file__).resolve().parents[1] / 'starter/deck', deck)
    subprocess.run([executable('tectonic'), '--untrusted', '--synctex', 'main.tex'],
                   cwd=deck, check=True)
    (deck / 'folio-grid.on').write_text('')
    subprocess.run([executable('tectonic'), '--untrusted', '--synctex', 'main.tex'],
                   cwd=deck, check=True)
    # Each deck template, plus one slide exercising the fonts a deck may reach for later.
    warmup = (r'\begin{frame}{Font warm-up}\textrm{Roman \textbf{bold} \textit{italic} \textbf{\textit{both}}} '
              r'\texttt{mono \textbf{bold}} \textsf{\textbf{bold} \textit{italic} \textbf{\textit{both}}} '
              r'{\tiny t}{\scriptsize s}{\footnotesize f}{\small s}{\large l}{\Large L}{\LARGE L}{\huge h}{\Huge H} '
              r'$\mathbf{x}\mathrm{x}\mathit{x}\mathsf{x}\mathtt{x}\mathcal{L}\mathbb{R}\bm{\theta}\mathfrak{g}\sum\int\prod$ '
              r'{\tiny $\mathbf{x}\bm{\theta}$}{\Large $\mathbf{x}\bm{\theta}\mathrm{x}$}\end{frame}')
    templates = Path(__file__).resolve().parents[1] / 'starter/decks'
    for template in sorted(templates.iterdir()) if templates.is_dir() else []:
        if not (template / 'main.tex').is_file():
            continue
        copy = root / ('template-' + template.name)
        shutil.copytree(template, copy)
        main = (copy / 'main.tex').read_text()
        (copy / 'main.tex').write_text(main.replace(r'\end{document}', warmup + '\n' + r'\end{document}'))
        (copy / 'folio-grid.on').write_text('')
        subprocess.run([executable('tectonic'), '--untrusted', '--synctex', 'main.tex'], cwd=copy, check=True)
    # The figure kits: both galleries in every look, so their TikZ libraries, tikz-cd and
    # fonts are cached even though a new deck leaves foliocat commented out.
    starters = Path(__file__).resolve().parents[1] / 'starter'
    looks = [starters / 'deck'] + [t for t in sorted(templates.iterdir()) if (t / 'main.tex').is_file()]
    galleries = (starters / 'figure-gallery.tex').read_text() + (starters / 'category-gallery.tex').read_text()
    for look in looks:
        copy = root / ('gallery-' + look.name)
        shutil.copytree(look, copy)
        preamble = (copy / 'main.tex').read_text().split(r'\begin{document}')[0]
        (copy / 'main.tex').write_text(preamble.replace(r'% \usepackage{foliocat}', r'\usepackage{foliocat}')
                                       + '\\begin{document}\n' + galleries + '\n\\end{document}\n')
        subprocess.run([executable('tectonic'), '--untrusted', '--synctex', 'main.tex'], cwd=copy, check=True)
print('Starter TeX resources cached. App compilation uses --only-cached.')
