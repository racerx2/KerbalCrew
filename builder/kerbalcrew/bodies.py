"""Build the KerbalCrew bodies and clips: KSP Kerbal heads, with KSP's own face rig and skinning, on the kitten suit + rig.

Body glTFs (one per head):
  * the kitten's own skeleton (every node, same order), plus:
      - KerbalEye_L/R under Head_M, on the Kerbal eye centres with the world orientation of the kitten's EyeJoint
        (+Z forward, +Y up, which is what CatEyeAnim.LookAtTransform produces); the pupils ride on them,
      - the KSP face rig under Head_M: bn_headPivot_a01 and the bones below it that skin a head part (head pivot,
        upper and lower jaw, the 16 mouth bones, the teeth, the male's tongue), with the KSP prefab's own locals,
      - bn_neck01 under Neck_M and bn_spD01 under Chest_M when the head is skinned to them (FaceRig),
  * mesh 0  = KittyBody (the kitten EMU suit, untouched),
  * mesh 1+ = the KSP Kerbal head parts as stored in KSP (bind space), mirrored into glTF space and placed (fit.py),
    with their KSP skin weights and inverse bind matrices that reproduce KSP's skinning exactly (FaceRig),
  * material slots follow CharacterAvatar.InitalizeFromCharacterRef: 0 eye, 1 head, 2 body, 3 head;
    4 teeth and 5 pupil are mapped to PbrMaterials by name in the XML. Each part takes the slot of the KSP
    material it has (the female's teeth share the eyeballs' plain white material in KSP, so they use slot 0).

Because the face rig differs between the two heads, each body gets its own clip set:
  * clip copies: every kitten clip the game uses, with the same nodes appended in the same order, keyed
    constant at the KSP neutral face, so the game's skeleton walk (GltfUtils.ExtractSkeleton) gives clip and
    body the same bone order and every bone is keyed;
  * face clips: one per KSP expression clip (kspface.py): the Core kitten clip of that KSA expression slot as
    the template (so Head_M and every kitten bone keep the values KSA itself uses), with the face rig keyed
    at the KSP pose.

Both read the player's own KSA install (kitten) and the scratch extraction of their own KSP install (heads).
"""
import json, struct, math, os
import numpy as np
from .gltfio import Gltf
from .glbmath import node_local, trs_m
from .unityhead import Prefab, trs as unity_trs
from . import fit

NEW_EYES = ('KerbalEye_L', 'KerbalEye_R')
EYE_DRIVERS = {'jntDrv_l_eye01': 'KerbalEye_L', 'jntDrv_r_eye01': 'KerbalEye_R'}
# KSP body bones the head is also skinned to -> the kitten bones that play their part
KITTEN_MAP = {'bn_spD01': 'Chest_M', 'bn_neck01': 'Neck_M', 'bn_headPivot_a01': 'Head_M'}
FACE_ROOT = 'bn_headPivot_a01'
F = np.diag([-1.0, 1.0, 1.0, 1.0])

PART_ORDER_MALE = [('headMesh01', 'head', 1), ('eyeballLeft', 'eyeL', 0), ('eyeballRight', 'eyeR', 0),
                   ('pupilLeft', 'pupilL', 5), ('pupilRight', 'pupilR', 5), ('upTeeth01', 'teethUp', 4),
                   ('upTeeth02', 'teethLow', 4), ('tongue', 'tongue', 1)]
G = 'mesh_female_kerbalAstronaut01_kerbalGirl_mesh_'
PART_ORDER_FEMALE = [(G + 'polySurface51', 'head', 1), (G + 'eyeballLeft', 'eyeL', 0), (G + 'eyeballRight', 'eyeR', 0),
                     (G + 'pupilLeft', 'pupilL', 5), (G + 'pupilRight', 'pupilR', 5), (G + 'upTeeth01', 'teethUp', 0),
                     (G + 'downTeeth01', 'teethLow', 0), (G + 'pCube1', 'hair', 3)]
MATERIALS = [('KerbalEye', [1, 1, 1, 1]), ('KerbalHead', [0.6, 0.75, 0.4, 1]), ('KittenSuit', [0.9, 0.9, 0.9, 1]),
             ('KerbalHead2', [0.2, 0.15, 0.1, 1]), ('KerbalTeeth', [1, 1, 1, 1]), ('KerbalPupil', [0.114, 0.114, 0.114, 1])]


def decompose(m):
    t = m[:3, 3].copy()
    s = np.linalg.norm(m[:3, :3], axis=0)
    r = m[:3, :3] / s
    if np.linalg.det(r) < 0:
        s[0] *= -1; r[:, 0] *= -1
    w = math.sqrt(max(0, 1 + r[0, 0] + r[1, 1] + r[2, 2])) / 2
    if w > 1e-6:
        q = [(r[2, 1] - r[1, 2]) / (4 * w), (r[0, 2] - r[2, 0]) / (4 * w), (r[1, 0] - r[0, 1]) / (4 * w), w]
    else:
        i = int(np.argmax([r[0, 0], r[1, 1], r[2, 2]])); j, k = (i + 1) % 3, (i + 2) % 3
        x = math.sqrt(max(0, 1 + r[i, i] - r[j, j] - r[k, k])) / 2
        q = [0, 0, 0, 0]; q[i] = x; q[j] = (r[j, i] + r[i, j]) / (4 * x); q[k] = (r[k, i] + r[i, k]) / (4 * x); q[3] = (r[k, j] - r[j, k]) / (4 * x)
    q = np.array(q); q /= np.linalg.norm(q)
    return t, q, s


class Buf:
    def __init__(self):
        self.bin = bytearray(); self.views = []; self.acc = []

    def add(self, arr, comp, typ, target=None, minmax=False):
        arr = np.ascontiguousarray(arr)
        while len(self.bin) % 4: self.bin += b'\0'
        v = {'buffer': 0, 'byteOffset': len(self.bin), 'byteLength': arr.nbytes}
        if target: v['target'] = target
        self.bin += arr.tobytes(); self.views.append(v)
        a = {'bufferView': len(self.views) - 1, 'componentType': comp, 'count': int(arr.shape[0]), 'type': typ}
        if minmax:
            f = arr.reshape(arr.shape[0], -1); a['min'] = f.min(0).tolist(); a['max'] = f.max(0).tolist()
        self.acc.append(a)
        return len(self.acc) - 1


def write_glb(path, j, binary):
    while len(binary) % 4: binary += b'\0'
    j['buffers'] = [{'byteLength': len(binary)}]
    js = json.dumps(j, separators=(',', ':')).encode(); js += b' ' * ((-len(js)) % 4)
    with open(path, 'wb') as f:
        f.write(struct.pack('<III', 0x46546C67, 2, 28 + len(js) + len(binary)))
        f.write(struct.pack('<II', len(js), 0x4E4F534A)); f.write(js)
        f.write(struct.pack('<II', len(binary), 0x004E4942)); f.write(bytes(binary))


# ------------------------------------------------------------------ kitten base (set by init)
kit = kpar = kname = HEAD = EYE_REF = EYES = SRC = SUIT = None
_W = {}


def placement(sex):
    return fit.placement(SRC, sex)


def kworld(i):
    if i not in _W:
        _W[i] = node_local(kit.nodes[i]) if kpar[i] == -1 else kworld(kpar[i]) @ node_local(kit.nodes[i])
    return _W[i]


def eye_bone_locals(sex):
    """Head_M-local TRS of the eye joints of one head: on the KSP eye drivers, kitten eye orientation."""
    s, t, parts, p = placement(sex)
    out = {}
    for nm, b in zip(NEW_EYES, ('jntDrv_l_eye01', 'jntDrv_r_eye01')):
        c = p.bone_world_gltf(b)[:3, 3] * s + t
        W = EYE_REF.copy(); W[:3, 3] = c
        out[nm] = (W, decompose(np.linalg.inv(kworld(HEAD)) @ W))
    return out


def init(kitten_gltf, src, suit_mesh):
    """kitten_gltf: the Core kitten body; src: scratch folder with male/ and female/ KSP extractions."""
    global kit, kpar, kname, HEAD, EYE_REF, EYES, SRC, SUIT
    kit = Gltf(kitten_gltf)
    kpar = kit.parents(); _W.clear()
    kname = {n.get('name'): i for i, n in enumerate(kit.nodes)}
    for need in ('Head_M', 'EyeJoint_L', 'Group') + tuple(KITTEN_MAP.values()):
        if need not in kname:
            raise RuntimeError(f'kitten rig has no {need} node; this KSA build changed the kitten')
    suit_node = [n for n in kit.nodes if n.get('mesh') == suit_mesh]
    if not suit_node or 'KittyBody' not in suit_node[0].get('name', ''):
        raise RuntimeError('kitten suit mesh is not where CharacterCore says; this KSA build changed the kitten')
    HEAD = kname['Head_M']
    EYE_REF = kworld(kname['EyeJoint_L'])           # world orientation/scale of the kitten eye joints
    SRC = src
    SUIT = suit_mesh
    head_y = kworld(HEAD)[1, 3]
    EYES = {sex: eye_bone_locals(sex) for sex in ('male', 'female')}
    return head_y


# ------------------------------------------------------------------ the KSP face rig of one head
class FaceRig:
    """The KSP bones a head is skinned to, as glTF joints of the body, and the skinning that reproduces KSP's.

    Unity -> glTF is the mirror F = diag(-1, 1, 1): a local transform L becomes F L F, i.e. translation
    (x, y, z) -> (-x, y, z), rotation (x, y, z, w) -> (x, -y, -z, w), scale unchanged. P is the head placement
    (uniform scale s + translation, fit.py) and W(b) the KSP prefab world transform of bone b. The kitten rig works
    in centimetres (every kitten joint has world scale 0.01); the new joints keep that convention, so the pose
    bounds KSA takes from the skeleton (AnimatedRenderable._poseMaxBoneScale) stay the kitten's: each joint world is
    G(b) = P F W(b) F C with C the uniform scale c = 0.01 / s, and a KSP local L becomes C^-1 F L F C, i.e. the
    mirrored local with its translation divided by c.

    Joints: bn_headPivot_a01 and the bones below it that skin a part (with their ancestors) form the face rig;
    bn_headPivot_a01 hangs on the kitten Head_M, bn_neck01 on Neck_M and bn_spD01 on Chest_M (when the head uses
    them), each with the fixed local that puts its bind world at G(b). Below bn_headPivot_a01 every joint has the
    converted KSP local, so its world is always G(b), at rest and in every KSP pose. The eye drivers are the
    KerbalEye joints (CatEyeAnim turns them).

    Skinning: KSP skins a vertex v (mesh space) as sum w_b W(b) B_b v, with B_b the mesh bind pose of bone b. The
    body stores the vertex as P F v and gives joint j (KSP bone b) the inverse bind matrix
    IBM_j = inverse(bind world of j) . P F W(b) B_b F . inverse(P), so joint world . IBM_j . (P F v) = P F W(b, pose) B_b v:
    exactly the KSP deformation, mirrored and placed, in every pose the KSP clips give the face rig (G and the
    bind world differ by C only inside the joint, so C cancels).
    """

    def __init__(self, sex, order):
        self.sex = sex
        self.s, self.t, self.parts, self.p = placement(sex)
        self.byname = {x['go']: x for x in self.parts}
        nodes = self.p.nodes
        self.nid = {}
        for k, v in nodes.items():
            if v['name'] in self.nid:
                raise RuntimeError(f"KSP {sex} prefab has two bones named {v['name']}")
            self.nid[v['name']] = k
        for nm in tuple(KITTEN_MAP) + tuple(EYE_DRIVERS):
            if nm not in self.nid:
                raise RuntimeError(f'KSP {sex} prefab has no {nm}; this builder needs KSP 1.12.x')
        children = {}
        for k, v in nodes.items():                        # meta.json keeps the prefab's child order
            if v['parent'] is not None:
                children.setdefault(str(v['parent']), []).append(k)
        sub, st = [], [self.nid[FACE_ROOT]]
        while st:                                         # pre-order, prefab child order
            k = st.pop(); sub.append(k)
            st.extend(reversed(children.get(k, [])))
        in_sub = {nodes[k]['name'] for k in sub}
        # every bone a part is skinned to, with one bind pose per bone (KSP meshes agree on them)
        self.bind = {}
        used = set()
        for go, label, mat in order:
            x = self.byname[go]
            for i in np.unique(x['bi'][x['bw'] > 0]):
                nm = x['bone_names'][i]
                if nm in EYE_DRIVERS or nm in KITTEN_MAP:
                    pass
                elif nm in in_sub:
                    used.add(nm)
                else:
                    raise RuntimeError(f'KSP {sex} head part {go} is skinned to {nm}, which the builder does not place')
                bp = x['bindposes'][i]
                if nm in self.bind:
                    if np.abs(self.bind[nm] - bp).max() > 1e-4:
                        raise RuntimeError(f'KSP {sex} head parts disagree on the bind pose of {nm}')
                else:
                    self.bind[nm] = bp
        keep = {FACE_ROOT}
        for nm in used:
            k = self.nid[nm]
            while nodes[k]['name'] != FACE_ROOT:
                keep.add(nodes[k]['name']); k = str(nodes[k]['parent'])
        self.bones = [nodes[k]['name'] for k in sub if nodes[k]['name'] in keep]     # face rig, root first
        self.parent = {}
        for nm in self.bones:
            if nm != FACE_ROOT:
                self.parent[nm] = nodes[str(nodes[self.nid[nm]]['parent'])]['name']
        # body bones of KSP other than the face root, used by the head: rigid on their kitten bone
        self.proxies = [nm for nm in KITTEN_MAP if nm != FACE_ROOT and nm in self.bind]
        self.P = np.eye(4); self.P[:3, :3] *= self.s; self.P[:3, 3] = self.t
        sigma = float(np.linalg.norm(kworld(HEAD)[:3, 0]))          # kitten joint world scale (0.01)
        self.c = sigma / self.s
        self.C = np.diag([self.c, self.c, self.c, 1.0])
        self.rest = {nm: {'t': nodes[self.nid[nm]]['t'], 'r': nodes[self.nid[nm]]['r'], 's': nodes[self.nid[nm]]['s']}
                     for nm in self.bones}

    def placed_world(self, nm):
        """G(b) = P F W(b) F C: the glTF bind world of the joint of KSP bone nm."""
        return self.P @ F @ self.p.world(self.nid[nm]) @ F @ self.C

    def attached_local(self, nm):
        """Local TRS of a joint hung on its kitten bone so that its bind world is P F W(b) F."""
        return decompose(np.linalg.inv(kworld(kname[KITTEN_MAP[nm]])) @ self.placed_world(nm))

    def gltf_local(self, nm, u):
        """glTF local TRS (t, q, s) of face bone nm (not the root) from its Unity local TRS dict u."""
        t, r, s = u['t'], u['r'], u['s']
        return (np.array([-t[0], t[1], t[2]], dtype=np.float64) / self.c,
                np.array([r[0], -r[1], -r[2], r[3]], dtype=np.float64), np.array(s, dtype=np.float64))

    def pose(self, ksp_pose=None):
        """{joint: glTF (t, q, s)}: the face rig at the KSP pose where it keys a bone, at the KSP neutral (prefab)
        elsewhere; the root and the proxies always at their attachment (the kitten skeleton moves them)."""
        out = {FACE_ROOT: self.attached_local(FACE_ROOT)}
        for nm in self.bones[1:]:
            u = dict(self.rest[nm])
            if ksp_pose and nm in ksp_pose:
                u.update(ksp_pose[nm])
            out[nm] = self.gltf_local(nm, u)
        for nm in self.proxies:
            out[nm] = self.attached_local(nm)
        return out

    def append_nodes(self, nodes, kitten_index, values):
        """Append the face rig under Head_M and the proxies under their kitten bones (kitten_index: kitten bone
        name -> node index in this glTF). Returns {joint name: node index}."""
        idx = {}

        def put(nm, parent):
            tt, q, sc = values[nm]
            nodes.append({'name': nm, 'translation': [float(x) for x in tt], 'rotation': [float(x) for x in q],
                          'scale': [float(x) for x in sc]})
            idx[nm] = len(nodes) - 1
            nodes[parent].setdefault('children', []).append(idx[nm])
        for nm in self.bones:
            put(nm, kitten_index[KITTEN_MAP[FACE_ROOT]] if nm == FACE_ROOT else idx[self.parent[nm]])
        for nm in self.proxies:
            put(nm, kitten_index[KITTEN_MAP[nm]])
        return idx

    def joint_names(self):
        return list(self.bones) + list(self.proxies)


def build_body(sex, path):
    order = PART_ORDER_MALE if sex == 'male' else PART_ORDER_FEMALE
    rig = FaceRig(sex, order)
    buf = Buf()
    # nodes: every kitten node except the mesh nodes, remapped; + the two eye joints + the face rig and proxies
    mesh_nodes = [i for i, n in enumerate(kit.nodes) if 'mesh' in n]
    keep = [i for i in range(len(kit.nodes)) if i not in mesh_nodes]
    remap = {old: new for new, old in enumerate(keep)}
    nodes = []
    for old in keep:
        n = {k: v for k, v in kit.nodes[old].items() if k != 'children'}
        ch = [remap[c] for c in kit.nodes[old].get('children', []) if c in remap]
        if ch: n['children'] = ch
        nodes.append(n)
    eye_idx = {}
    for nm in NEW_EYES:
        W, (tt, q, sc) = EYES[sex][nm]
        nodes.append({'name': nm, 'translation': tt.tolist(), 'rotation': q.tolist(), 'scale': sc.tolist()})
        eye_idx[nm] = len(nodes) - 1
        nodes[remap[HEAD]].setdefault('children', []).append(eye_idx[nm])
    kitten_index = {k: remap[kname[k]] for k in set(KITTEN_MAP.values())}
    face_idx = rig.append_nodes(nodes, kitten_index, rig.pose())
    group = remap[kname['Group']]
    # bind worlds of the new joints, from their stored TRS exactly as the game composes them
    par = {}
    for i, n in enumerate(nodes):
        for c in n.get('children', []):
            par[c] = i
    BW = {}

    def bind_world(i):
        if i not in BW:
            BW[i] = node_local(nodes[i]) if i not in par else bind_world(par[i]) @ node_local(nodes[i])
        return BW[i]
    # skin: kitten joints (remapped) + eye joints + face rig + proxies
    sk = kit.json['skins'][0]
    new_joints = [(nm, eye_idx[nm]) for nm in NEW_EYES] + [(nm, face_idx[nm]) for nm in rig.joint_names()]
    joints = [remap[j] for j in sk['joints']] + [ni for _, ni in new_joints]
    ksp_bone = {nm: nm for nm in rig.joint_names()}
    ksp_bone.update({v: k for k, v in EYE_DRIVERS.items()})
    Pinv = np.linalg.inv(rig.P)
    ibm_new = []
    for nm, ni in new_joints:
        b = ksp_bone[nm]
        if b in rig.bind:
            m = np.linalg.inv(bind_world(ni)) @ rig.P @ F @ rig.p.world(rig.nid[b]) @ rig.bind[b] @ F @ Pinv
        else:                                            # an ancestor no part is skinned to
            m = np.linalg.inv(bind_world(ni))
        ibm_new.append(m.T.reshape(16))
    ibm = kit.accessor(sk['inverseBindMatrices']).reshape(-1, 4, 4)                      # column-major blocks
    ibm_all = np.vstack([ibm.reshape(-1, 16), np.array(ibm_new)]).astype(np.float32)
    joint_of = {nodes[j]['name']: k for k, j in enumerate(joints)}
    meshes = []

    def add_mesh(name, pos, nrm, uv, j4, w4, tri, mat):
        ji = buf.add(j4.astype(np.uint16), 5123, 'VEC4', 34962)
        prim = {'attributes': {'POSITION': buf.add(pos.astype(np.float32), 5126, 'VEC3', 34962, True),
                               'NORMAL': buf.add(nrm.astype(np.float32), 5126, 'VEC3', 34962),
                               'TEXCOORD_0': buf.add(uv.astype(np.float32), 5126, 'VEC2', 34962),
                               'JOINTS_0': ji, 'WEIGHTS_0': buf.add(w4.astype(np.float32), 5126, 'VEC4', 34962)},
                'indices': buf.add(tri.reshape(-1).astype(np.uint16 if len(pos) < 65536 else np.uint32),
                                   5123 if len(pos) < 65536 else 5125, 'SCALAR', 34963),
                'material': mat}
        meshes.append({'name': name, 'primitives': [prim]})
        nodes.append({'name': name, 'mesh': len(meshes) - 1, 'skin': 0})
        nodes[group].setdefault('children', []).append(len(nodes) - 1)

    # mesh 0: the kitten suit, exactly as shipped
    kb = kit.json['meshes'][SUIT]['primitives'][0]['attributes']
    add_mesh('KittyBody', kit.accessor(kb['POSITION']), kit.accessor(kb['NORMAL']), kit.accessor(kb['TEXCOORD_0']),
             kit.accessor(kb['JOINTS_0']).astype(np.int64), kit.accessor(kb['WEIGHTS_0']).astype(np.float32),
             kit.accessor(kit.json['meshes'][SUIT]['primitives'][0]['indices']).reshape(-1, 3), 2)
    report = []
    for go, label, mat in order:
        x = rig.byname[go]
        pos = (rig.P @ np.c_[x['bind_pos'], np.ones(len(x['bind_pos']))].T).T[:, :3]          # P F v
        nrm = x['bind_nrm'] / np.maximum(np.linalg.norm(x['bind_nrm'], axis=1, keepdims=True), 1e-12)
        target = {}
        for nm in x['bone_names']:
            if nm in face_idx:
                target[nm] = joint_of[nm]
            elif nm in EYE_DRIVERS:
                target[nm] = joint_of[EYE_DRIVERS[nm]]
        J = np.zeros((len(pos), 4), np.int64); Wt = np.zeros((len(pos), 4), np.float32)
        for v in range(len(pos)):
            acc = {}
            for k in range(4):
                w = float(x['bw'][v, k])
                if w <= 0: continue
                jj = target[x['bone_names'][x['bi'][v, k]]]
                acc[jj] = acc.get(jj, 0.0) + w
            items = sorted(acc.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
            tot = sum(w for _, w in items)
            for k, (jj, w) in enumerate(items):
                J[v, k] = jj; Wt[v, k] = w / tot
        add_mesh(f'Kerbal_{label}', pos, nrm, x['uv'], J, Wt, x['tri'], mat)
        report.append((label, len(pos), len(x['tri'])))
    j = {'asset': {'version': '2.0', 'generator': 'KerbalCrew builder (KSP head and face rig on KSA kitten rig)'},
         'scene': 0, 'scenes': [{'name': 'Scene', 'nodes': [group]}], 'nodes': nodes, 'meshes': meshes,
         'skins': [{'name': sk.get('name', 'DeformationSystem'), 'joints': joints,
                    'inverseBindMatrices': buf.add(ibm_all, 5126, 'MAT4')}],
         'materials': [{'name': n, 'pbrMetallicRoughness': {'baseColorFactor': c, 'metallicFactor': 0.0, 'roughnessFactor': 1.0},
                        'doubleSided': True} for n, c in MATERIALS],
         'accessors': buf.acc, 'bufferViews': buf.views}
    write_glb(path, j, buf.bin)
    return report, rig


# ------------------------------------------------------------------ clips
def _clip_with_kerbal_nodes(src, dst, rig, face_values):
    """A kitten clip with KerbalEye_L/R and the face rig appended under Head_M (same order as the body), every
    appended node keyed constant over the clip: the eyes at their bind TRS, the face rig at face_values."""
    g = Gltf(src)
    j = json.loads(json.dumps(g.json)); binary = bytearray(g.buffers[0])
    head = next(i for i, n in enumerate(j['nodes']) if n.get('name') == 'Head_M')
    a = j['animations']
    tmin = min(float(j['accessors'][sm['input']]['min'][0]) for an in a for sm in an['samplers'])
    tmax = max(float(j['accessors'][sm['input']]['max'][0]) for an in a for sm in an['samplers'])

    def add(arr, comp, typ, minmax=False):
        arr = np.ascontiguousarray(arr)
        while len(binary) % 4: binary.extend(b'\0')
        j['bufferViews'].append({'buffer': 0, 'byteOffset': len(binary), 'byteLength': arr.nbytes}); binary.extend(arr.tobytes())
        acc = {'bufferView': len(j['bufferViews']) - 1, 'componentType': comp, 'count': int(arr.shape[0]), 'type': typ}
        if minmax:
            f = arr.reshape(arr.shape[0], -1); acc['min'] = f.min(0).tolist(); acc['max'] = f.max(0).tolist()
        j['accessors'].append(acc); return len(j['accessors']) - 1
    times = np.array([tmin] if tmax <= tmin else [tmin, tmax], np.float32)
    ti = add(times, 5126, 'SCALAR', True)

    def key(ni, tt, q, sc):
        for an in a:                    # the game only reads animations[0]; keep any others consistent too
            for path, val, typ in (('translation', tt, 'VEC3'), ('rotation', q, 'VEC4'), ('scale', sc, 'VEC3')):
                oi = add(np.tile(np.asarray(val, np.float32), (len(times), 1)), 5126, typ)
                an['samplers'].append({'input': ti, 'output': oi, 'interpolation': 'LINEAR'})
                an['channels'].append({'sampler': len(an['samplers']) - 1, 'target': {'node': ni, 'path': path}})
    for nm in NEW_EYES:
        W, (tt, q, sc) = EYES[rig.sex][nm]
        j['nodes'].append({'name': nm, 'translation': tt.tolist(), 'rotation': q.tolist(), 'scale': sc.tolist()})
        ni = len(j['nodes']) - 1
        j['nodes'][head].setdefault('children', []).append(ni)
        key(ni, tt, q, sc)
    kitten_index = {k: next(i for i, n in enumerate(j['nodes']) if n.get('name') == k) for k in set(KITTEN_MAP.values())}
    idx = rig.append_nodes(j['nodes'], kitten_index, face_values)
    for nm in rig.joint_names():
        key(idx[nm], *face_values[nm])
    write_glb(dst, j, binary)


def copy_clip(src, dst, rig):
    """A kitten clip for this body: the Kerbal face held at the KSP neutral face."""
    _clip_with_kerbal_nodes(src, dst, rig, rig.pose())


def face_clip(template, dst, rig, ksp_pose):
    """A KSA expression clip for this body: the template kitten clip of that KSA slot, the face rig at the KSP pose."""
    _clip_with_kerbal_nodes(template, dst, rig, rig.pose(ksp_pose))
