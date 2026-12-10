"""KerbalCrew builder: makes the KerbalCrew KSA mod on this computer from the player's own KSP and KSA installs.

  python build_kerbalcrew.py [--ksa PATH] [--ksp PATH] [--install-to here|mods|content] [--out DIR]

Steps
  1. read the Kerbal heads out of KSP's sharedassets0.assets (scratch folder, deleted afterwards)
  2. build the two bodies (kitten skeleton + suit with the Kerbal head) and copy the 36 kitten clips
     with the two eye joints added
  3. write the textures, KerbalCrewAssets.xml, mod.toml and README
  4. check the result against the game's rules (validate.py); nothing is installed if a check fails
  5. install it where KSA looks for mods - or, when this builder came inside the KerbalCrew mod folder
     (the Borea download), into that folder, next to the builder
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time

from . import paths

VERSION = '1.3'
BUILT_FOR = '2026.11.25.5949'
MOD_ID = 'KerbalCrew'


def log(msg=''):
    print(msg, flush=True)


def ask(prompt):
    try:
        return input(prompt)
    except EOFError:
        return ''


def clean_path(p):
    p = p.strip().strip('"').strip("'").strip()
    return os.path.abspath(os.path.expanduser(p)) if p else ''


def choose(kind, found, check, interactive):
    if len(found) == 1 or (found and not interactive):
        return found[0]
    if len(found) > 1:
        log(f'Found more than one {kind} install:')
        for i, f in enumerate(found, 1):
            log(f'  {i}. {f}')
        while True:
            a = ask(f'Which one? [1-{len(found)}, Enter = 1]: ').strip()
            if not a:
                return found[0]
            if a.isdigit() and 1 <= int(a) <= len(found):
                return found[int(a) - 1]
    if not interactive:
        return None
    while True:
        a = clean_path(ask(f'Could not find {kind}. Paste (or drag in) its install folder and press Enter: '))
        if not a:
            return None
        if check(a):
            return a
        log(f'  That folder does not look like a {kind} install. Try again, or press Enter to give up.')


def resolve_installs(args, script_dir):
    interactive = sys.stdin is not None and sys.stdin.isatty() and not args.yes
    if args.ksa:
        ksa = clean_path(args.ksa)
        if not paths.ksa_ok(ksa):
            raise SystemExit(f'--ksa {ksa} is not a KSA install (no Content/Core/CharacterAssets.xml).')
    else:
        log('Looking for Kitten Space Agency...')
        ksa = choose('Kitten Space Agency', paths.find_ksa_candidates(script_dir), paths.ksa_ok, interactive)
        if not ksa:
            raise SystemExit('Kitten Space Agency was not found. Run again with --ksa "<KSA folder>".')
    if args.ksp:
        ksp = clean_path(args.ksp)
        if not paths.ksp_data_dir(ksp):
            raise SystemExit(f'--ksp {ksp} is not a KSP install (no KSP_x64_Data or KSP_Data with sharedassets0.assets).')
    else:
        log('Looking for Kerbal Space Program...')
        ksp = choose('Kerbal Space Program', paths.find_ksp_candidates(), lambda p: bool(paths.ksp_data_dir(p)), interactive)
        if not ksp:
            raise SystemExit('Kerbal Space Program was not found. Run again with --ksp "<KSP folder>".')
    return ksa, ksp


def check_imports():
    """The packages come with the Windows download; elsewhere they are fetched once (kerbalcrew.deps)."""
    from . import deps
    try:
        deps.ensure(log)
    except OSError as e:
        raise RuntimeError(f'could not download the Python packages ({e}). Check your internet connection.')
    stubs = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stubs')
    if stubs not in sys.path:
        sys.path.append(stubs)                     # fmod_toolkit stand-in (see stubs/fmod_toolkit)


def is_our_mod(folder):
    try:
        text = open(os.path.join(folder, 'mod.toml'), encoding='utf-8').read()
    except OSError:
        return False
    return 'name = "KerbalCrew"' in text


def install(staging, dest_parent, ksa):
    dest = os.path.join(dest_parent, MOD_ID)
    os.makedirs(dest_parent, exist_ok=True)
    if os.path.exists(dest):
        if not is_our_mod(dest):
            raise SystemExit(f'{dest} exists and is not a KerbalCrew mod folder; not touching it.')
        old = dest + '.old-' + time.strftime('%Y%m%d-%H%M%S')
        try:
            os.replace(dest, old)
        except OSError as e:
            raise SystemExit(f'Could not replace {dest} ({e}). Close KSA and run the builder again.')
        shutil.move(staging, dest)
        shutil.rmtree(old, ignore_errors=True)
        log(f'Replaced the previous KerbalCrew build in {dest}')
    else:
        shutil.move(staging, dest)
        log(f'Installed to {dest}')
    content_copy = os.path.join(ksa, 'Content', MOD_ID)
    if os.path.normcase(os.path.abspath(dest)) != os.path.normcase(os.path.abspath(content_copy)) and os.path.isdir(content_copy):
        log(f'NOTE: {content_copy} also exists. KSA loads the Content copy first, so that one wins.')
    return dest


GENERATED_LIST = '.kerbalcrew-built'
INPLACE_README_NOTE = """
BUILDER
  This folder came from a mod manager (or the KerbalCrew mod download) with the builder
  inside it, in the Builder folder. After a KSP or KSA update, run the builder there again;
  it rebuilds the Kerbals in this same folder. Updating or reinstalling KerbalCrew through
  the mod manager brings back the unbuilt folder, so run the builder again after that too.
"""


def install_here(staging, dest, ksa):
    """Install into the KerbalCrew mod folder the builder itself sits in (the Borea download).

    The folder stays; only what the build makes is swapped in: the previous build's files (listed in
    .kerbalcrew-built) and the placeholder mod.toml and README.txt move aside first, then the new ones
    move in, and the folder's Builder/ is never touched. If anything is in the way the old files are
    put back, so the folder is never left half built."""
    names = sorted(os.listdir(staging))
    if paths.INPLACE_BUILDER_DIR in names:
        raise RuntimeError('internal: the build made a Builder folder')
    previous = []
    try:
        previous = [n.strip() for n in open(os.path.join(dest, GENERATED_LIST), encoding='utf-8') if n.strip()]
    except OSError:
        pass
    outgoing = sorted({n for n in set(previous) | set(names) | {GENERATED_LIST}
                       if n != paths.INPLACE_BUILDER_DIR and os.sep not in n and '/' not in n
                       and os.path.lexists(os.path.join(dest, n))})
    old = os.path.join(dest, '.old-' + time.strftime('%Y%m%d-%H%M%S'))
    os.makedirs(old)
    moved = []
    try:
        for n in outgoing:
            os.replace(os.path.join(dest, n), os.path.join(old, n))
            moved.append(n)
    except OSError as e:
        for n in reversed(moved):
            os.replace(os.path.join(old, n), os.path.join(dest, n))
        shutil.rmtree(old, ignore_errors=True)
        raise SystemExit(f'Could not replace the files in {dest} ({e}). Close KSA and run the builder again.')
    for n in names:
        shutil.move(os.path.join(staging, n), os.path.join(dest, n))
    with open(os.path.join(dest, GENERATED_LIST), 'w', encoding='utf-8') as f:
        f.write('\n'.join(names) + '\n')
    shutil.rmtree(old, ignore_errors=True)
    log(f'Installed to {dest}')
    content_copy = os.path.join(ksa, 'Content', MOD_ID)
    if os.path.isdir(content_copy):
        log(f'NOTE: {content_copy} also exists. KSA loads the Content copy first, so that one wins.')
    return dest


def main(argv=None):
    try:
        return _main(argv)
    except RuntimeError as e:
        log('')
        log(f'ERROR: {e}')
        return 1
    except KeyboardInterrupt:
        log('')
        log('Stopped.')
        return 1


def _main(argv=None):
    ap = argparse.ArgumentParser(description='Build the KerbalCrew KSA mod from your own KSP and KSA installs.')
    ap.add_argument('--ksa', help='Kitten Space Agency install folder (the one containing Content/)')
    ap.add_argument('--ksp', help='Kerbal Space Program install folder')
    ap.add_argument('--install-to', choices=('here', 'mods', 'content'), default=None,
                    help="'here': the KerbalCrew mod folder this builder came in (the default when it came "
                         "inside one, as the Borea download does); 'mods' (the default otherwise): your KSA "
                         "user mods folder, no admin rights needed; 'content': <KSA>/Content/KerbalCrew")
    ap.add_argument('--out', help='only build: write the mod to OUT/KerbalCrew and do not install it')
    ap.add_argument('--yes', action='store_true', help='never ask questions; take the first install found')
    ap.add_argument('--keep-work', action='store_true', help='keep the scratch folder (debugging)')
    args = ap.parse_args(argv)

    log(f'KerbalCrew builder {VERSION} (made for KSA {BUILT_FOR}, KSP 1.12.x)')
    log('')
    check_imports()
    script_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ksa, ksp = resolve_installs(args, script_dir)
    ksp_data = paths.ksp_data_dir(ksp)
    log(f'  KSA: {ksa}')
    log(f'  KSP: {ksp}')
    here = paths.inplace_mod_folder(script_dir)
    target = args.install_to or ('here' if here else 'mods')
    if target == 'here' and not here:
        raise SystemExit('--install-to here: this builder is not inside a KerbalCrew mod folder '
                         '(KerbalCrew/Builder with KerbalCrew/mod.toml). Use --install-to mods.')
    if args.out:
        dest_parent = clean_path(args.out)
        target = 'out'
    elif target == 'here':
        dest_parent = os.path.dirname(here)
    elif target == 'content':
        dest_parent = os.path.join(ksa, 'Content')
    else:
        dest_parent = paths.ksa_user_mods_folder()
    log(f'  Mod goes to: {os.path.join(dest_parent, MOD_ID)}' + ('  (the folder this builder came in)' if target == 'here' else ''))
    if here and target in ('mods', 'content'):
        log(f'  NOTE: this builder came inside {here}; building somewhere else leaves two KerbalCrew folders.')
    log('')

    from . import ksp_extract, bodies, modfiles, validate
    from .gltfio import Gltf
    from .core import CoreInfo
    from .fit import KITTEN_HEAD_M

    core = CoreInfo(ksa)
    work = tempfile.mkdtemp(prefix='kerbalcrew_')
    try:
        log('[1/5] Reading the Kerbal heads from KSP')
        ksp_extract.extract_all(ksp_data, os.path.join(work, 'ksp'), log)

        log('[2/5] Building the bodies and animation clips')
        staging = os.path.join(work, MOD_ID)
        os.makedirs(os.path.join(staging, 'Characters'))
        head_y = bodies.init(core.body_path, os.path.join(work, 'ksp'), core.suit_mesh)
        if abs(head_y - KITTEN_HEAD_M[1]) > 0.001:
            log(f'  WARNING: the kitten head bone sits at {head_y:.4f} m, not {KITTEN_HEAD_M[1]} m as in KSA {BUILT_FOR}. '
                'The heads may sit slightly off.')
        replaced = core.replaced_clips()
        copies = [(cid, p) for cid, p in core.clips if cid not in replaced]
        built = {}
        for sex, s, fn, sub in (('male', 'M', 'KerbalMale.glb', 'Male'), ('female', 'F', 'KerbalFemale.glb', 'Female')):
            rep, rig = bodies.build_body(sex, os.path.join(staging, 'Characters', fn))
            log(f'  {fn}: ' + ', '.join(f'{label} {nv} verts' for label, nv, _ in rep) + f'; {len(rig.bones)} KSP face bones')
            os.makedirs(os.path.join(staging, 'Animations', sub))
            b = {'clips': [], 'faces': [], 'core_ears': {k: core.expression_clips[k][0] for k in ('DegradedEars', 'UnconsciousEars')}}
            for cid, p in copies:
                rel = f'Animations/{sub}/{os.path.basename(p)}'
                bodies.copy_clip(p, os.path.join(staging, rel), rig)
                b['clips'].append((cid, rel))
            faces = json.load(open(os.path.join(work, 'ksp', sex, 'faces.json')))
            b['slots'] = faces['slots']
            for slot, names in faces['slots'].items():
                # one clip per (KSA slot, KSP clip): its template is the kitten clip of that slot
                template = core.clip_path[core.expression_template(slot)]
                for ksp in names:
                    rel = f'Animations/{sub}/KSP_{slot}_{ksp}.glb'
                    bodies.face_clip(template, os.path.join(staging, rel), rig, faces['clips'][ksp]['bones'])
                    b['faces'].append((f'{slot}_{ksp}', rel))
            b['bones'] = len(Gltf(os.path.join(staging, 'Characters', fn)).ksa_skeleton()[1])
            built[s] = b
            log(f'  {sub}: {len(b["clips"])} kitten clips with the Kerbal face rig, {len(b["faces"])} KSP face clips, '
                f'{b["bones"]} bones')

        log('[3/5] Writing textures and KerbalCrewAssets.xml')
        mh, fh, eye, pupil = modfiles.write_textures(os.path.join(work, 'ksp'), staging)
        log(f'  head textures {mh}, {fh}; eye white {eye}; pupil {pupil}')
        modfiles.write_xml(staging, built)
        modfiles.write_mod_toml(staging)
        shutil.copyfile(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mod_readme.txt'),
                        os.path.join(staging, 'README.txt'))
        if target == 'here':
            with open(os.path.join(staging, 'README.txt'), 'a', encoding='utf-8') as f:
                f.write(INPLACE_README_NOTE)

        log('[4/5] Checking the mod')
        errors = validate.validate(staging, [core.xml_path, core.default_xml_path], lambda m: log('  ' + m))
        if errors:
            log('The check found problems, so nothing was installed:')
            for e in errors:
                log('  ' + e)
            return 1
        log('  all checks passed')

        log('[5/5] Installing')
        if target == 'here':
            dest = install_here(staging, here, ksa)
        else:
            dest = install(staging, dest_parent, ksa)
        if target == 'mods':
            ksa_user_dir = os.path.dirname(dest_parent)
            if not os.path.isfile(os.path.join(ksa_user_dir, 'manifest.toml')):
                log(f'NOTE: KSA has not written its settings to {ksa_user_dir} yet. That is normal if you have never')
                log('      started KSA. If you have and KerbalCrew still does not show up, run the builder again with')
                log('      --install-to content')
    finally:
        if args.keep_work:
            log(f'(scratch folder kept: {work})')
        else:
            shutil.rmtree(work, ignore_errors=True)

    log('')
    log('Done.')
    if target == 'here':
        log('Start KSA the way you always do (from your mod manager if it installed KerbalCrew).')
        log('If a "MOD FOUND" popup asks about KerbalCrew, click Enable; KerbalCrew must be on in Settings > Mods.')
    elif not args.out:
        log('Start KSA. When the "MOD FOUND" popup asks about KerbalCrew, click Enable.')
        log('(If you said No before, turn it on in Settings > Mods.)')
    log('This built mod contains Kerbal art from your own KSP copy: keep it for yourself, share the builder instead.')
    return 0
