"""
`source | filter | action` pipelines: their stages, checked and run. `musicctl.language` reads them.

Whichever module is imported first, the stages are registered in one order.
"""

from . import stages as stages
