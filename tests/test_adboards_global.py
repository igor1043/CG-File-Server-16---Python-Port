from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from server16_py import adboards_catalog as catalog


class GlobalAdboardsTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.ini = self.root / 'adboard.ini'
        self.teams = [1043, 113163]
        self.db = SimpleNamespace(rows=lambda table, fields: (
            [{'teamid': team} for team in self.teams] if table == 'teams' else []))
        for name in ('souza_lima', 'flamengo'):
            asset = self.root / 'boards' / f'adboard_{name}.big'
            asset.parent.mkdir(exist_ok=True)
            asset.write_bytes(name.encode('ascii'))
        for name, value in (('apt_length', 451), ('big_entries', [('0', 0, 1)])):
            mock = patch.object(catalog, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def load(self, text, db=True):
        self.ini.write_text(text, encoding='utf-8')
        return catalog.load_catalog(self.ini, game=self.root, db=self.db if db else None,
                                    require_assets=True)

    def test_general_uses_installed_teams_and_follows_new_database_clubs(self):
        text = '[geral]\npasta=boards\nsouza_lima=auto\n'
        entries, assets, warnings = self.load(text)
        self.assertEqual(entries, [(1043, 'souza_lima', 451), (113163, 'souza_lima', 451)])
        self.assertEqual(len(assets), 1)
        self.assertFalse(warnings)
        self.teams.append(598)
        self.assertEqual({row[0] for row in self.load(text)[0]}, {598, 1043, 113163})

    def test_club_ads_coexist_with_common_ad(self):
        entries, _, _ = self.load('[geral]\npasta=boards\nsouza_lima=auto\n'
                                  '[time:1043]\npasta=boards\nflamengo=auto\n')
        self.assertEqual(set(entries), {(1043, 'souza_lima', 451),
                                        (113163, 'souza_lima', 451), (1043, 'flamengo', 451)})

    def test_same_ad_in_club_and_general_is_not_duplicated(self):
        entries, _, _ = self.load('[geral]\npasta=boards\nsouza_lima=451\n'
                                  '[time:1043]\npasta=boards\nsouza_lima=451\n')
        self.assertEqual(len(entries), 2)

    def test_conflicting_general_and_club_duration_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'durações diferentes'):
            self.load('[geral]\npasta=boards\nsouza_lima=451\n'
                      '[time:1043]\npasta=boards\nsouza_lima=452\n')

    def test_missing_common_asset_keeps_valid_club_entries_and_warns(self):
        entries, _, warnings = self.load('[geral]\npasta=missing\nsouza_lima=auto\n'
                                         '[time:1043]\npasta=boards\nflamengo=auto\n')
        self.assertEqual(entries, [(1043, 'flamengo', 451)])
        self.assertEqual(len(warnings), 1)
        self.assertTrue(warnings[0].startswith('Geral:'))

    def test_general_requires_database_but_disabled_general_does_not(self):
        with self.assertRaisesRegex(ValueError, 'base instalada'):
            self.load('[geral]\npasta=boards\nsouza_lima=auto\n', db=False)
        self.assertEqual(self.load('[geral]\nativo=não\n', db=False), ([], {}, []))

    def test_duplicate_general_section_with_different_case_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'repetida'):
            self.load('[geral]\npasta=boards\n[GERAL]\npasta=boards\n')

    def test_existing_club_only_catalog_still_works(self):
        entries, _, warnings = self.load('[time:1043]\npasta=boards\nflamengo=451\n')
        self.assertEqual(entries, [(1043, 'flamengo', 451)])
        self.assertFalse(warnings)


if __name__ == '__main__':
    unittest.main()
