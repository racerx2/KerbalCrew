"""Read the Kerbal head parts out of the player's own KSP install (KSP 1.12.x, sharedassets0.assets) with UnityPy.

The heads are the IVA Kerbals kerbalMale and kerbalFemale: the Kerbals of the crew portraits, rigged for the
facial-expression clips (kspface.py) that KSP plays on them.

For each prefab this writes, into a scratch folder, exactly what the build needs:
  meta.json       the prefab's transform hierarchy (Unity space, raw local TRS) and, per skinned part,
                  its bones, materials, shader colours and texture names
  <part>.npz      vertices, normals, uv0, tangents, bone weights/indices, triangle indices, bind poses
  <texture>.png   the textures the parts' materials use
  faces.json      the KSP facial expressions as face-bone poses (kspface.py)
Nothing here is copied anywhere else: the scratch folder is deleted when the build finishes.
"""
import json
import os
import numpy as np

MALE_PREFAB = 'kerbalMale'
FEMALE_PREFAB = 'kerbalFemale'
MALE_PARTS = ['headMesh01', 'eyeballLeft', 'eyeballRight', 'pupilLeft', 'pupilRight', 'upTeeth01', 'upTeeth02', 'tongue']
G = 'mesh_female_kerbalAstronaut01_kerbalGirl_mesh_'
FEMALE_PARTS = [G + x for x in ('polySurface51', 'eyeballLeft', 'eyeballRight', 'pupilLeft', 'pupilRight',
                                'upTeeth01', 'downTeeth01', 'pCube1')]


def find_assets_file(data_dir, prefab=FEMALE_PREFAB):
    """The Unity asset file holding the Kerbal prefabs: sharedassets0.assets in KSP 1.12.5; if another
    KSP build moved them, the first .assets file whose bytes contain the prefab name."""
    names = ['sharedassets0.assets'] + sorted(f for f in os.listdir(data_dir)
                                              if f.endswith('.assets') and f != 'sharedassets0.assets')
    needle = prefab.encode('ascii')
    import mmap
    for n in names:
        p = os.path.join(data_dir, n)
        try:
            with open(p, 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
                if m.find(needle) != -1:
                    return p
        except (OSError, ValueError):
            continue
    raise RuntimeError(f"No KSP asset file in {data_dir} contains '{prefab}'. This builder needs KSP 1.12.x.")


def load_env(assets_file):
    import UnityPy
    return UnityPy.load(assets_file)


def _find_prefab(env, prefab):
    """The prefab root: a GameObject of that name whose Transform has no parent and which carries the Animator."""
    found = []
    for o in env.objects:
        if o.type.name != 'GameObject' or o.peek_name() != prefab:
            continue
        g = o.read()
        comps = {c.component.deref().type.name: c.component for c in g.m_Component}
        tr = comps.get('Transform')
        if tr is None or 'Animator' not in comps:
            continue
        father = tr.read().m_Father
        if father is not None and father.path_id:
            continue
        found.append(g)
    if len(found) != 1:
        raise RuntimeError(f"KSP prefab '{prefab}' was not found exactly once ({len(found)}). "
                           "This builder needs KSP 1.12.x (base game).")
    return found[0]


def extract(env, prefab, outdir, wanted, log=print):
    from UnityPy.helpers.MeshHelper import MeshHandler
    from . import kspface
    os.makedirs(outdir, exist_ok=True)
    go = _find_prefab(env, prefab)

    def comp(g, tname):
        for c in g.m_Component:
            r = c.component.deref()
            if r.type.name == tname:
                return r.read(), r.path_id
        return None, None

    root_tr, root_id = comp(go, 'Transform')
    nodes = {}

    def walk(t, tid, parent, prefix):
        g = t.m_GameObject.read()
        lp, lr, ls = t.m_LocalPosition, t.m_LocalRotation, t.m_LocalScale
        nodes[tid] = {'name': g.m_Name, 'parent': parent, 'path': prefix + g.m_Name,
                      't': [lp.x, lp.y, lp.z], 'r': [lr.x, lr.y, lr.z, lr.w], 's': [ls.x, ls.y, ls.z],
                      'active': bool(g.m_IsActive)}
        for ch in t.m_Children:
            walk(ch.read(), ch.path_id, tid, prefix + g.m_Name + '/')
    walk(root_tr, root_id, None, '')

    def mat_info(m):
        props = m.m_SavedProperties
        tex = {}
        for k, te in props.m_TexEnvs:
            name = k if isinstance(k, str) else getattr(k, 'name', str(k))
            if te.m_Texture and te.m_Texture.path_id:
                try:
                    t = te.m_Texture.read()
                    fn = f'{t.m_Name}.png'
                    if not os.path.exists(os.path.join(outdir, fn)):
                        t.image.save(os.path.join(outdir, fn))
                    tex[name] = {'texture': t.m_Name, 'scale': [te.m_Scale.x, te.m_Scale.y],
                                 'offset': [te.m_Offset.x, te.m_Offset.y], 'w': t.m_Width, 'h': t.m_Height,
                                 'format': str(t.m_TextureFormat)}
                except Exception as e:
                    tex[name] = {'error': str(e)}
        cols = {(k if isinstance(k, str) else str(k)): [v.r, v.g, v.b, v.a] for k, v in props.m_Colors}
        floats = {(k if isinstance(k, str) else str(k)): v for k, v in props.m_Floats}
        sh = m.m_Shader.read().m_ParsedForm.m_Name if m.m_Shader and m.m_Shader.path_id else None
        return {'name': m.m_Name, 'shader': sh, 'textures': tex, 'colors': cols, 'floats': floats}

    def find_smrs(t):
        g = t.m_GameObject.read()
        s, _ = comp(g, 'SkinnedMeshRenderer')
        if s is not None:
            yield g.m_Name, s
        for ch in t.m_Children:
            yield from find_smrs(ch.read())

    meta = {'prefab': prefab, 'nodes': {str(k): v for k, v in nodes.items()}, 'smrs': []}
    for gname, s in find_smrs(root_tr):
        if gname not in wanted:
            continue
        m = s.m_Mesh.read()
        h = MeshHandler(m)
        h.process()
        arr = {'pos': np.array(h.m_Vertices, np.float32).reshape(-1, 3)}
        if h.m_Normals:
            arr['nrm'] = np.array(h.m_Normals, np.float32).reshape(-1, 3)
        if h.m_UV0:
            arr['uv0'] = np.array(h.m_UV0, np.float32).reshape(-1, 2)
        if h.m_Tangents:
            arr['tan'] = np.array(h.m_Tangents, np.float32).reshape(-1, 4)
        if h.m_BoneWeights:
            arr['bw'] = np.array(h.m_BoneWeights, np.float32).reshape(-1, 4)
            arr['bi'] = np.array(h.m_BoneIndices, np.int32).reshape(-1, 4)
        subs = [{'firstIndex': sm.firstByte // (2 if m.m_IndexFormat == 0 else 4), 'indexCount': sm.indexCount,
                 'topology': sm.topology} for sm in m.m_SubMeshes]
        arr['indices'] = np.array(h.m_IndexBuffer, np.int32)
        arr['bindposes'] = np.array([[bp.e00, bp.e01, bp.e02, bp.e03, bp.e10, bp.e11, bp.e12, bp.e13, bp.e20, bp.e21,
                                      bp.e22, bp.e23, bp.e30, bp.e31, bp.e32, bp.e33] for bp in m.m_BindPose],
                                    np.float32).reshape(-1, 4, 4)
        np.savez(os.path.join(outdir, f'{gname}.npz'), **arr)
        mats = [mat_info(pm.read()) for pm in s.m_Materials if pm.path_id]
        meta['smrs'].append({'go': gname, 'mesh': m.m_Name, 'bones': [str(b.path_id) for b in s.m_Bones],
                             'root': str(s.m_RootBone.path_id) if s.m_RootBone else None, 'submeshes': subs,
                             'materials': mats, 'vcount': int(arr['pos'].shape[0]), 'enabled': bool(s.m_Enabled)})
    missing = [w for w in wanted if w not in {x['go'] for x in meta['smrs']}]
    if missing:
        raise RuntimeError(f"KSP prefab '{prefab}' is missing parts {missing}. This builder needs KSP 1.12.x.")
    json.dump(meta, open(os.path.join(outdir, 'meta.json'), 'w'), indent=1)
    kspface.extract_faces(env, go, outdir, log)
    return meta


def extract_all(data_dir, workdir, log=print):
    assets = find_assets_file(data_dir)
    log(f'  loading {os.path.basename(assets)} from KSP (this takes a little while)...')
    env = load_env(assets)
    log(f'  male head from prefab {MALE_PREFAB}')
    extract(env, MALE_PREFAB, os.path.join(workdir, 'male'), MALE_PARTS, log)
    log(f'  female head from prefab {FEMALE_PREFAB}')
    extract(env, FEMALE_PREFAB, os.path.join(workdir, 'female'), FEMALE_PARTS, log)
