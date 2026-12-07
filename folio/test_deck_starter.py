from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from folio_config import executable
from latex_server import MISSING_PACKAGE

ROOT = Path(__file__).resolve().parent
STARTER = ROOT / 'starter' / 'deck'
NOT_CACHED = 'Beamer is not in the Tectonic cache; run scripts/prime_tex_cache.py'
WARNING = 'Package foliodeck Warning: placed box leaves the slide'
# Pages per frame in starter/deck/main.tex: title, derivation, two columns,
# reveals (2 \pause steps + 3 list items), placement (\place<2->).
STARTER_STEPS = [1, 1, 1, 5, 2]


def build(source):
    """Compile source/main.tex exactly as Folio does; return (result, outdir)."""
    out = source / 'out'
    out.mkdir(exist_ok=True)
    result = subprocess.run(
        [executable('tectonic'), '--only-cached', '--untrusted', '--synctex', '--keep-logs',
         '--keep-intermediates', '--reruns', '2', '--outdir', str(out), 'main.tex'],
        cwd=source, capture_output=True, text=True)
    return result, out


def cache_miss(result):
    """Package-type files the compiler could not find that the starter does not ship either: a TeX cache miss."""
    return [name for name in MISSING_PACKAGE.findall(result.stdout + result.stderr) if not (STARTER / name).exists()]


def page_text(pdf, page):
    return subprocess.run([executable('pdftotext'), '-f', str(page), '-l', str(page), str(pdf), '-'],
                          capture_output=True, text=True, check=True).stdout


def page_count(pdf):
    info = subprocess.run([shutil.which('pdfinfo') or 'pdfinfo', str(pdf)],
                          capture_output=True, text=True, check=True).stdout
    return int(re.search(r'^Pages:\s+(\d+)', info, re.M).group(1))


class DeckStarterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'deck'
            shutil.copytree(STARTER, source)
            result, _ = build(source)
        if result.returncode and cache_miss(result):
            raise unittest.SkipTest(NOT_CACHED)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name) / 'deck'
        shutil.copytree(STARTER, self.source)

    def compile(self):
        result, out = build(self.source)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return out

    def frame_body(self, body):
        """Replace the starter's frames with one test frame, keeping its preamble."""
        main = (self.source / 'main.tex').read_text()
        preamble = main[:main.index(r'\begin{document}')]
        (self.source / 'main.tex').write_text(
            preamble + '\\begin{document}\n\\begin{frame}\n' + body + '\n\\end{frame}\n\\end{document}\n')

    def test_starter_compiles_offline_with_expected_pages(self):
        out = self.compile()
        frames = re.findall(r'\\headcommand \{\\beamer@framepages \{(\d+)\}\{(\d+)\}\}',
                            (out / 'main.nav').read_text())
        self.assertEqual(len(frames), 5)
        self.assertEqual([int(last) - int(first) + 1 for first, last in frames], STARTER_STEPS)
        self.assertEqual(page_count(out / 'main.pdf'), sum(STARTER_STEPS))
        self.assertNotIn(WARNING, (out / 'main.log').read_text())

    def test_place_warns_when_box_leaves_slide(self):
        self.frame_body(r'\place{0.9}{0.5}[0.3]{x}')
        self.assertIn(WARNING, (self.compile() / 'main.log').read_text())
        self.frame_body(r'\place{0.1}{0.1}[0.3]{x}')
        self.assertNotIn(WARNING, (self.compile() / 'main.log').read_text())

    def test_overlay_place_is_absent_on_first_step(self):
        self.frame_body(r'Always here.' '\n' r'\place<2->{0.5}{0.5}{UNIQUEWORD}')
        pdf = self.compile() / 'main.pdf'
        self.assertEqual(page_count(pdf), 2)
        self.assertNotIn('UNIQUEWORD', page_text(pdf, 1))
        self.assertIn('UNIQUEWORD', page_text(pdf, 2))

    def test_grid_only_with_flag_file(self):
        self.frame_body('Grid check.')
        self.assertNotIn('0.5', page_text(self.compile() / 'main.pdf', 1))
        (self.source / 'folio-grid.on').write_text('')
        text = page_text(self.compile() / 'main.pdf', 1)
        for label in ('0.1', '0.5', '0.9'):
            self.assertIn(label, text)


class CacheMissTests(unittest.TestCase):
    """Only a package-type file missing from both the TeX cache and the starter skips the starter tests."""

    def outcome(self, text):
        return subprocess.CompletedProcess([], 1, stdout=text, stderr='')

    def test_missing_cached_package_skips(self):
        self.assertTrue(cache_miss(self.outcome("! LaTeX Error: File `beamer.cls' not found.")))

    def test_other_failures_do_not_skip(self):
        self.assertFalse(cache_miss(self.outcome("! LaTeX Error: File `foliodeck.sty' not found.")))
        self.assertFalse(cache_miss(self.outcome("! LaTeX Error: File `figure.tex' not found.")))
        self.assertFalse(cache_miss(self.outcome('! Undefined control sequence. Reference not found.')))


if __name__ == '__main__':
    unittest.main()
