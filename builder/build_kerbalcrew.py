"""KerbalCrew builder - run this (or the 'Build KerbalCrew' script for your system)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kerbalcrew.build import main  # noqa: E402

if __name__ == '__main__':
    sys.exit(main())
