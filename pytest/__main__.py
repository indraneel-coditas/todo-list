"""Entry point so ``python3 -m pytest`` works with the local shim."""

import sys

from pytest import main

if __name__ == "__main__":
    sys.exit(main())
