"""Minimal glTF/GLB reader + the KSA skeleton walk (mirrors RenderCore.Gltf.GltfUtils.ExtractSkeleton)."""
import json, struct, os
import numpy as np

COMP = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NCOMP = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT2': 4, 'MAT3': 9, 'MAT4': 16}


class Gltf:
    def __init__(self, path):
        self.path = path
        data = open(path, 'rb').read()
        if data[:4] == b'glTF':
            _, _, length = struct.unpack_from('<III', data, 0)
            off = 12
            self.json = None
            self.bin = None
            while off < length:
                clen, ctype = struct.unpack_from('<II', data, off)
                chunk = data[off + 8: off + 8 + clen]
                if ctype == 0x4E4F534A:
                    self.json = json.loads(chunk)
                elif ctype == 0x004E4942:
                    self.bin = chunk
                off += 8 + clen
            self.buffers = [self.bin]
        else:
            self.json = json.loads(data)
            d = os.path.dirname(path)
            self.buffers = [open(os.path.join(d, b['uri']), 'rb').read() for b in self.json['buffers']]
        self.nodes = self.json.get('nodes', [])

    def accessor(self, idx):
        a = self.json['accessors'][idx]
        bv = self.json['bufferViews'][a['bufferView']]
        buf = self.buffers[bv.get('buffer', 0)]
        dt = np.dtype(COMP[a['componentType']])
        n = NCOMP[a['type']]
        start = bv.get('byteOffset', 0) + a.get('byteOffset', 0)
        stride = bv.get('byteStride', 0)
        if stride and stride != dt.itemsize * n:
            rows = [np.frombuffer(buf, dt, n, start + i * stride) for i in range(a['count'])]
            arr = np.array(rows)
        else:
            arr = np.frombuffer(buf, dt, a['count'] * n, start).reshape(a['count'], n) if n > 1 else \
                np.frombuffer(buf, dt, a['count'], start)
        return arr

    def parents(self):
        p = [-1] * len(self.nodes)
        for i, n in enumerate(self.nodes):
            for c in n.get('children', []):
                p[c] = i
        return p

    def ksa_skeleton(self):
        """Return (bone_node_indices, bone_names) in KSA bone-index order.
        Exact port of GltfUtils.ExtractSkeleton: find the first skin-0 joint reachable by a DFS
        (stack) from the parentless nodes, then index bones by a stack walk that assigns indices
        to children in declaration order as they are pushed."""
        skin = self.json['skins'][0]
        joints = set(skin['joints'])
        par = self.parents()
        stack = [i for i in range(len(self.nodes)) if par[i] == -1]
        root = -1
        while stack:
            i = stack.pop()
            if i in joints:
                root = i
                break
            stack.extend(self.nodes[i].get('children', []))
        if root == -1:
            return None
        order = [root]          # bone index -> node index
        st = [(root, 0)]
        while st:
            node, bidx = st.pop()
            for c in self.nodes[node].get('children', []):
                st.append((c, len(order)))
                order.append(c)
        names = [self.nodes[i].get('name', 'unnamed_bone') for i in order]
        return order, names
