import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lorelens.discovery import InstalledGame, epic_names, find_installed_games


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
        self.assertEqual(list(epic_names(folder)), ['Ember Roads'])
        self.assertEqual(list(epic_names(folder / 'missing')), [])

    def test_finds_launchers_without_duplication_from_multiple_registry_views(self):
        with (patch('lorelens.discovery.sys.platform', 'win32'),
              patch('lorelens.discovery.steam_names', return_value=['Ember Roads', 'AION 2', 'Aion 2']),
              patch('lorelens.discovery.epic_names', return_value=['Ember Roads'])):
            self.assertEqual(find_installed_games(), [InstalledGame('AION 2', 'Steam'),
                                                     InstalledGame('Ember Roads', 'Epic'),
                                                     InstalledGame('Ember Roads', 'Steam')])
