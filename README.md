# KerbalCrew

Puts Jebediah's, Bob's and Valentina's heads on the Kitten Space Agency crew, with KSP's own
face rig and KSP's own facial expressions. Hunter becomes Jeb, Banjo becomes Bob and Polaris
becomes Val; the kitten suit, helmet, visor, EVA pack and every animation stay.

**This repository and its downloads contain no KSP or KSA files.** KSP's art can't be shared,
so KerbalCrew is a builder: it reads the Kerbal heads from *your own* Kerbal Space Program 1.12.x
on your computer and builds the mod there. Made for KSA build 2026.11.25.5949.

## Install

**With Borea** (the KSA content manager): install KerbalCrew, then open its mod folder,
then `Builder`, and run `KerbalCrew Builder.bat` (Windows) or `KerbalCrew Builder.sh`
(Linux). It builds the Kerbals into that same folder. Run it again after every KerbalCrew
update and after a KSA or KSP update.

**By hand**: from the [latest release](https://github.com/racerx2/KerbalCrew/releases/latest)
take `KerbalCrew-Builder-<version>-Windows.zip` or `-Linux.zip`, unzip it anywhere and run
the builder. It installs into KSA's own mods folder
(`Documents/My Games/Kitten Space Agency/mods/KerbalCrew`). Start KSA and click Enable when
the "MOD FOUND" popup asks about KerbalCrew.

Windows needs nothing else (Python is included). Linux uses the system's Python 3 and fetches
the packages it needs on the first run; the builder window needs tkinter (`python3-tk`).

Details, options and limits: [builder/README.txt](builder/README.txt).

## Release files

| File | What it is |
|---|---|
| `KerbalCrew-<v>.zip` | The KerbalCrew mod folder, unbuilt, with the builder for Windows and Linux inside (what Borea installs) |
| `KerbalCrew-<v>-windows.zip`, `-linux.zip` | The same for one platform (Borea takes the one for your system) |
| `KerbalCrew-Builder-<v>-Windows.zip`, `-Linux.zip`, `-Linux.tar.gz` | The builder on its own, for installing by hand |

## Sharing

Share the builder, not the KerbalCrew folder it builds: that folder holds art from your own
copy of Kerbal Space Program, © Take-Two Interactive / Private Division, for your personal use.
Not affiliated with or endorsed by Take-Two, Private Division or the makers of Kitten Space Agency.

## Building the release archives

`python3 package.py 1.3.0 dist` with the Windows runtime in `runtime-win/` (or
`KERBALCREW_WIN_RUNTIME`); [borea/windows-runtime.txt](borea/windows-runtime.txt) lists what it
holds. `borea/` has the unbuilt mod's placeholder `mod.toml` and `README.txt`, and the Borea
listing document.

Builder code: MIT, see [LICENSE](LICENSE).
