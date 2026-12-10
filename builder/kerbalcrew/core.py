"""What the build needs from the player's KSA install, read from Content/Core/CharacterAssets.xml.

Everything is looked up through the same rows the game uses (CharacterAvatar.InitalizeFromCharacterRef):
  CharacterCore "CharacterCore" -> BodySource GltfFile -> Source File   = the kitten body glTF
  every GltfFile whose Skeleton is that body                             = the clips to copy
  CharacterCore SuitMeshIndices                                          = the suit mesh
  the CharacterExpressions row the crew use                              = the kitten clip of each expression
                                                                           slot (the template of the Kerbal one)
"""
import os
import xml.etree.ElementTree as ET

CORE_CHARACTER_CORE = 'CharacterCore'
CREW = ('HunterKitten', 'BanjoKitten', 'PolarisKitten')
EXPRESSION_LISTS = (('ScaredExpressions', 'Scared'), ('HappyExpressions', 'Happy'), ('SadExpressions', 'Sad'),
                    ('AngryExpressions', 'Angry'), ('AweExpressions', 'Awe'))
EXPRESSION_SINGLES = ('DegradedFace', 'DegradedEars', 'UnconsciousFace', 'UnconsciousEars')


class CoreInfo:
    def __init__(self, ksa_dir):
        self.core_dir = os.path.join(ksa_dir, 'Content', 'Core')
        self.xml_path = os.path.join(self.core_dir, 'CharacterAssets.xml')
        self.default_xml_path = os.path.join(self.core_dir, 'DefaultAssets.xml')
        root = ET.parse(self.xml_path).getroot()
        self.rows = {(e.tag, e.get('Id')): e for e in root}
        files = {e.get('Id'): e.get('Path') for e in root if e.tag == 'File'}

        def need(tag, rid):
            e = self.rows.get((tag, rid))
            if e is None:
                raise RuntimeError(f'KSA Core has no <{tag} Id="{rid}"> row in CharacterAssets.xml; '
                                   'this KSA build is not one the builder knows (made for 2026.11.25.5949).')
            return e
        core = need('CharacterCore', CORE_CHARACTER_CORE)
        self.body_gltf_id = core.find('BodySource').get('Ref')
        body = need('GltfFile', self.body_gltf_id)
        self.body_path = os.path.join(self.core_dir, files[body.find('Source').get('Ref')])
        self.suit_mesh = int(core.find('SuitMeshIndices').find('MeshIndex').get('Value'))
        for c in CREW:
            need('Character', c)
        # clips: (core GltfFile id, absolute source path), in Core's row order
        self.clips = []
        for e in root:
            if e.tag != 'GltfFile':
                continue
            sk = e.find('Skeleton')
            if sk is None or sk.get('Ref') != self.body_gltf_id:
                continue
            self.clips.append((e.get('Id'), os.path.join(self.core_dir, files[e.find('Source').get('Ref')])))
        for p in [self.body_path] + [c[1] for c in self.clips]:
            if not os.path.isfile(p):
                raise RuntimeError(f'KSA file missing: {p}')
        names = [os.path.basename(c[1]) for c in self.clips]
        if len(set(names)) != len(names):
            raise RuntimeError('two kitten clips share a file name; the builder cannot lay them out')
        self.clip_path = dict(self.clips)
        # the kitten's expression clips, slot by slot, from the CharacterExpressions row of the crew
        ce_ids = {need('Character', c).find('CharacterExpressions').get('Ref') for c in CREW}
        if len(ce_ids) != 1:
            raise RuntimeError('the KSA crew use different CharacterExpressions rows; this KSA build is not one the builder knows')
        ce = need('CharacterExpressions', ce_ids.pop())
        self.expression_clips = {}
        for tag, slot in EXPRESSION_LISTS:
            el = ce.find(tag)
            ids = [g.get('Ref') for g in el.findall('GltfFile')] if el is not None else []
            if not ids:
                raise RuntimeError(f'KSA Core CharacterExpressions has no {tag}')
            self.expression_clips[slot] = ids
        for tag in EXPRESSION_SINGLES:
            el = ce.find(tag)
            if el is None or not el.get('Ref'):
                raise RuntimeError(f'KSA Core CharacterExpressions has no {tag}')
            self.expression_clips[tag] = [el.get('Ref')]
        for ids in self.expression_clips.values():
            for cid in ids:
                if cid not in self.clip_path:
                    raise RuntimeError(f'KSA Core expression clip {cid} is not a kitten clip')

    def expression_template(self, slot):
        """The kitten clip KSA plays for a KSA expression slot (Scared, Happy, Sad, Angry, Awe, Degraded, Unconscious)."""
        key = {'Degraded': 'DegradedFace', 'Unconscious': 'UnconsciousFace'}.get(slot, slot)
        return self.expression_clips[key][0]

    def replaced_clips(self):
        """Core clips whose role the KSP face clips take over (their copies are not needed)."""
        out = set()
        for slot in ('Scared', 'Happy', 'Sad', 'Angry', 'Awe', 'DegradedFace', 'UnconsciousFace'):
            out.update(self.expression_clips[slot])
        return out
