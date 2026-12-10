"""Finding the KSA and KSP installs, and KSA's per-user mods folder.

KSA (build 2026.11.25.5949) looks for mods in two places (ModLibrary.PrepareManifest / AddMods,
ContentLoader.TryReadMod):
  <KSA>/Content/<id>/mod.toml
  <Documents>/My Games/Kitten Space Agency/mods/<id>/mod.toml
where <Documents> is .NET's Environment.SpecialFolder.Personal, as the game's own .NET 9 runtime
(System.Private.CoreLib) resolves it:
  Windows      the Documents known folder (FOLDERID_Documents, follows OneDrive redirection)
  Linux        $XDG_DOCUMENTS_DIR if it is absolute, else XDG_DOCUMENTS_DIR from
               ${XDG_CONFIG_HOME:-~/.config}/user-dirs.dirs, else ~/Documents
               (Environment.GetFolderPathCore -> ReadXdgDirectory(home, "XDG_DOCUMENTS_DIR", "Documents"))
  macOS        ~/Documents
"""
import os
import re
import sys

KSA_UNINSTALL_KEY = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\{BA65F5AF-CD20-48A4-A957-410CB9660FF7}_is1'
KSP_STEAM_FOLDER = 'Kerbal Space Program'
KSP_DATA_DIRS = (
    ('KSP_x64_Data',),                                     # Windows 64-bit
    ('KSP_Data',),                                         # Linux, old Windows 32-bit
    ('KSP.app', 'Contents', 'Resources', 'Data'),          # macOS
)


def is_windows():
    return sys.platform.startswith('win')


# ------------------------------------------------------------------ validation
def ksa_ok(path):
    return bool(path) and os.path.isfile(os.path.join(path, 'Content', 'Core', 'CharacterAssets.xml'))


def ksp_data_dir(path):
    """Return KSP's Unity data folder (the one holding sharedassets0.assets) inside a KSP install, or None."""
    if not path:
        return None
    for parts in KSP_DATA_DIRS:
        d = os.path.join(path, *parts)
        if os.path.isfile(os.path.join(d, 'sharedassets0.assets')):
            return d
    return None


# ------------------------------------------------------------------ Documents / mods folder
def _xdg_config(home):
    v = os.environ.get('XDG_CONFIG_HOME')
    return v if v and v.startswith('/') else os.path.join(home, '.config')


def _skip_ws(s, pos):
    while pos < len(s) and s[pos].isspace():
        pos += 1
    return pos


def _path_join(a, b):
    """.NET Path.Join: adds a separator only when neither side has one at the seam."""
    if not a:
        return b
    if not b:
        return a
    if a.endswith('/') or b.startswith('/'):
        return a + b
    return a + '/' + b


def _read_xdg_directory(home, key, fallback):
    """Line-by-line port of System.Environment.ReadXdgDirectory from the .NET 9 runtime KSA ships with."""
    v = os.environ.get(key)
    if v is not None and v.startswith('/'):
        return v
    path = os.path.join(_xdg_config(home), 'user-dirs.dirs')
    if os.access(path, os.R_OK):
        try:
            with open(path, encoding='utf-8', errors='replace') as f:
                for text in f:
                    text = text.rstrip('\r\n')
                    pos = _skip_ws(text, 0)
                    if pos >= len(text) or not text.startswith(key, pos):
                        continue
                    pos = _skip_ws(text, pos + len(key))
                    if pos >= len(text) - 4 or text[pos] != '=':
                        continue
                    pos = _skip_ws(text, pos + 1)
                    if pos < len(text) - 3 and text[pos] == '"':
                        pos += 1
                        rel = False
                        if text.startswith('$HOME/', pos):
                            rel = True
                            pos += len('$HOME/')
                        elif text[pos] != '/':
                            continue
                        end = text.find('"', pos)
                        if end > pos:
                            return _path_join(home, text[pos:end]) if rel else text[pos:end]
        except Exception:
            pass
    return os.path.join(home, fallback)


def documents_folder():
    if is_windows():
        try:
            import ctypes
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [('Data1', wintypes.DWORD), ('Data2', wintypes.WORD), ('Data3', wintypes.WORD),
                            ('Data4', ctypes.c_ubyte * 8)]
            # FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
            fid = GUID(0xFDD39AD0, 0x238F, 0x46AF, (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
            out = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(fid), 0, None, ctypes.byref(out)) == 0:
                path = out.value
                ctypes.windll.ole32.CoTaskMemFree(out)
                if path:
                    return path
        except Exception:
            pass
        return os.path.join(os.path.expanduser('~'), 'Documents')
    home = os.path.expanduser('~') or '/'
    if sys.platform == 'darwin':
        return os.path.join(home, 'Documents')
    return _read_xdg_directory(home, 'XDG_DOCUMENTS_DIR', 'Documents')


def ksa_user_mods_folder():
    return os.path.join(documents_folder(), 'My Games', 'Kitten Space Agency', 'mods')


# ------------------------------------------------------------------ installed through a mod manager
INPLACE_BUILDER_DIR = 'Builder'


def inplace_mod_folder(builder_dir):
    """The KerbalCrew mod folder this builder sits in, when it came as the KerbalCrew mod itself.

    The Borea download is the mod folder KerbalCrew/ with mod.toml at its top and this builder in
    KerbalCrew/Builder/. Borea (or a player unzipping it into a mods folder) puts that folder where
    the game reads mods from, wherever that is - its own instance folder, not necessarily
    Documents/My Games - so the builder builds into the folder it came in. Returns None for the
    standalone builder download."""
    builder_dir = os.path.abspath(builder_dir)
    if os.path.basename(builder_dir) != INPLACE_BUILDER_DIR:
        return None
    mod = os.path.dirname(builder_dir)
    if os.path.basename(mod) != 'KerbalCrew':
        return None
    try:
        text = open(os.path.join(mod, 'mod.toml'), encoding='utf-8').read()
    except OSError:
        return None
    return mod if 'name = "KerbalCrew"' in text else None


# ------------------------------------------------------------------ KSA discovery
def _win_reg_values(key, value, roots_views):
    out = []
    try:
        import winreg
    except ImportError:
        return out
    for root, view in roots_views:
        try:
            with winreg.OpenKey(root, key, 0, winreg.KEY_READ | view) as k:
                v, _ = winreg.QueryValueEx(k, value)
                if v:
                    out.append(v)
        except OSError:
            pass
    return out


def _win_roots():
    import winreg
    return [(winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
            (winreg.HKEY_CURRENT_USER, 0)]


def _shallow_find(roots, test, depth):
    found = []
    seen = set()

    def walk(d, level):
        rd = os.path.realpath(d)
        if rd in seen:
            return
        seen.add(rd)
        if test(d):
            found.append(d)
            return
        if level >= depth:
            return
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False) and not e.name.startswith('.'):
                        walk(e.path, level + 1)
        except OSError:
            pass
    for r in roots:
        if os.path.isdir(r):
            walk(r, 0)
    return found


def find_ksa_candidates(script_dir):
    cands = []
    env = os.environ.get('KSA_DIR')
    if env:
        cands.append(env)
    # the builder unzipped inside (or next to) the game folder
    d = os.path.abspath(script_dir)
    for _ in range(4):
        cands.append(d)
        d = os.path.dirname(d)
    if is_windows():
        try:
            cands += _win_reg_values(KSA_UNINSTALL_KEY, 'InstallLocation', _win_roots())
        except Exception:
            pass
        for var in ('ProgramFiles', 'ProgramW6432', 'ProgramFiles(x86)'):
            if os.environ.get(var):
                cands.append(os.path.join(os.environ[var], 'Kitten Space Agency'))
        if os.environ.get('LOCALAPPDATA'):
            cands.append(os.path.join(os.environ['LOCALAPPDATA'], 'Programs', 'Kitten Space Agency'))
    home = os.path.expanduser('~')
    roots = [os.path.join(home, x) for x in ('Downloads', 'Games', 'Desktop', 'Applications', 'Documents')] + [home]
    if is_windows():
        roots += ['C:\\Games', 'D:\\Games', 'D:\\']
    cands += _shallow_find(roots, ksa_ok, 3)
    out = []
    for c in cands:
        if ksa_ok(c):
            c = os.path.abspath(c)
            if c not in out:
                out.append(c)
    return out


# ------------------------------------------------------------------ KSP discovery
def _steam_roots():
    roots = []
    home = os.path.expanduser('~')
    if is_windows():
        try:
            import winreg
            roots += _win_reg_values(r'Software\Valve\Steam', 'SteamPath', [(winreg.HKEY_CURRENT_USER, 0)])
            roots += _win_reg_values(r'SOFTWARE\Valve\Steam', 'InstallPath',
                                     [(winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
                                      (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY)])
        except Exception:
            pass
        for var in ('ProgramFiles(x86)', 'ProgramFiles'):
            if os.environ.get(var):
                roots.append(os.path.join(os.environ[var], 'Steam'))
    elif sys.platform == 'darwin':
        roots.append(os.path.join(home, 'Library', 'Application Support', 'Steam'))
    else:
        roots += [os.path.join(home, '.local', 'share', 'Steam'), os.path.join(home, '.steam', 'steam'),
                  os.path.join(home, '.steam', 'root'),
                  os.path.join(home, '.var', 'app', 'com.valvesoftware.Steam', '.local', 'share', 'Steam'),
                  os.path.join(home, 'snap', 'steam', 'common', '.local', 'share', 'Steam')]
    return roots


def find_ksp_candidates():
    libs = []
    for root in _steam_roots():
        if not os.path.isdir(root):
            continue
        libs.append(root)
        vdf = os.path.join(root, 'steamapps', 'libraryfolders.vdf')
        try:
            text = open(vdf, encoding='utf-8', errors='replace').read()
            libs += [p.replace('\\\\', '\\') for p in re.findall(r'"path"\s+"([^"]+)"', text)]
        except OSError:
            pass
    cands = []
    env = os.environ.get('KSP_DIR')
    if env:
        cands.append(env)
    cands += [os.path.join(lib, 'steamapps', 'common', KSP_STEAM_FOLDER) for lib in libs]
    home = os.path.expanduser('~')
    if is_windows():
        cands += ['C:\\GOG Games\\Kerbal Space Program',
                  'C:\\Program Files (x86)\\GOG Galaxy\\Games\\Kerbal Space Program',
                  'C:\\Program Files\\GOG Galaxy\\Games\\Kerbal Space Program']
    else:
        cands += [os.path.join(home, 'GOG Games', 'Kerbal Space Program'), os.path.join(home, 'Games', 'Kerbal Space Program')]
    out = []
    for c in cands:
        if ksp_data_dir(c):
            c = os.path.abspath(c)
            if c not in out:
                out.append(c)
    return out
