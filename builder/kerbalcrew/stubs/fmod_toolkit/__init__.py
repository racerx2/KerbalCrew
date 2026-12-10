"""Stand-in for fmod_toolkit (FMOD audio decoding).

UnityPy.export imports fmod_toolkit at module load (AudioClipConverter), but the KerbalCrew build never
reads audio. The real package ships FMOD's proprietary libraries, so the builder carries this stand-in
instead; it is placed at the END of sys.path, so a real fmod_toolkit, if installed, still wins.
"""


def raw_to_wav(*args, **kwargs):
    raise RuntimeError('audio decoding is not available in the KerbalCrew builder')
