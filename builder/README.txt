KerbalCrew builder 1.3
======================
Puts Jebediah's, Bob's and Valentina's heads on the Kitten Space Agency crew.
Hunter becomes Jeb, Banjo becomes Bob and Polaris becomes Val. The kitten suit, helmet,
visor, EVA pack and every animation stay the same. The faces use KSP's own face rig and
KSP's own facial expressions (panic, happy, 'wheee', sad).

This download contains no KSP or KSA game files. It builds the KerbalCrew mod on your own
computer from your own installs. You need:
  - Kitten Space Agency (made for build 2026.11.25.5949)
  - Kerbal Space Program 1.12.x (Steam or GOG; the base game is enough)

HOW TO USE
  Windows
    1. Unzip the whole download (right-click the zip, Extract All).
    2. Double-click "KerbalCrew Builder.bat".
    Python is included in the runtime folder, so there's nothing else to install and
    nothing to download. If Windows warns that the file came from the internet, click
    "More info", then "Run anyway".

  Linux
    1. Extract the download (right-click > Extract here).
    2. Double-click "KerbalCrew Builder.sh". If your file manager asks, choose
       Execute / Run.
    It uses the Python 3 that comes with Linux. On the first run it fetches the packages
    it needs (about 35 MB) into a .packages folder next to it; pip and venv are not
    needed. For the window you need Python's tkinter: python3-tk (Ubuntu, Debian, Mint),
    tk (Arch) or python3-tkinter (Fedora). Without it, the builder runs in a terminal
    window instead.

  In the builder window, check the two game folders it found (use Browse... if one is
  missing), then click "Build and install". It takes a minute or two.

  When it's done, start KSA. A "MOD FOUND" popup asks about 'KerbalCrew'; click Enable.
  If you clicked No before, turn it on in Settings > Mods.

  The mod is installed in KSA's own per-user mods folder, so no admin rights are needed:
    Windows:  Documents\My Games\Kitten Space Agency\mods\KerbalCrew
    Linux:    ~/Documents/My Games/Kitten Space Agency/mods/KerbalCrew
              (your Documents folder, the same one KSA uses for its settings)

IF YOU GOT IT AS THE KerbalCrew MOD (BOREA)
  The Borea download is the KerbalCrew mod folder itself, with this builder inside it in
  the Builder folder. Run the builder from there the same way. It builds the mod into that
  KerbalCrew folder, wherever your mod manager keeps it (the window shows "Install to: this
  KerbalCrew mod folder"), and leaves the Builder folder alone. Updating or reinstalling
  KerbalCrew through the manager brings back the unbuilt folder: run the builder again then.

UPDATING FROM AN EARLIER BUILDER
  Run the new builder the same way. It replaces the KerbalCrew folder it made before.

RUNNING IT WITHOUT THE WINDOW (optional)
  Windows:  "KerbalCrew Builder.bat" --ksp "D:\SteamLibrary\steamapps\common\Kerbal Space Program"
  Linux:    ./"KerbalCrew Builder.sh" --cli
  Options:
    --ksa "PATH"            your KSA folder (the one containing Content)
    --ksp "PATH"            your KSP folder
    --install-to content    install into <KSA>/Content/KerbalCrew instead
    --install-to here       build into the KerbalCrew mod folder this builder came in
                            (the default when it came inside one)
    --out "PATH"            only build into PATH/KerbalCrew, don't install
    --yes                   don't ask questions

REMOVING IT
  Untick KerbalCrew in KSA's Settings > Mods, or delete the KerbalCrew folder listed above.

WHAT THE BUILDER DOES
  1. It reads the Kerbal heads of KSP's crew portraits (meshes, bones, skin weights and
     textures) and KSP's facial-expression animations from KSP's sharedassets0.assets
     into a temporary folder, which is deleted afterwards.
  2. It puts each head on the kitten rig from your KSA install:
       - The kitten suit and skeleton are kept.
       - Two eye joints are added so the eyes follow what the kittens look at.
       - KSP's face bones are added under the kitten head, and the head keeps its KSP
         skin weights, so it moves exactly as it does in KSP.
       - The head sits on the suit collar the way it sits on the KSP suit, scaled to fit
         inside the kitten helmet.
       - The kitten animation clips are copied with those bones added, and each KSP
         expression becomes a KSA expression clip.
  3. It writes the textures and the mod's content file. The content file patches the three
     crew Character rows; no game file is changed.
  4. It checks the result against the game's loading rules. Nothing is installed if a
     check fails.

LIMITS
  - The names Hunter, Banjo and Polaris are written into the game's code, so only the looks
    change.
  - KSA shows each expression as one still pose, so KSP's moving faces become their pose
    at one second. KSP has no angry face, so Gruff crew show KSP's neutral face.
  - A KSA update that changes the kitten rig or the character rows may need a new builder.
    The builder stops with a message instead of installing something broken.

SHARING
  Share this builder, not the KerbalCrew folder it makes. The built mod contains art from
  your own copy of KSP (c) Take-Two Interactive / Private Division.

THIRD-PARTY SOFTWARE
  Windows download: runtime\ is Python 3.12.10 from python.org (PSF licence, see
  runtime\LICENSE.txt) with UnityPy (MIT), numpy (BSD), Pillow (MIT-CMU), lz4 (BSD),
  brotli (MIT), texture2ddecoder (MIT), astc-encoder-py (MIT), archspec (MIT/Apache-2.0),
  fsspec (BSD), attrs (MIT) and tpk_ar (MIT); each package's licence is in its
  *.dist-info folder. runtime\msvcp140.dll is Microsoft's redistributable C++ runtime.
  Linux download: wheels\tpk_ar-0.2.4 (MIT), because PyPI offers it as source only.
