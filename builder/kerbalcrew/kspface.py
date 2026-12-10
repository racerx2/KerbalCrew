"""The Kerbal facial expressions, read from the player's own KSP install (1.12.x) with UnityPy.

How KSP animates a Kerbal face (KSP 1.12.5, Assembly-CSharp kerbalExpressionSystem + the prefab assets):
  * The IVA Kerbal prefabs kerbalMale / kerbalFemale carry an Animator (avatar kbIVA_MecanimAvatar /
    kbFemale_IVA_MecanimAvatar) whose controller (KerbalIVAExpression / KerbalIVAExpression_female) has a
    'Facial Expressions' state: a 1D blend tree on the float parameter 'Expression', which
    kerbalExpressionSystem sets to (wheeLevel - panicLevel), so -1 = panic ... +1 = 'wheee'. Each threshold
    child is a sub-tree on 'Variance' and then 'SecondaryVariance' that picks one of several clips.
  * The clips (Assets/Kerbals/Expressions/IVA/kbIVA@*.fbx, shared by both sexes) are generic Mecanim clips:
    streamed (cubic segments), dense (sampled) and constant curves bound by path hash (CRC32 of the transform
    path below the Animator) to local position / rotation / scale of the face bones under bn_headPivot_b01
    (upper and lower jaw, the 16 mouth bones, the teeth, the tongue).
  * head_idle is KSP's neutral face: it keys only bn_headPivot_b01; every other face bone keeps the prefab's
    own value (Mecanim writes the scene defaults for bones a clip does not animate).

How KSA shows an expression (decompiled KSA 2026.11.25.5949): CatExpressionAnim and CatConditionAnim sample the
clip once with AnimationData.SampleStepped(1f, ...), i.e. the pose at t = 1 s, and blend it over the Head_M
subtree. So every KSP clip is sampled here at t = 1 s (wrapped into the clip when it loops, as Mecanim plays a
looping clip) and becomes a one-key KSA clip.

The decoder follows Unity's clip layout (the same one AssetStudio reads): curves are numbered streamed first,
then dense, then constant; a transform binding owns 3 curves (position, scale, euler) or 4 (quaternion), every
other binding 1. A streamed key holds the cubic (c0, c1, c2, c3) of the segment that starts at its time:
value = ((c0*dt + c1)*dt + c2)*dt + c3.
"""
import json
import math
import os
import struct
import zlib

TRANSFORM = 4                                       # Unity ClassID of Transform
CURVES_PER_ATTR = {1: 3, 2: 4, 3: 3, 4: 3}          # position, rotation (quaternion), scale, euler
KSA_SAMPLE_TIME = 1.0                               # CatExpressionAnim / CatConditionAnim: SampleStepped(1f)
FACE_STATE = 'Facial Expressions'
EXPRESSION_PARAM = 'Expression'
NEUTRAL_CLIP = 'head_idle'


def path_hash(path):
    return zlib.crc32(path.encode('utf-8')) & 0xffffffff


class MecanimClip:
    """One AnimationClip from its raw type tree (UnityPy read_typetree)."""

    def __init__(self, tt):
        self.name = tt['m_Name']
        mc = tt['m_MuscleClip']
        self.start, self.stop = float(mc['m_StartTime']), float(mc['m_StopTime'])
        self.loop = bool(mc.get('m_LoopTime', 0))
        c = mc['m_Clip']['data']
        sc, dc, cc = c['m_StreamedClip'], c['m_DenseClip'], c['m_ConstantClip']
        self.n_streamed = int(sc['curveCount'])
        self.n_dense = int(dc['m_CurveCount'])
        self.const = [float(x) for x in cc['data']]
        raw = struct.pack(f'<{len(sc["data"])}I', *[int(x) & 0xffffffff for x in sc['data']])
        self.seg = [[] for _ in range(self.n_streamed)]
        pos = 0
        while pos < len(raw):
            t, n = struct.unpack_from('<fi', raw, pos)
            pos += 8
            for _ in range(n):
                idx, c0, c1, c2, c3 = struct.unpack_from('<i4f', raw, pos)
                pos += 20
                self.seg[idx].append((t, (c0, c1, c2, c3)))
        self.dense = [float(x) for x in dc['m_SampleArray']]
        self.dense_begin, self.dense_rate = float(dc['m_BeginTime']), float(dc['m_SampleRate'])
        self.dense_frames = int(dc['m_FrameCount'])
        self.bindings = []                          # (path hash, attribute, typeID, first curve, curve count)
        cur = 0
        for b in tt['m_ClipBindingConstant']['genericBindings']:
            n = CURVES_PER_ATTR.get(b['attribute'], 1) if b['typeID'] == TRANSFORM else 1
            self.bindings.append((int(b['path']) & 0xffffffff, int(b['attribute']), int(b['typeID']), cur, n))
            cur += n
        stored = self.n_streamed + self.n_dense + len(self.const)
        if cur != stored:
            raise RuntimeError(f'KSP clip {self.name}: {cur} curves bound but {stored} stored; unknown clip layout')

    def _curve(self, i, t):
        if i < self.n_streamed:
            segs = self.seg[i]
            if not segs:
                raise RuntimeError(f'KSP clip {self.name}: streamed curve {i} has no keys')
            j = 0
            for k, (t0, _) in enumerate(segs):
                if t0 <= t:
                    j = k
                else:
                    break
            t0, (c0, c1, c2, c3) = segs[j]
            dt = t - t0 if math.isfinite(t0) else 0.0
            return ((c0 * dt + c1) * dt + c2) * dt + c3
        i -= self.n_streamed
        if i < self.n_dense:
            f = (t - self.dense_begin) * self.dense_rate
            f0 = min(max(int(math.floor(f)), 0), self.dense_frames - 1)
            f1 = min(f0 + 1, self.dense_frames - 1)
            w = min(max(f - f0, 0.0), 1.0)
            return self.dense[f0 * self.n_dense + i] * (1.0 - w) + self.dense[f1 * self.n_dense + i] * w
        return self.const[i - self.n_dense]

    def clip_time(self, seconds):
        """Clip-local time Mecanim plays `seconds` after the state started."""
        length = self.stop - self.start
        if length <= 0:
            return self.start
        if self.loop:
            return self.start + math.fmod(seconds, length)
        return self.start + min(seconds, length)

    def transforms(self, t):
        """{path hash: {'t': [x,y,z], 'r': [x,y,z,w], 's': [x,y,z]}} in Unity local space."""
        out = {}
        for h, attr, tid, first, n in self.bindings:
            if tid != TRANSFORM or attr not in (1, 2, 3):
                continue
            v = [self._curve(first + k, t) for k in range(n)]
            if attr == 2:
                m = math.sqrt(sum(x * x for x in v))
                if m == 0:
                    raise RuntimeError(f'KSP clip {self.name}: zero quaternion')
                v = [x / m for x in v]
            out.setdefault(h, {})['trs'[attr - 1]] = v
        return out


def _components(go):
    return [(c.component.deref().type.name, c.component) for c in go.m_Component]


def _blend_tree_groups(ctrl_tt, clip_names):
    """Leaf clips of the 'Facial Expressions' blend tree, grouped by the 'Expression' threshold they sit under."""
    tos = {int(k) & 0xffffffff: v for k, v in ctrl_tt['m_TOS']}
    state = None
    for sm in ctrl_tt['m_Controller']['m_StateMachineArray']:
        for st in sm['data']['m_StateConstantArray']:
            if tos.get(int(st['data']['m_NameID']) & 0xffffffff) == FACE_STATE:
                state = st['data']
    if state is None or not state['m_BlendTreeConstantArray']:
        raise RuntimeError(f"KSP expression controller has no '{FACE_STATE}' blend tree; this builder needs KSP 1.12.x")
    nodes = [n['data'] for n in state['m_BlendTreeConstantArray'][0]['data']['m_NodeArray']]
    root = nodes[0]
    if tos.get(int(root['m_BlendEventID']) & 0xffffffff) != EXPRESSION_PARAM:
        raise RuntimeError(f"KSP '{FACE_STATE}' blend tree is not driven by '{EXPRESSION_PARAM}'")

    def leaves(i, out):
        n = nodes[i]
        if n['m_ChildIndices']:
            for c in n['m_ChildIndices']:
                leaves(c, out)
        else:
            cid = int(n['m_ClipID'])
            if not 0 <= cid < len(clip_names):
                raise RuntimeError(f"KSP '{FACE_STATE}' blend tree points at clip {cid} of {len(clip_names)}")
            if clip_names[cid] not in out:
                out.append(clip_names[cid])
        return out
    thresholds = [float(x) for x in root['m_Blend1dData']['data']['m_ChildThresholdArray']]
    return [(th, leaves(c, [])) for th, c in zip(thresholds, root['m_ChildIndices'])]


def ksa_slots(groups):
    """KSA expression slots from the KSP threshold groups.

    Scared  <- the lowest threshold (KSP panic; KSA plays Scared[0] under acceleration as KSP raises panicLevel)
    Sad     <- the other negative thresholds
    Happy   <- the positive thresholds below the highest
    Awe     <- the highest threshold ('wheee')
    Angry   <- KSP has no angry face: its neutral head_idle
    Degraded face    <- the first Sad clip (KSP has no life support; sad is its closest face)
    Unconscious face <- KSP neutral head_idle (KSP has no unconscious face)
    """
    groups = sorted(groups)
    lo, hi = groups[0][0], groups[-1][0]
    if not (lo < 0 < hi) or len(groups) < 3:
        raise RuntimeError('KSP expression thresholds are not the panic ... wheee range this builder knows')

    def merged(pred):
        out = []
        for th, clips in groups:
            if pred(th):
                out += [c for c in clips if c not in out]
        return out
    slots = {'Scared': merged(lambda th: th == lo), 'Sad': merged(lambda th: lo < th < 0),
             'Happy': merged(lambda th: 0 <= th < hi), 'Awe': merged(lambda th: th == hi),
             'Angry': [NEUTRAL_CLIP]}
    for k, v in slots.items():
        if not v:
            raise RuntimeError(f'KSP has no clip for the {k} expression group')
    slots['Degraded'] = [slots['Sad'][0]]
    slots['Unconscious'] = [NEUTRAL_CLIP]
    return slots


def extract_faces(env, prefab_go, outdir, log=print):
    """Write faces.json next to the prefab extraction: the KSA slots and, per clip, the face pose at t = 1 s."""
    anim = next((c for n, c in _components(prefab_go) if n == 'Animator'), None)
    if anim is None:
        raise RuntimeError(f"KSP prefab '{prefab_go.m_Name}' has no Animator; this builder needs KSP 1.12.x")
    anim = anim.read()
    if not anim.m_Controller or not anim.m_Controller.path_id:
        raise RuntimeError(f"KSP prefab '{prefab_go.m_Name}' has no expression controller")
    ctrl_obj = anim.m_Controller.deref()
    ctrl_tt = ctrl_obj.read_typetree()
    clip_objs = [p.deref() for p in ctrl_obj.read().m_AnimationClips]
    clip_names = [o.peek_name() for o in clip_objs]
    groups = _blend_tree_groups(ctrl_tt, clip_names)
    slots = ksa_slots(groups)

    # transform paths below the Animator's GameObject -> bone names
    root = next(c for n, c in _components(prefab_go) if n == 'Transform').read()
    names = {}

    def walk(t, prefix):
        g = t.m_GameObject.read()
        p = prefix + g.m_Name
        names[path_hash(p)] = g.m_Name
        for ch in t.m_Children:
            walk(ch.read(), p + '/')
    for ch in root.m_Children:
        walk(ch.read(), '')

    wanted = []
    for v in slots.values():
        wanted += [c for c in v if c not in wanted]
    out = {'prefab': prefab_go.m_Name, 'controller': ctrl_tt['m_Name'], 'sample_time': KSA_SAMPLE_TIME,
           'groups': [[th, clips] for th, clips in groups], 'slots': slots, 'clips': {}}
    for cn in wanted:
        if cn not in clip_names:
            raise RuntimeError(f"KSP expression clip '{cn}' is not in {ctrl_tt['m_Name']}")
        clip = MecanimClip(clip_objs[clip_names.index(cn)].read_typetree())
        t = clip.clip_time(KSA_SAMPLE_TIME)
        bones, unresolved = {}, 0
        for h, trs in clip.transforms(t).items():
            if h in names:
                bones[names[h]] = trs
            else:
                unresolved += 1
        out['clips'][cn] = {'length': clip.stop - clip.start, 'loop': clip.loop, 'time': t, 'bones': bones,
                            'unresolved': unresolved}
    json.dump(out, open(os.path.join(outdir, 'faces.json'), 'w'), indent=1)
    log(f"  {prefab_go.m_Name}: {len(wanted)} KSP face clips from {ctrl_tt['m_Name']} "
        f"(Scared {len(slots['Scared'])}, Sad {len(slots['Sad'])}, Happy {len(slots['Happy'])}, Awe {len(slots['Awe'])})")
    return out
