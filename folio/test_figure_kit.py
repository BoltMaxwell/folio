"""The figure kits: the same foliofig.sty and foliocat.sty in every starter deck, and their galleries compiling
offline in each look."""
import shutil
import tempfile
import unittest
from pathlib import Path

from test_deck_starter import build, cache_miss, page_count

ROOT = Path(__file__).resolve().parent
PLAIN = ROOT / 'starter' / 'deck'
DECKS = ROOT / 'starter' / 'decks'  # Personal templates, git-ignored; absent in a fresh clone.
LOOKS = [PLAIN, *sorted(p for p in (DECKS.iterdir() if DECKS.is_dir() else []) if (p / 'main.tex').is_file())]
GALLERY = ROOT / 'starter' / 'figure-gallery.tex'
CATEGORY = ROOT / 'starter' / 'category-gallery.tex'
CATEGORY_MACROS = ('wbox wouter wloop corolla polybox polyside polymap polyloop interface socket capsule '
                   'figzoom').split()
ICONS = ('flask pages robot person gear funnel bell graph network database plot magnifier chip bulb '
         'field server clock terminal checkbox check cross').split()


class FigureKitTests(unittest.TestCase):
    def test_every_starter_deck_carries_the_same_kit_and_loads_it(self):
        for name in ('foliofig.sty', 'foliocat.sty'):
            kit = (PLAIN / name).read_bytes()
            for look in LOOKS:
                self.assertEqual((look / name).read_bytes(), kit, f'{look.name}/{name}')
        for look in LOOKS:
            main = (look / 'main.tex').read_text()
            self.assertIn('\n\\usepackage{foliofig}', main, look.name)
            self.assertIn('\n% \\usepackage{foliocat}', main, look.name)

    def test_gallery_names_every_icon_the_kit_defines(self):
        kit = (PLAIN / 'foliofig.sty').read_text()
        gallery = GALLERY.read_text()
        for icon in ICONS:
            self.assertIn(f'fig/{icon}/.pic', kit)
            self.assertIn(icon, gallery)
        self.assertEqual(kit.count('/.pic='), len(ICONS))

    def test_category_gallery_uses_every_macro_the_kit_defines(self):
        kit = (PLAIN / 'foliocat.sty').read_text()
        gallery = CATEGORY.read_text()
        for macro in CATEGORY_MACROS:
            self.assertIn('\\newcommand{\\' + macro + '}', kit)
            if macro != 'figzoom':
                self.assertIn('\\' + macro, gallery)

    def gallery_pages(self, look, gallery):
        with tempfile.TemporaryDirectory() as temp:
            deck = Path(temp) / 'deck'
            shutil.copytree(look, deck)
            preamble = (deck / 'main.tex').read_text().split('\\begin{document}')[0]
            preamble = preamble.replace('% \\usepackage{foliocat}', '\\usepackage{foliocat}')
            (deck / 'main.tex').write_text(
                preamble + '\\begin{document}\n' + gallery.read_text() + '\n\\end{document}\n')
            outcome, out = build(deck)
            if cache_miss(outcome):
                self.skipTest('TeX cache is not primed: run scripts/prime_tex_cache.py')
            self.assertEqual(outcome.returncode, 0, outcome.stdout[-2000:] + outcome.stderr[-2000:])
            self.assertEqual((out / 'main.log').read_text(errors='replace').count('Overfull \\vbox'), 0, 'a gallery slide overflows')
            return page_count(out / 'main.pdf')

    def test_galleries_compile_offline_in_every_look(self):
        for look in LOOKS:
            with self.subTest(look=look.name):
                self.assertEqual(self.gallery_pages(look, GALLERY), 7)   # five frames, the last in three steps
                self.assertEqual(self.gallery_pages(look, CATEGORY), 6)  # six frames


if __name__ == '__main__':
    unittest.main()
