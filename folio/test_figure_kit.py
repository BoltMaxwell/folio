"""The figure kit: one foliofig.sty in every starter deck, and its gallery compiling offline in each look."""
import shutil
import tempfile
import unittest
from pathlib import Path

from test_deck_starter import build, cache_miss, page_count

ROOT = Path(__file__).resolve().parent
PLAIN = ROOT / 'starter' / 'deck'
LOOKS = [PLAIN, *sorted(p for p in (ROOT / 'starter' / 'decks').iterdir() if (p / 'main.tex').is_file())]
GALLERY = ROOT / 'starter' / 'figure-gallery.tex'
ICONS = ('flask pages robot person gear funnel bell graph network database plot magnifier chip bulb '
         'field server check cross').split()


class FigureKitTests(unittest.TestCase):
    def test_every_starter_deck_carries_the_same_kit_and_loads_it(self):
        kit = (PLAIN / 'foliofig.sty').read_bytes()
        for look in LOOKS:
            self.assertEqual((look / 'foliofig.sty').read_bytes(), kit, look.name)
            self.assertIn('\\usepackage{foliofig}', (look / 'main.tex').read_text(), look.name)

    def test_gallery_names_every_icon_the_kit_defines(self):
        kit = (PLAIN / 'foliofig.sty').read_text()
        gallery = GALLERY.read_text()
        for icon in ICONS:
            self.assertIn(f'fig/{icon}/.pic', kit)
            self.assertIn(icon, gallery)
        self.assertEqual(kit.count('/.pic='), len(ICONS))

    def test_gallery_compiles_offline_in_every_look(self):
        for look in LOOKS:
            with self.subTest(look=look.name), tempfile.TemporaryDirectory() as temp:
                deck = Path(temp) / 'deck'
                shutil.copytree(look, deck)
                preamble = (deck / 'main.tex').read_text().split('\\begin{document}')[0]
                (deck / 'main.tex').write_text(
                    preamble + '\\begin{document}\n' + GALLERY.read_text() + '\n\\end{document}\n')
                outcome, out = build(deck)
                if cache_miss(outcome):
                    self.skipTest('TeX cache is not primed: run scripts/prime_tex_cache.py')
                self.assertEqual(outcome.returncode, 0, outcome.stdout[-2000:] + outcome.stderr[-2000:])
                self.assertEqual(page_count(out / 'main.pdf'), 7)  # five frames, the last revealed in three steps


if __name__ == '__main__':
    unittest.main()
