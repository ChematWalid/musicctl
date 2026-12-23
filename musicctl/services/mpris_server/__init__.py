"""
Puts an mpv that musicctl started on the session bus (MPRIS), for media keys, desktops and headsets.

It is a process of its own, `python -m musicctl.services.mpris_server CONFIG FOLDER`, which
`control/start.py` starts for the player with the files in FOLDER. It ends with that player, because
then mpv's socket closes. `mpris.py` is the other side: it reads and controls the players on the bus.
"""
