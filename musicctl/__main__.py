"""Allow `python -m musicctl`."""

import sys

from .cli import main

sys.exit(main())
