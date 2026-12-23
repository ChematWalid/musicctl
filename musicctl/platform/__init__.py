"""
All that depends on the operating system, one module per job.

Callers import `platform.JOB` and never ask which system it is: that module takes its functions from
`posix/JOB.py`. Nothing outside this folder uses `fcntl`, `/proc`, `/bin/sh`, `systemctl`, `busctl` or
`xdg-open`; `tests/test_architecture.py` checks it.
"""
