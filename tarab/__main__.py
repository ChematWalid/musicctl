"""Allow `python -m tarab`."""

import sys

from .cli import main

sys.exit(main())
