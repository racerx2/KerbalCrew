"""Placement of the KSP Kerbal heads in the KSA kitten's bind space (glTF Y-up, metres).

Both heads face +Z with +Y up, exactly like the kitten, so the fit is one uniform scale + translation, and it is
the same for both heads: kerbalMale and kerbalFemale share the KSP rig (same neck, same head pivot, same suit),
so one transform keeps each head where KSP has it.

The head sits on the kitten suit the way it sits on the KSP suit: the top of the KSP suit collar at the front
(KSP_COLLAR_FRONT_Y) lands on the top of the kitten suit collar at the front (KITTEN_COLLAR_FRONT_Y). That keeps
KSP's chin above the collar, so the open-mouth expressions show their lower lip and teeth as they do in KSP.
HEAD_SCALE is then the largest scale at which both heads, in every KSP expression, stay at least 5 mm inside
the kitten helmet and visor. x and z centre the male head on the kitten head (TARGET_CENTER_Z), as before.

The constants were measured on KSP 1.12.5 and KSA 2026.11.25.5949:
  KSP_COLLAR_FRONT_Y     highest body01 vertex (prefab rest pose, mirrored) within 10 deg of straight ahead of
                         and 0.2 m from the bn_neck01 axis: 0.3489 for kerbalMale and kerbalFemale alike
  KITTEN_COLLAR_FRONT_Y  the same measure on the kitten suit (KittyBody, bind pose) about the Neck_M axis: 0.5242
  HEAD_SCALE             1.21 (the male head is the tighter fit, at the top edge of its sides)
  KITTEN_HEAD_M          Head_M bind position (checked by the builder against the player's KSA)
"""
import numpy as np
from .unityhead import Prefab

HEAD_SCALE = 1.21
KSP_COLLAR_FRONT_Y = 0.3489
KITTEN_COLLAR_FRONT_Y = 0.5242
KITTEN_HEAD_M = np.array([0.0, 0.5399, -0.0208])      # Head_M bind position
TARGET_CENTER_Z = -0.016                               # kitten head bbox centre (z)


def eye_centres(p):
    return (p.bone_world_gltf('jntDrv_l_eye01')[:3, 3], p.bone_world_gltf('jntDrv_r_eye01')[:3, 3])


def placement(src, sex, scale=HEAD_SCALE):
    """Return (scale, translation, parts, prefab) so that p_kitten = scale * p_kerbal + translation."""
    pm = Prefab(f'{src}/male')
    allm = np.vstack([x['pos'] for x in pm.parts()])
    s = scale
    t = np.array([-s * (allm[:, 0].min() + allm[:, 0].max()) / 2,                   # centre x
                  KITTEN_COLLAR_FRONT_Y - s * KSP_COLLAR_FRONT_Y,                       # KSP collar on the kitten collar
                  TARGET_CENTER_Z - s * (allm[:, 2].min() + allm[:, 2].max()) / 2])     # centre z on the kitten head
    p = pm if sex == 'male' else Prefab(f'{src}/female')
    return s, t, p.parts(), p
