"""Load an extracted KSP prefab head (meta.json + per-SMR npz): posed at the prefab rest pose ('pos', 'nrm'; used to
place the head) and as stored, in bind space with its bind poses ('bind_pos', 'bind_nrm', 'bindposes'; used to skin it).

Unity is left-handed Y-up; glTF is right-handed Y-up. Conversion: mirror X
(position (x,y,z) -> (-x,y,z), matrices M -> F M F with F = diag(-1,1,1,1), triangle winding reversed).
"""
import json, os
import numpy as np

F = np.diag([-1.0, 1.0, 1.0, 1.0])


def quat_m(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def trs(t, r, s):
    m = np.eye(4); m[:3, :3] = quat_m(r) @ np.diag(s); m[:3, 3] = t
    return m


class Prefab:
    def __init__(self, folder):
        self.dir = folder
        self.meta = json.load(open(os.path.join(folder, 'meta.json')))
        self.nodes = self.meta['nodes']
        self._world = {}

    def world(self, nid):                     # Unity space
        if nid not in self._world:
            n = self.nodes[nid]
            local = trs(n['t'], n['r'], n['s'])
            self._world[nid] = local if n['parent'] is None else self.world(str(n['parent'])) @ local
        return self._world[nid]

    def name(self, nid):
        return self.nodes[nid]['name']

    def by_name(self, name):
        return next(k for k, v in self.nodes.items() if v['name'] == name)

    def parts(self, skip=('body01',)):
        out = []
        for s in self.meta['smrs']:
            if s['go'] in skip:
                continue
            d = dict(np.load(os.path.join(self.dir, f"{s['go']}.npz")))
            bones = s['bones']
            # rest-pose skinning in Unity space
            M = np.array([self.world(b) @ d['bindposes'][i] for i, b in enumerate(bones)])
            P = np.c_[d['pos'], np.ones(len(d['pos']))]
            if 'bi' in d:
                bi, bw = d['bi'], d['bw']
            else:                                   # single-bone renderer without blend data: rigid on bone 0
                bi = np.zeros((len(P), 4), np.int32); bw = np.zeros((len(P), 4), np.float32); bw[:, 0] = 1
            wsum = bw.sum(1, keepdims=True); bw = bw / np.where(wsum > 0, wsum, 1)
            pos = np.zeros((len(P), 3)); nrm = np.zeros((len(P), 3))
            for k in range(4):
                Mk = M[bi[:, k]]
                pos += bw[:, k:k + 1] * np.einsum('nij,nj->ni', Mk, P)[:, :3]
                if 'nrm' in d:
                    nrm += bw[:, k:k + 1] * np.einsum('nij,nj->ni', Mk[:, :3, :3], d['nrm'])
            nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
            # Unity -> glTF (mirror X), reverse winding
            pos[:, 0] *= -1; nrm[:, 0] *= -1
            tri = d['indices'].reshape(-1, 3)[:, ::-1].copy()
            uv = d['uv0'].copy(); uv[:, 1] = 1.0 - uv[:, 1]           # Unity uv origin bottom-left -> glTF top-left
            bind_pos = d['pos'].astype(np.float64).copy(); bind_pos[:, 0] *= -1
            bind_nrm = d['nrm'].astype(np.float64).copy() if 'nrm' in d else np.zeros_like(bind_pos)
            bind_nrm[:, 0] *= -1
            out.append({'go': s['go'], 'mesh': s['mesh'], 'pos': pos, 'nrm': nrm, 'uv': uv, 'tri': tri,
                        'bone_names': [self.name(b) for b in bones], 'bone_ids': list(bones), 'bi': bi, 'bw': bw,
                        'bindposes': d['bindposes'].astype(np.float64), 'bind_pos': bind_pos, 'bind_nrm': bind_nrm,
                        'materials': s['materials']})
        return out

    def bone_world_gltf(self, name):
        m = F @ self.world(self.by_name(name)) @ F
        return m
