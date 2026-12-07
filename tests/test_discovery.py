import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lorelens.discovery import (InstalledGame, epic_names, find_installed_games, steam_fully_installed,
                                steam_libraries)


class TestDiscovery(unittest.TestCase):
    def test_epic_lists_complete_top_level_games_and_skips_bad_manifests(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        game = {'DisplayName': ' Ember Roads ', 'AppCategories': ['public', 'games'], 'bIsApplication': True,
                'bIsIncompleteInstall': False, 'AppName': 'ember', 'MainGameAppName': ''}
        (folder / 'installed.item').write_text(json.dumps(game), encoding='utf-8-sig')
        (folder / 'downloading.item').write_text(json.dumps(game | {'bIsIncompleteInstall': True}), encoding='utf-8')
        (folder / 'dlc.item').write_text(json.dumps(game | {'MainGameAppName': 'another'}), encoding='utf-8')
        (folder / 'tool.item').write_text(json.dumps(game | {'AppCategories': ['applications']}), encoding='utf-8')
        (folder / 'broken.item').write_text('corrupt record', encoding='utf-8')
        (folder / 'game').mkdir()
        (folder / 'here.item').write_text(json.dumps(game | {'DisplayName': 'Here', 'InstallLocation': str(folder / 'game')}),
                                          encoding='utf-8')
        (folder / 'deleted.item').write_text(json.dumps(game | {'DisplayName': 'Gone', 'InstallLocation': str(folder / 'gone')}),
                                             encoding='utf-8')
        self.assertEqual(sorted(epic_names(folder)), ['Ember Roads', 'Here'], 'a deleted install folder is not listed')
        self.assertEqual(list(epic_names(folder / 'missing')), [])

    def test_steam_lists_only_games_its_manifest_marks_fully_installed(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        main, extra = root / 'Steam' / 'steamapps', root / 'Games' / 'steamapps'
        for folder in (main, extra):
            (folder / 'common').mkdir(parents=True)
        library = str(root / 'Games').replace('\\', '\\\\')  # the vdf escapes backslashes
        (main / 'libraryfolders.vdf').write_text(
            '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"%s"\n\t}\n}\n' % library, encoding='utf-8')
        self.assertEqual(steam_libraries(root / 'Steam'), [main, extra])
        self.assertEqual(steam_libraries(None), [])

        def manifest(folder, app_id, flags):
            (folder / f'appmanifest_{app_id}.acf').write_text(
                f'"AppState"\n{{\n\t"appid"\t\t"{app_id}"\n\t"StateFlags"\t\t"{flags}"\n}}\n', encoding='utf-8')

        manifest(main, 1, 4)  # installed
        manifest(main, 2, 6)  # installed, update pending
        manifest(main, 3, 1026)  # download started: the uninstall entry exists, the files do not
        manifest(extra, 4, 4)  # installed in a second library, entry without InstallLocation
        (main / 'appmanifest_5.acf').write_text('not a manifest', encoding='utf-8')
        game = str(main / 'common' / 'Game')
        self.assertTrue(steam_fully_installed('1', game, []))
        self.assertTrue(steam_fully_installed('2', game, []))
        self.assertFalse(steam_fully_installed('3', game, [main, extra]))
        self.assertTrue(steam_fully_installed('4', None, [main, extra]))
        self.assertFalse(steam_fully_installed('5', game, []))
        self.assertFalse(steam_fully_installed('6', game, [main, extra]), 'no manifest: uninstalled')

    def test_finds_launchers_without_duplication_from_multiple_registry_views(self):
        with (patch('lorelens.discovery.sys.platform', 'win32'),
              patch('lorelens.discovery.steam_names', return_value=['Ember Roads', 'AION 2', 'Aion 2']),
              patch('lorelens.discovery.epic_names', return_value=['Ember Roads'])):
            self.assertEqual(find_installed_games(), [InstalledGame('AION 2', 'Steam'),
                                                     InstalledGame('Ember Roads', 'Epic'),
                                                     InstalledGame('Ember Roads', 'Steam')])
