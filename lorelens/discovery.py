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
# Steam writes the uninstall entry as soon as a download starts. Its app manifest's StateFlags carry bit 4
# (fully installed) only once every file is on disk; a queued or partial download has e.g. 1026 (update started).
STEAM_FULLY_INSTALLED = 4
STEAM_STATE_FLAGS = re.compile(r'"StateFlags"\s+"(\d+)"', re.IGNORECASE)
STEAM_LIBRARY_PATH = re.compile(r'"path"\s+"((?:[^"\\]|\\.)*)"', re.IGNORECASE)


def game_name(value):
    name = ' '.join(value.split()) if isinstance(value, str) else ''
    return name if 1 <= len(name) <= 80 else ''


def read_small(path):
    """Text of a launcher record, or None when it is missing, unreadable or larger than any real record."""
    try:
        with Path(path).open('rb') as record:
            content = record.read(MAX_MANIFEST_BYTES + 1)
    except OSError:
        return None
    return None if len(content) > MAX_MANIFEST_BYTES else content.decode('utf-8', 'replace')


def steam_libraries(steam_path):
    """steamapps folders of every Steam library listed in libraryfolders.vdf."""
    if not steam_path:
        return []
    main = Path(steam_path) / 'steamapps'
    text = read_small(main / 'libraryfolders.vdf') or ''
    # libraryfolders.vdf escapes backslashes: "C:\\Program Files (x86)\\Steam".
    found = [main] + [Path(match.replace('\\\\', '\\')) / 'steamapps' for match in STEAM_LIBRARY_PATH.findall(text)]
    return list(dict.fromkeys(found))


def steam_fully_installed(app_id, install_location, libraries):
    """True only when Steam's app manifest for the game says every file is installed."""
    folders = []
    if isinstance(install_location, str) and install_location.strip():
        game_folder = Path(install_location.strip())
        if game_folder.parent.name.casefold() == 'common':
            folders.append(game_folder.parent.parent)
    folders.extend(libraries)
    for folder in dict.fromkeys(folders):
        text = read_small(folder / f'appmanifest_{app_id}.acf')
        if text is not None:
            match = STEAM_STATE_FLAGS.search(text)
            return bool(match) and int(match[1]) & STEAM_FULLY_INSTALLED != 0
    return False


def registry_text(key, name):
    import winreg

    try:
        value = winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None
    return value if isinstance(value, str) else None


def steam_names():
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as steam:
            libraries = steam_libraries(registry_text(steam, 'SteamPath'))
    except OSError:
        libraries = []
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
                                    name = game_name(registry_text(app, 'DisplayName'))
                                    location = registry_text(app, 'InstallLocation')
                                if name and steam_fully_installed(match[1], location, libraries):
                                    yield name
                        except OSError:
                            continue
            except OSError:
                continue


def epic_names(directory):
    """Complete top-level games from Epic's manifests whose install folder is still on disk."""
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
        location = details.get('InstallLocation')
        if isinstance(location, str) and location.strip() and not Path(location.strip()).is_dir():
            continue  # the folder was deleted without the launcher's uninstall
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
