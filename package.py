"""Release archives for KerbalCrew <version>.

Borea (the KSA content index, RFC 0031/0033/0112) installs a release zip whose single top folder is the
mod folder, named after the listing id and holding mod.toml. KerbalCrew can't ship KSP art, so its mod
download is the unbuilt mod folder with the builder inside:

  KerbalCrew/
    mod.toml        placeholder: name = "KerbalCrew", no assets, so the game loads it as an empty mod
    README.txt      how to build it
    Builder/        the builder (Windows: runtime/ with Python; Linux: wheels/ and the system Python)

  KerbalCrew-<v>.zip          universal: both launchers, runtime/ and wheels/
  KerbalCrew-<v>-windows.zip  Windows only (RFC 0112 platform archive: same root, same mod.toml)
  KerbalCrew-<v>-linux.zip    Linux only

and the standalone builder downloads, for people who don't use a mod manager:
  KerbalCrew-Builder-<v>-Windows.zip, KerbalCrew-Builder-<v>-Linux.zip, KerbalCrew-Builder-<v>-Linux.tar.gz

Zip entries are written by hand: sorted, fixed timestamps (from the source files), Unix modes so the .sh
stays executable where the unzipper honours them, directories listed explicitly.
"""
import hashlib
import os
import sys
import tarfile
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'builder')
STUB = os.path.join(HERE, 'borea')
# the Windows runtime is not in git (about 93 MB): see borea/windows-runtime.txt for what it holds
RT = os.environ.get('KERBALCREW_WIN_RUNTIME', os.path.join(HERE, 'runtime-win'))
COMMON = ['README.txt', 'build_kerbalcrew.py', 'kerbalcrew_gui.py', 'requirements.txt']


def tree(root, rel):
    for d, dirs, files in os.walk(os.path.join(root, rel)):
        dirs[:] = sorted(x for x in dirs if x != '__pycache__')
        for f in sorted(files):
            if f.endswith('.pyc'):
                continue
            p = os.path.join(d, f)
            yield p, os.path.relpath(p, root).replace(os.sep, '/')


def builder_entries(kind):
    """(source path, path inside the builder folder) for 'windows', 'linux' or 'both'."""
    out = []
    if kind in ('windows', 'both'):
        out.append((os.path.join(SRC, 'KerbalCrew Builder.bat'), 'KerbalCrew Builder.bat'))
    if kind in ('linux', 'both'):
        out.append((os.path.join(SRC, 'KerbalCrew Builder.sh'), 'KerbalCrew Builder.sh'))
    out += [(os.path.join(SRC, f), f) for f in COMMON]
    out += list(tree(SRC, 'kerbalcrew'))
    if kind in ('windows', 'both'):
        out += [(p, 'runtime/' + r) for p, r in tree(RT, '.')]
    if kind in ('linux', 'both'):
        out += list(tree(SRC, 'wheels'))
    return out


def mod_entries(kind):
    out = [(os.path.join(STUB, 'mod.toml'), 'KerbalCrew/mod.toml'), (os.path.join(STUB, 'README.txt'), 'KerbalCrew/README.txt')]
    out += [(p, 'KerbalCrew/Builder/' + r) for p, r in builder_entries(kind)]
    return out


def mode_of(rel):
    return 0o755 if rel.endswith('.sh') else 0o644


def write_zip(path, items):
    stamp = lambda p: time.localtime(max(os.path.getmtime(p), 315532800))[:6]
    dirs = {}
    for p, r in items:
        parts = r.split('/')[:-1]
        for i in range(1, len(parts) + 1):
            dirs.setdefault('/'.join(parts[:i]) + '/', p)
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for d in sorted(dirs):
            zi = zipfile.ZipInfo(d, date_time=stamp(SRC))
            zi.create_system = 3
            zi.external_attr = (0o40755 << 16) | 0x10
            z.writestr(zi, b'')
        for p, r in sorted(items, key=lambda x: x[1]):
            zi = zipfile.ZipInfo(r, date_time=stamp(p))
            zi.create_system = 3
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = ((0o100000 | mode_of(r)) << 16)
            with open(p, 'rb') as f:
                z.writestr(zi, f.read(), compresslevel=9)


def write_tar(path, items):
    with tarfile.open(path, 'w:gz') as t:
        for p, r in sorted(items, key=lambda x: x[1]):
            ti = t.gettarinfo(p, r)
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = ''
            ti.mode = mode_of(r)
            with open(p, 'rb') as f:
                t.addfile(ti, f)


def report(path):
    data = open(path, 'rb').read()
    print(f'{os.path.basename(path):42s} {len(data):>11,d}  sha256 {hashlib.sha256(data).hexdigest()}')


def main():
    if len(sys.argv) != 3:
        raise SystemExit('usage: python3 package.py VERSION OUTDIR   (for example 1.3.0 dist)')
    if not os.path.isfile(os.path.join(RT, 'python.exe')):
        raise SystemExit(f'the Windows runtime is not at {RT}; set KERBALCREW_WIN_RUNTIME (see borea/windows-runtime.txt)')
    version, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    made = []
    for kind, suffix in (('both', ''), ('windows', '-windows'), ('linux', '-linux')):
        p = os.path.join(out, f'KerbalCrew-{version}{suffix}.zip')
        write_zip(p, mod_entries(kind))
        made.append(p)
    top = 'KerbalCrew Builder/'
    p = os.path.join(out, f'KerbalCrew-Builder-{version}-Windows.zip')
    write_zip(p, [(s, top + r) for s, r in builder_entries('windows')])
    made.append(p)
    p = os.path.join(out, f'KerbalCrew-Builder-{version}-Linux.zip')
    write_zip(p, [(s, top + r) for s, r in builder_entries('linux')])
    made.append(p)
    p = os.path.join(out, f'KerbalCrew-Builder-{version}-Linux.tar.gz')
    write_tar(p, [(s, top + r) for s, r in builder_entries('linux')])
    made.append(p)
    for p in made:
        report(p)


if __name__ == '__main__':
    main()
