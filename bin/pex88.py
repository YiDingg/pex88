#!/usr/bin/python3
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pex88.cli import main

if __name__ == "__main__":
    sys.exit(main())
