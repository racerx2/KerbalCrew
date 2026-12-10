"""Write the KerbalCrew mod files: mod.toml, PNG textures and KerbalCrewAssets.xml.

Row shapes mirror Content/Core/CharacterAssets.xml (build 2026.11.25.5949); the field
names come from the decompiled readers (Gltf2Reference, CharacterCoreReference,
CharacterTexturesReference, CharacterFurReference, CharacterExpressionsReference,
CharacterMMUAnimationsReference, CharacterGroundAnimationsReference, CharacterReference).
"""
import json
import os
import numpy as np
from PIL import Image

P = 'KerbalCrew'
SEX = {'M': ('Male', 'KerbalMale'), 'F': ('Female', 'KerbalFemale')}
def clip_id(sex, core_id):
    return f'{P}_{sex}_{core_id}'
def body_id(sex):
    return f'{P}_{SEX[sex][1]}Glb'


def _rgba(src, dst):
    a = np.array(Image.open(src).convert('RGBA'))
    a[..., 3] = 255                       # ModelPbr.frag discards albedo.a < 0.1
    Image.fromarray(a, 'RGBA').save(dst, optimize=True)


def _solid(dst, rgb):
    a = np.zeros((16, 16, 4), np.uint8)
    a[..., :3] = rgb
    a[..., 3] = 255
    Image.fromarray(a, 'RGBA').save(dst)


def _part_material(meta, go):
    s = next(x for x in meta['smrs'] if x['go'] == go)
    return s['materials'][0]


def _main_texture(meta, go):
    tex = _part_material(meta, go)['textures'].get('_MainTex', {})
    if 'texture' not in tex:
        raise RuntimeError(f"could not read the {go} texture from KSP: {tex.get('error', 'no _MainTex')}")
    return tex['texture']


def _color255(mat):
    c = mat['colors'].get('_Color', [1, 1, 1, 1])
    return tuple(int(round(max(0.0, min(1.0, v)) * 255)) for v in c[:3])


def write_textures(src, mod):
    """Head textures straight from the KSP materials; eye white and pupil from the KSP material colours."""
    tex_dir = os.path.join(mod, 'Textures')
    os.makedirs(tex_dir, exist_ok=True)
    mm = json.load(open(os.path.join(src, 'male', 'meta.json')))
    fm = json.load(open(os.path.join(src, 'female', 'meta.json')))
    G = 'mesh_female_kerbalAstronaut01_kerbalGirl_mesh_'
    male_head = _main_texture(mm, 'headMesh01')
    female_head = _main_texture(fm, G + 'polySurface51')
    _rgba(os.path.join(src, 'male', male_head + '.png'), os.path.join(tex_dir, 'kerbalHead.png'))
    _rgba(os.path.join(src, 'female', female_head + '.png'), os.path.join(tex_dir, 'kerbalGirl_06_BaseColor.png'))
    eye = _color255(_part_material(mm, 'eyeballLeft'))         # KSP mat_eyeballs _Color (1,1,1)
    pupil = _color255(_part_material(mm, 'pupilLeft'))          # KSP mat_eyes01 _Color 0.1137 (gamma space) -> 29
    _solid(os.path.join(tex_dir, 'KerbalEyeWhite.png'), eye)
    _solid(os.path.join(tex_dir, 'KerbalPupil.png'), pupil)
    _solid(os.path.join(tex_dir, 'KerbalNoFurMask.png'), (0, 0, 0))   # Fur.frag/FurNormal.frag: alpha = noise*(1-z)*mask.x -> discard
    return male_head, female_head, eye, pupil


def face_id(sex, key):
    """key: '<KSA slot>_<KSP clip>'"""
    return f'{P}_{sex}_KSP_{key}Glb'


def write_xml(mod, built):
    """built: per sex 'M'/'F' -> {'clips': [(core GltfFile id, path in the mod)] (kitten clip copies, Core row order),
    'faces': [('<KSA slot>_<KSP clip>', path in the mod)], 'slots': {KSA slot: [KSP clip names]}, 'bones': skeleton bone count,
    'core_ears': {'DegradedEars': core id, 'UnconsciousEars': core id}}."""
    for s in ('M', 'F'):
        for _, rel in built[s]['clips'] + built[s]['faces']:
            if not os.path.isfile(os.path.join(mod, rel)):
                raise RuntimeError('missing clip for ' + rel)
    def file_id(s, rel):
        return f'{P}.{SEX[s][0]}.{os.path.splitext(os.path.basename(rel))[0]}'
    # --- xml ---
    L = []
    w = L.append
    w('<?xml version="1.0" encoding="utf-8"?>')
    w('<!-- KerbalCrew: Jebediah, Bob and Valentina heads on the kitten EVA rig. Replaces the look of the')
    w('     HunterKitten, BanjoKitten and PolarisKitten characters by patching their Character rows; no game file is changed. -->')
    w('<Assets>')
    w('')
    w('<!--Bodies: kitten skeleton + suit with the KSP Kerbal head skinned onto it; under Head_M the KerbalEye_L/R joints')
    w('    and the KSP face rig (bn_headPivot_b01: jaws, mouth bones, teeth, tongue) with the KSP skin weights-->')
    for s in ('M', 'F'):
        name = SEX[s][1]
        w(f'    <File Id="{P}.{name}" Path="Characters/{name}.glb"/>')
        w(f'    <GltfFile Id="{body_id(s)}">')
        w(f'        <Source Ref="{P}.{name}"/>')
        w('        <!-- slots 0-3 (KerbalEye, KerbalHead, KittenSuit, KerbalHead2) are set by CharacterAvatar from CharacterTextures -->')
        w('        <Materials>')
        w(f'            <Material Name="KerbalTeeth" AssetId="{P}_TeethMaterial"/>')
        w(f'            <Material Name="KerbalPupil" AssetId="{P}_PupilMaterial"/>')
        w('        </Materials>')
        w('    </GltfFile>')
    w('')
    w('<!--Animation clips, one set per body (the two face rigs differ). Kitten clips: the Core clips with the eye joints and')
    w('    the face rig inserted, the face held at the KSP neutral face. KSP_* clips: the KSP facial expressions, each the')
    w('    Core kitten clip of its KSA expression slot with the face rig at the KSP pose KSA samples (t = 1 s).-->')
    for s in ('M', 'F'):
        b = built[s]
        for core_id, rel in b['clips']:
            w(f'    <File Id="{file_id(s, rel)}" Path="{rel}"/>')
        for ksp, rel in b['faces']:
            w(f'    <File Id="{file_id(s, rel)}" Path="{rel}"/>')
        for core_id, rel in b['clips']:
            w(f'    <GltfFile Id="{clip_id(s, core_id)}">')
            w(f'        <Source Ref="{file_id(s, rel)}"/>')
            w(f'        <Skeleton Ref="{body_id(s)}"/>')
            w('    </GltfFile>')
        for ksp, rel in b['faces']:
            w(f'    <GltfFile Id="{face_id(s, ksp)}">')
            w(f'        <Source Ref="{file_id(s, rel)}"/>')
            w(f'        <Skeleton Ref="{body_id(s)}"/>')
            w('    </GltfFile>')
        w('')
    w('<!--Textures and materials-->')
    TEX = [('HeadMale', 'kerbalHead.png'), ('HeadFemale', 'kerbalGirl_06_BaseColor.png'),
           ('EyeWhite', 'KerbalEyeWhite.png'), ('Pupil', 'KerbalPupil.png'), ('NoFurMask', 'KerbalNoFurMask.png')]
    for tid, fn in TEX:
        w(f'    <Texture Id="{P}_{tid}" Path="Textures/{fn}" Category="Default"/>')
    MATS = [('HeadMaleMaterial', 'HeadMale'), ('HeadFemaleMaterial', 'HeadFemale'), ('EyeMaterial', 'EyeWhite'),
            ('PupilMaterial', 'Pupil'), ('TeethMaterial', 'HeadMale')]
    for mid, tid in MATS:
        w(f'    <PbrMaterial Id="{P}_{mid}">')
        w(f'        <Diffuse Ref="{P}_{tid}"/>')
        w('        <Normal Ref="EmptyNormal"/>')
        w('        <AoRoughMetal Ref="EmptyAoRoughMetallic"/>')
        w('    </PbrMaterial>')
    w('')
    for s in ('M', 'F'):
        nm = SEX[s][0]
        w(f'    <CharacterTextures Id="{P}_{nm}Textures">')
        w('        <CharacterBodyMaterial Ref="CharacterBody"/>')
        w(f'        <CharacterHeadMaterial Ref="{P}_Head{nm}Material"/>')
        w(f'        <CharacterEyeMaterial Ref="{P}_EyeMaterial"/>')
        w('    </CharacterTextures>')
    w('')
    w('<!--Cores: mesh order 0 KittyBody, 1 head, 2-3 eyeballs, 4-5 pupils, 6-7 teeth, 8 tongue (female: 8 hair).')
    w('    MaxBoneCount sizes the bone stacks of the pose processors (CatPostAnim): at least the skeleton bone count.-->')
    for s, head in (('M', range(1, 9)), ('F', range(1, 9))):
        nm = SEX[s][0]
        w(f'    <CharacterCore Id="{P}_{nm}Core">')
        w(f'        <BodySource Ref="{body_id(s)}"/>')
        w('        <LeftEyeBoneIndex Name="KerbalEye_L"/>')
        w('        <RightEyeBoneIndex Name="KerbalEye_R"/>')
        w(f'        <MaxBoneCount Value="{max(256, built[s]["bones"])}"/>')
        w('        <HeadMeshIndices>')
        for i in head:
            w(f'            <MeshIndex Value="{i}"/>')
        w('        </HeadMeshIndices>')
        w('        <SuitMeshIndices>')
        w('            <MeshIndex Value="0"/>')
        w('        </SuitMeshIndices>')
        w('    </CharacterCore>')
    w('')
    w('<!--Kerbals have no fur. Characters must carry a fur row, so it targets the small upper-teeth mesh with an all-black mask:')
    w('    the fur shaders discard every shell fragment (mask.x = 0) and add no shell offset (mask.y = 0).-->')
    w(f'    <CharacterFur Id="{P}_NoFur">')
    w('        <FurMeshIndex Value="6"/>')
    w('        <FurShellDepth Value="2"/>')
    w(f'        <FurMaskTexture Ref="{P}_NoFurMask"/>')
    w('    </CharacterFur>')
    w('')
    GROUND = [('AnimIdle', 'KittenAnimIdleGlb'), ('AnimWalk', 'KittenAnimWalkGlb'), ('AnimRun', 'KittenAnimRunGlb'),
              ('AnimLadder', 'KittenAnimLadderGlb'), ('AnimJump', 'KittenAnimJumpGlb'), ('AnimTumble', 'KittenAnimTumbleGlb'),
              ('AnimJumpLand', 'KittenAnimJumpExtroGlb'), ('AnimMoonWalk', 'KittenAnimMoonWalkGlb'),
              ('AnimMoonRun', 'KittenAnimMoonRunGlb'), ('AnimSwim', 'KittenAnimSwimGlb'),
              ('AnimSwimIdle', 'KittenAnimTreadingWaterGlb'), ('AnimSeatedIdle', 'KittenAnimSeatedIdleGlb')]
    MMU = [('MMUMoveLeftLoopAnim', 'KSA_Cat_Anim_MMU_MoveLeftLoopGlb'), ('MMUMoveRightLoopAnim', 'KSA_Cat_Anim_MMU_MoveRightLoopGlb'),
           ('MMUMoveForwardLoopAnim', 'KSA_Cat_Anim_MMU_MoveForwardLoopGlb'), ('MMUMoveBackwardLoopAnim', 'KSA_Cat_Anim_MMU_MoveBackwardLoopGlb'),
           ('MMUMoveUpLoopAnim', 'KSA_Cat_Anim_MMU_MoveUpLoopGlb'), ('MMUMoveDownLoopAnim', 'KSA_Cat_Anim_MMU_MoveDownLoopGlb')]
    for s in ('M', 'F'):
        nm = SEX[s][0]
        c = lambda cid: clip_id(s, cid)
        b = built[s]
        f = lambda ksp: face_id(s, ksp)
        w(f'    <!-- KSP faces by KSA slot, from the KSP Facial Expressions blend tree: Scared = panic (Expression -1),')
        w('         Sad = sad, Happy = happy, Awe = wheee (+1); KSP has no angry or unconscious face (its neutral head_idle),')
        w('         nor life support (Degraded = the first sad face). -->')
        w(f'    <CharacterExpressions Id="{P}_{nm}Expressions">')
        w('        <ExpressionCenterIndex Name="EyeLidJoints_M"/>')
        for tag, slot in (('ScaredExpressions', 'Scared'), ('HappyExpressions', 'Happy'), ('SadExpressions', 'Sad'),
                          ('AngryExpressions', 'Angry'), ('AweExpressions', 'Awe')):
            w(f'        <{tag}>')
            for ksp in b['slots'][slot]:
                w(f'            <GltfFile Ref="{f(f"{slot}_{ksp}")}"/>')
            w(f'        </{tag}>')
        w(f'        <DegradedFace Ref="{f("Degraded_" + b["slots"]["Degraded"][0])}"/>')
        w(f'        <DegradedEars Ref="{c(b["core_ears"]["DegradedEars"])}"/>')
        w(f'        <UnconsciousFace Ref="{f("Unconscious_" + b["slots"]["Unconscious"][0])}"/>')
        w(f'        <UnconsciousEars Ref="{c(b["core_ears"]["UnconsciousEars"])}"/>')
        w('    </CharacterExpressions>')
        w('')
        w(f'    <CharacterMMUAnimations Id="{P}_{nm}MMUAnimations">')
        w(f'        <MMUIdleDefaultAnim Ref="{c("KSA_Cat_Anim_MMU_Idle1Glb")}"/>')
        w('        <MMUIdleActionsAnims>')
        w(f'            <GltfFile Ref="{c("KSA_Cat_Anim_MMU_Idle2Glb")}"/>')
        w(f'            <GltfFile Ref="{c("KSA_Cat_Anim_MMU_Idle3Glb")}"/>')
        w('        </MMUIdleActionsAnims>')
        for tag, cid in MMU:
            w(f'        <{tag} Ref="{c(cid)}"/>')
        w('        <!-- plays on the MMU attachment\'s own skeleton, so Core\'s clip is used as is -->')
        w('        <MMUArmRetractAnim Ref="KSA_MMU_Anim_ArmRetractGlb"/>')
        w('    </CharacterMMUAnimations>')
        w('')
        w(f'    <CharacterGroundAnimations Id="{P}_{nm}GroundAnimations">')
        for tag, cid in GROUND:
            w(f'        <{tag} Ref="{c(cid)}"/>')
        w('        <AnimSeatedIdleActions>')
        w(f'            <GltfFile Ref="{c("KittenAnimSeatedShuffleGlb")}"/>')
        w('        </AnimSeatedIdleActions>')
        w('    </CharacterGroundAnimations>')
        w('')
    w('<!--Crew: Hunter = Jebediah, Banjo = Bob, Polaris = Valentina. Personality, helmet, visor, MMU and ear masks stay Core\'s.-->')
    for cid, s, who in (('HunterKitten', 'M', 'Jebediah'), ('BanjoKitten', 'M', 'Bob'), ('PolarisKitten', 'F', 'Valentina')):
        nm = SEX[s][0]
        w(f'    <!-- {who} -->')
        w(f'    <Character Id="{cid}" Modify="Patch">')
        w(f'        <CharacterCore Ref="{P}_{nm}Core"/>')
        w(f'        <CharacterTextures Ref="{P}_{nm}Textures"/>')
        w(f'        <CharacterFur Ref="{P}_NoFur"/>')
        w(f'        <CharacterExpressions Ref="{P}_{nm}Expressions"/>')
        w(f'        <CharacterMMUAnimations Ref="{P}_{nm}MMUAnimations"/>')
        w(f'        <CharacterGroundAnimations Ref="{P}_{nm}GroundAnimations"/>')
        w(f'        <AnimHelmetMask Ref="{clip_id(s, "KittenAnimHelmetMaskGlb")}"/>')
        w(f'        <BlinkAnim Ref="{clip_id(s, "KSA_Cat_Anim_BlinkGlb")}"/>')
        w('    </Character>')
        w('')
    w('</Assets>')

    open(os.path.join(mod, 'KerbalCrewAssets.xml'), 'w', encoding='utf-8').write('\n'.join(L) + '\n')


def write_mod_toml(mod):
    open(os.path.join(mod, 'mod.toml'), 'w', encoding='utf-8').write(
        '# KerbalCrew - Jebediah, Bob and Valentina on the kitten EVA rig\n'
        '# the id of the mod is the folder name\n'
        'name = "KerbalCrew"\n'
        '\n'
        'assets = [\n'
        '    "KerbalCrewAssets.xml",\n'
        ']\n')
