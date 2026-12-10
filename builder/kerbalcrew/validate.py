"""Static checks of a built KerbalCrew mod against the 5949 loaders.

Mirrors what the game does with the rows: every Ref resolves to a row of the right tag (in the mod or
Core), files exist, body materials named in <Materials> exist, the eye/socket/mask bones exist in the
game's skeleton walk, mesh indices partition the meshes, every clip has its body's exact bone order with
every bone keyed, and each patched Character only uses clips whose Skeleton is its own body.
"""
import os
import xml.etree.ElementTree as ET
import numpy as np
from .gltfio import Gltf
from .glbmath import node_local


def validate(mod, core_xmls, log=print):
    errors = []
    def err(m): errors.append(m)

    ours = ET.parse(os.path.join(mod, 'KerbalCrewAssets.xml')).getroot()
    rows = {}            # (tag, id) -> element
    core_rows = {}
    for p in core_xmls:
        for e in ET.parse(p).getroot():
            core_rows[(e.tag, e.get('Id'))] = e
    patched = set()
    for e in ours:
        key = (e.tag, e.get('Id'))
        if not e.get('Id'):
            err(f'row without Id: {e.tag}')
        if e.get('Modify'):
            if e.get('Modify') != 'Patch': err(f'unexpected verb {key}')
            if key not in core_rows: err(f'Patch target missing in Core: {key}')
            patched.add(key)
            continue
        if key in rows: err(f'duplicate row {key}')
        if key in core_rows: err(f'collides with Core row {key}')
        rows[key] = e
        # nested Id/Parent/Abstract are refused by ContentPrePass.ReportMisusedBelow
        for sub in e.iter():
            if sub is not e and any(a in sub.attrib for a in ('Id', 'Parent', 'Abstract')):
                err(f'nested reserved attribute in {key}: {sub.tag}')

    def defined(tag, rid):
        return (tag, rid) in rows or (tag, rid) in core_rows

    # Ref -> expected row tag, per element name and the reader that owns it
    REF_TAG = {
        'Source': 'File', 'Skeleton': 'GltfFile', 'Diffuse': 'Texture', 'Normal': 'Texture', 'AoRoughMetal': 'Texture',
        'CharacterBodyMaterial': 'PbrMaterial', 'CharacterHeadMaterial': 'PbrMaterial', 'CharacterEyeMaterial': 'PbrMaterial',
        'BodySource': 'GltfFile', 'FurMaskTexture': 'Texture', 'GltfFile': 'GltfFile',
        'CharacterCore': 'CharacterCore', 'CharacterTextures': 'CharacterTextures', 'CharacterFur': 'CharacterFur',
        'CharacterExpressions': 'CharacterExpressions', 'CharacterMMUAnimations': 'CharacterMMUAnimations',
        'CharacterGroundAnimations': 'CharacterGroundAnimations', 'AnimHelmetMask': 'GltfFile', 'BlinkAnim': 'GltfFile',
    }
    for tagname in ('DegradedFace', 'DegradedEars', 'UnconsciousFace', 'UnconsciousEars', 'MMUIdleDefaultAnim',
                    'MMUMoveLeftLoopAnim', 'MMUMoveRightLoopAnim', 'MMUMoveForwardLoopAnim', 'MMUMoveBackwardLoopAnim',
                    'MMUMoveUpLoopAnim', 'MMUMoveDownLoopAnim', 'MMUArmRetractAnim', 'AnimIdle', 'AnimWalk', 'AnimRun',
                    'AnimLadder', 'AnimJump', 'AnimTumble', 'AnimJumpLand', 'AnimMoonWalk', 'AnimMoonRun', 'AnimSwim',
                    'AnimSwimIdle', 'AnimSeatedIdle'):
        REF_TAG[tagname] = 'GltfFile'
    nref = 0
    for e in ours:
        for sub in e.iter():
            if 'Ref' in sub.attrib:
                want = REF_TAG.get(sub.tag)
                if want is None:
                    err(f'unknown ref element {sub.tag} in {e.get("Id")}')
                elif not defined(want, sub.get('Ref')):
                    err(f'{e.tag} {e.get("Id")}: <{sub.tag} Ref="{sub.get("Ref")}"> has no {want} row')
                nref += 1

    # files on disk
    for (tag, rid), e in rows.items():
        if tag in ('File', 'Texture'):
            if not os.path.isfile(os.path.join(mod, e.get('Path'))):
                err(f'{tag} {rid}: missing {e.get("Path")}')

    # glTF checks
    def gl(fid):
        return Gltf(os.path.join(mod, rows[('File', fid)].get('Path')))
    def src_of(gid):
        return rows[('GltfFile', gid)].find('Source').get('Ref')

    bodies = {}
    for (tag, rid), e in rows.items():
        if tag == 'GltfFile' and e.find('Skeleton') is None:
            g = gl(src_of(rid))
            order, names = g.ksa_skeleton()
            bodies[rid] = (g, names)
            mats = [m['name'] for m in g.json['materials']]
            for m in e.find('Materials'):
                if m.get('Name').lower() not in [x.lower() for x in mats]:
                    err(f'{rid}: no material {m.get("Name")}')
            # every joint keeps the kitten rig's world scale (AnimatedRenderable takes its pose bounds from it)
            par = g.parents(); W = {}
            def world(i):
                if i not in W:
                    W[i] = node_local(g.nodes[i]) if par[i] == -1 else world(par[i]) @ node_local(g.nodes[i])
                return W[i]
            scales = np.array([np.linalg.norm(world(j)[:3, :3], axis=0) for j in g.json['skins'][0]['joints']])
            if scales.max() > scales.min() * 1.001:
                err(f'{rid}: joint world scales range {scales.min():.5f}..{scales.max():.5f}')
            log(f'body {rid}: {len(names)} bones, materials {mats}, primitives {sum(len(m["primitives"]) for m in g.json["meshes"])}')

    for (tag, rid), e in rows.items():
        if tag == 'GltfFile' and e.find('Skeleton') is not None:
            sk = e.find('Skeleton').get('Ref')
            g = gl(src_of(rid))
            order, names = g.ksa_skeleton()
            if sk not in bodies:
                err(f'{rid}: skeleton {sk} is not a body'); continue
            if names != bodies[sk][1]:
                err(f'{rid}: bone order differs from {sk}')
            anims = g.json.get('animations', [])
            if not anims:
                err(f'{rid}: no animations')
                continue
            bone_nodes = set(order)
            keyed = {c['target']['node'] for c in anims[0]['channels'] if c['target']['node'] in bone_nodes}
            missing = [names[i] for i, n in enumerate(order) if i > 0 and n not in keyed]
            if missing:
                err(f'{rid}: {len(missing)} bones unkeyed, e.g. {missing[:3]}')

    for (tag, rid), e in rows.items():
        if tag == 'CharacterCore':
            g, names = bodies[e.find('BodySource').get('Ref')]
            nprim = sum(len(m['primitives']) for m in g.json['meshes'])
            for b in ('LeftEyeBoneIndex', 'RightEyeBoneIndex'):
                if e.find(b).get('Name') not in names: err(f'{rid}: bone {e.find(b).get("Name")} missing')
            if int(e.find('MaxBoneCount').get('Value')) < len(names): err(f'{rid}: MaxBoneCount < bones')
            idx = [int(m.get('Value')) for m in e.iter('MeshIndex')]
            if any(i < 0 or i >= nprim for i in idx): err(f'{rid}: mesh index out of range')
            head = {int(m.get('Value')) for m in e.find('HeadMeshIndices')}
            suit = {int(m.get('Value')) for m in e.find('SuitMeshIndices')}
            if head | suit != set(range(nprim)) or head & suit: err(f'{rid}: head/suit indices do not partition the meshes')
            for bone in ('Head_M', 'Chest_M', 'EyeLidJoints_M', 'ear1_R', 'ear2_R', 'ear1_L', 'ear2_L'):
                if bone not in names: err(f'{rid}: socket/mask bone {bone} missing')
            fur = rows[('CharacterFur', 'KerbalCrew_NoFur')]
            if int(fur.find('FurMeshIndex').get('Value')) >= nprim: err('fur mesh index out of range')
            log(f'core {rid}: eyes at {names.index("KerbalEye_L")}/{names.index("KerbalEye_R")}, head {sorted(head)}, suit {sorted(suit)}')

    # expression lists: KittenRenderable picks list[Random.Next(Count)], so an empty list would throw
    for (tag, rid), e in rows.items():
        if tag == 'CharacterExpressions':
            for lst in ('ScaredExpressions', 'HappyExpressions', 'SadExpressions', 'AngryExpressions', 'AweExpressions'):
                el = e.find(lst)
                if el is None or not el.findall('GltfFile'):
                    err(f'{rid}: {lst} is empty')
            for one in ('DegradedFace', 'DegradedEars', 'UnconsciousFace', 'UnconsciousEars'):
                if e.find(one) is None:
                    err(f'{rid}: no {one}')

    # Character patches reference rows whose core and clips share one body
    for (tag, cid) in patched:
        e = [x for x in ours if x.get('Id') == cid][0]
        core = rows[('CharacterCore', e.find('CharacterCore').get('Ref'))]
        body = core.find('BodySource').get('Ref')
        clip_refs = [e.find('AnimHelmetMask').get('Ref'), e.find('BlinkAnim').get('Ref')]
        for t in ('CharacterExpressions', 'CharacterMMUAnimations', 'CharacterGroundAnimations'):
            for sub in rows[(t, e.find(t).get('Ref'))].iter():
                if 'Ref' in sub.attrib: clip_refs.append(sub.get('Ref'))
        for r in clip_refs:
            if (('GltfFile', r)) in core_rows:
                if r != 'KSA_MMU_Anim_ArmRetractGlb': err(f'{cid}: uses Core kitten clip {r}')
                continue
            sk = rows[('GltfFile', r)].find('Skeleton').get('Ref')
            if sk != body: err(f'{cid}: clip {r} skeleton {sk} != body {body}')
        log(f'character {cid}: body {body}, {len(clip_refs)} clip refs')
    log(f'  {len(rows)} rows, {len(patched)} patched Characters, {nref} references checked')
    return errors
