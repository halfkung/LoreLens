import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class InstalledGame:
    name: str
    launcher: str


STEAM_ENTRY = re.compile(r'Steam App ([0-9]+)', re.IGNORECASE)
# Steam also registers shared redistributables and utility software in this key format.
STEAM_UTILITIES = {'228980', '431960', '4484970', '629520', '993090'}
UNINSTALL_KEY = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'
MAX_MANIFEST_BYTES = 1024 * 1024


def game_name(value):
    name = ' '.join(value.split()) if isinstance(value, str) else ''
    return name if 1 <= len(name) <= 80 else ''


def steam_names():
    import winreg

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            access = winreg.KEY_READ | view
            try:
                with winreg.OpenKey(hive, UNINSTALL_KEY, access=access) as registry:
                    for index in range(winreg.QueryInfoKey(registry)[0]):
                        try:
                            key = winreg.EnumKey(registry, index)
                            match = STEAM_ENTRY.fullmatch(key)
                            if match and match[1] not in STEAM_UTILITIES:
                                with winreg.OpenKey(registry, key, access=access) as app:
                                    name = game_name(winreg.QueryValueEx(app, 'DisplayName')[0])
                                    if name:
                                        yield name
                        except OSError:
                            continue
            except OSError:
                continue


def epic_names(directory):
    try:
        manifests = list(directory.glob('*.item'))
    except OSError:
        return
    for path in manifests:
        try:
            with path.open('rb') as record:
                content = record.read(MAX_MANIFEST_BYTES + 1)
            if len(content) > MAX_MANIFEST_BYTES:
                continue
            details = json.loads(content.decode('utf-8-sig'))
        except (OSError, UnicodeError, ValueError):
            continue
        if not isinstance(details, dict) or details.get('bIsIncompleteInstall') is True:
            continue
        categories = details.get('AppCategories')
        if not isinstance(categories, list) or 'games' not in categories or details.get('bIsApplication') is not True:
            continue
        if details.get('MainGameAppName') not in (None, '', details.get('AppName')):
            continue
        name = game_name(details.get('DisplayName'))
        if name:
            yield name


def find_installed_games():
    if sys.platform != 'win32':
        return []
    epic = Path(os.environ.get('PROGRAMDATA', r'C:\ProgramData')) / 'Epic' / 'EpicGamesLauncher' / 'Data' / 'Manifests'
    results = {}
    for launcher, names in (('Steam', steam_names()), ('Epic', epic_names(epic))):
        for name in names:
            results.setdefault((name.casefold(), launcher), InstalledGame(name, launcher))
    return [results[key] for key in sorted(results)]
