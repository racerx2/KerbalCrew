"""The Python packages the build needs, without pip or venv.

The Windows download carries a full Python with these packages already installed, so nothing happens there.
Elsewhere (Linux) the system Python is used and the packages are fetched once from PyPI into
  <builder>/.packages/<interpreter>-<platform>/
by picking the right wheel for this Python from PyPI's JSON API, checking its sha256 and unpacking it
(a wheel is a zip; installing one is unpacking it). Only the standard library is used here, so this works on
distributions that leave out pip and venv (Ubuntu, Debian).
"""
import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENDORED = os.path.join(HERE, 'wheels')          # pure-Python wheels shipped with the builder (tpk_ar: sdist only on PyPI)

# (PyPI name, import name, version rule). UnityPy is pinned to the version the build was verified with;
# fmod_toolkit/pyfmodex (audio only, imported lazily by UnityPy) and etcpak (texture encoding only) are not needed.
REQUIREMENTS = [
    ('UnityPy', 'UnityPy', '==1.25.4'),
    ('numpy', 'numpy', '<3'),
    ('pillow', 'PIL', '<14'),
    ('lz4', 'lz4', ''),
    ('brotli', 'brotli', ''),
    ('texture2ddecoder', 'texture2ddecoder', '>=1.0.5'),
    ('astc-encoder-py', 'astc_encoder', '>=0.1.12'),
    ('archspec', 'archspec', '>=0.2'),
    ('fsspec', 'fsspec', ''),
    ('attrs', 'attr', ''),
    ('tpk_ar', 'tpk_ar', '==0.2.4'),
]


def target_dir():
    tag = f'{sys.implementation.name}{sys.version_info[0]}{sys.version_info[1]}-{sys.platform}-{platform.machine().lower()}'
    return os.path.join(HERE, '.packages', tag)


RUNTIME_MARKER = 'kerbalcrew-runtime.txt'      # written into the bundled Windows Python: packages already installed


def _signature():
    return '\n'.join(f'{n}{r}' for n, _, r in REQUIREMENTS) + f'\n{sys.version.split()[0]}\n'


def activate():
    """Put the fetched packages first on sys.path (ahead of any system copies). Returns the folder."""
    d = target_dir()
    if os.path.isdir(d):
        if d in sys.path:
            sys.path.remove(d)
        sys.path.insert(0, d)
    return d


def bundled_runtime():
    return os.path.isfile(os.path.join(sys.prefix, RUNTIME_MARKER))


def ready():
    if bundled_runtime():
        return True
    marker = os.path.join(target_dir(), '.complete')
    try:
        return open(marker, encoding='utf-8').read() == _signature()
    except OSError:
        return False


def missing():
    import importlib.util
    return [r for r in REQUIREMENTS if importlib.util.find_spec(r[1]) is None]


# ------------------------------------------------------------------ versions and wheel tags
def _vtuple(v):
    out = []
    for p in v.split('.'):
        if not p.isdigit():
            return None                                       # pre-release / dev / post with letters: skip
        out.append(int(p))
    return tuple(out)


def _ok(v, rule):
    t = _vtuple(v)
    if t is None:
        return False
    if not rule:
        return True
    for op in ('==', '>=', '<'):
        if rule.startswith(op):
            r = _vtuple(rule[len(op):])
            n = max(len(t), len(r))
            a, b = t + (0,) * (n - len(t)), r + (0,) * (n - len(r))
            return {'==': a == b, '>=': a >= b, '<': a < b}[op]
    raise ValueError(rule)


def _platforms():
    plats = ['any']
    machine = platform.machine().lower()
    if sys.platform.startswith('win'):
        plats.append('win_amd64' if sys.maxsize > 2 ** 32 and machine in ('amd64', 'x86_64') else 'win32')
        if machine == 'arm64':
            plats.append('win_arm64')
    elif sys.platform.startswith('linux'):
        arch = {'amd64': 'x86_64', 'arm64': 'aarch64'}.get(machine, machine)
        libc = os.confstr('CS_GNU_LIBC_VERSION') if hasattr(os, 'confstr') else ''
        if libc and libc.startswith('glibc '):
            major, minor = (int(x) for x in libc.split()[1].split('.')[:2])
            if major == 2:
                plats += [f'manylinux_2_{m}_{arch}' for m in range(minor, 4, -1)]
                if minor >= 17:
                    plats.append(f'manylinux2014_{arch}')
                if minor >= 12 and arch in ('x86_64', 'i686'):
                    plats.append(f'manylinux2010_{arch}')
                if minor >= 5 and arch in ('x86_64', 'i686'):
                    plats.append(f'manylinux1_{arch}')
    return set(plats)


def _compatible(filename, plats):
    if not filename.endswith('.whl'):
        return False
    parts = filename[:-4].split('-')
    if len(parts) < 5:
        return False
    pys, abis, pls = parts[-3].split('.'), parts[-2].split('.'), parts[-1].split('.')
    if not any(p in plats for p in pls):
        return False
    if sys.implementation.name != 'cpython':
        return False
    x, y = sys.version_info[:2]
    cp = f'cp{x}{y}'
    for py in pys:
        for abi in abis:
            if abi == 'none' and py in ('py3', f'py{x}{y}', cp, 'py2.py3'):
                return True
            if abi == cp and py == cp:
                return True
            if abi == 'abi3' and py.startswith('cp3') and py[3:].isdigit() and int(py[3:]) <= y:
                return True
    return False


def _pick(name, rule, plats, log):
    url = f'https://pypi.org/pypi/{name}/json'
    with urllib.request.urlopen(url, timeout=60) as r:
        data = json.load(r)
    versions = sorted((v for v in data['releases'] if _ok(v, rule)), key=_vtuple, reverse=True)
    for v in versions:
        files = [f for f in data['releases'][v] if not f.get('yanked') and _compatible(f['filename'], plats)]
        if files:
            return v, files[0]
    raise RuntimeError(f'PyPI has no {name} {rule or ""} wheel for this Python ({sys.version.split()[0]}, '
                       f'{platform.machine()}). Python 3.10 to 3.13 on 64-bit Windows or Linux works.')


def _unpack(whl_path, target):
    with zipfile.ZipFile(whl_path) as z:
        data_dirs = set()
        for info in z.infolist():
            name = info.filename
            top = name.split('/', 1)[0]
            if top.endswith('.data'):
                parts = name.split('/', 2)
                if len(parts) == 3 and parts[1] in ('purelib', 'platlib'):
                    dest = os.path.join(target, parts[2])
                else:
                    continue                                   # scripts, headers, data: not needed
                data_dirs.add(top)
            else:
                dest = os.path.join(target, name)
            dest = os.path.normpath(dest)
            if not dest.startswith(os.path.normpath(target) + os.sep):
                raise RuntimeError(f'unsafe path in {os.path.basename(whl_path)}: {name}')
            if name.endswith('/'):
                os.makedirs(dest, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with z.open(info) as src, open(dest, 'wb') as out:
                shutil.copyfileobj(src, out)


def ensure(log=print):
    """Make the required packages importable, fetching them once if needed. Returns the names fetched."""
    if ready():
        if not bundled_runtime():
            activate()
        return []
    target = target_dir()
    if os.path.isdir(target):
        shutil.rmtree(target)
    log(f'Getting the Python packages the build needs (first run only, about 35 MB) into {target}')
    os.makedirs(target)
    plats = _platforms()
    fetched = []
    with tempfile.TemporaryDirectory(prefix='kerbalcrew_whl_') as tmp:
        for name, mod, rule in REQUIREMENTS:
            vendored = [f for f in (os.listdir(VENDORED) if os.path.isdir(VENDORED) else [])
                        if f.lower().startswith(name.lower().replace('-', '_') + '-') and f.endswith('.whl')]
            if vendored:
                _unpack(os.path.join(VENDORED, vendored[0]), target)
                log(f'  {vendored[0]} (included)')
                fetched.append(name)
                continue
            v, f = _pick(name, rule, plats, log)
            path = os.path.join(tmp, f['filename'])
            log(f"  {name} {v}  ({f['size'] / 1e6:.1f} MB)")
            req = urllib.request.Request(f['url'], headers={'User-Agent': 'KerbalCrew-builder'})
            h = hashlib.sha256()
            with urllib.request.urlopen(req, timeout=120) as r, open(path, 'wb') as out:
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    h.update(chunk)
                    out.write(chunk)
            if h.hexdigest() != f['digests']['sha256']:
                raise RuntimeError(f"download of {f['filename']} was corrupted (sha256 mismatch); run again")
            _unpack(path, target)
            fetched.append(name)
    activate()
    import importlib
    importlib.invalidate_caches()
    still = missing()
    if still:
        raise RuntimeError('could not set up: ' + ', '.join(r[0] for r in still))
    open(os.path.join(target, '.complete'), 'w', encoding='utf-8').write(_signature())
    return fetched
