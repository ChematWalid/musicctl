"""
The built-in pipeline stages, and what a new one needs.

A stage turns the tracks of the previous stage into new tracks; actions pass their input on,
so they can be chained. `base.py` describes how to add one.

Importing the modules registers their stages, which are listed in this order.
"""

from __future__ import annotations

# isort: off
from . import sources as sources
from . import filters as filters
from . import duplicates as duplicates
from . import actions as actions
# isort: on

from .base import STAGES as STAGES
from .base import RaisingParser as RaisingParser
from .base import Run as Run
from .base import Stage as Stage
from .base import stage as stage
from .evaluator import execute as execute
