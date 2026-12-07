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
print('Starter TeX resources cached. App compilation uses --only-cached.')
