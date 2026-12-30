"""Allow `python -m musicctl`, which timers of an older version say."""

import sys

from tarab.cli import main

if __name__ == "__main__":
    sys.exit(main())
