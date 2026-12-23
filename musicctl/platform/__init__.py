"""
All that depends on the operating system, one module per job.

Callers import `platform.JOB` and never ask which system it is: that module takes the same
functions from `posix/JOB.py` or `windows/JOB.py`. Nothing outside this folder uses what only one system
has; `tests/test_architecture.py` checks both.
"""
