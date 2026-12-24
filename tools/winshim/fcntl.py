"""Stand-in for the POSIX-only `fcntl` module, used by verify.py on Windows only.

verifiers 0.5.2 imports `fcntl` at start-up, for lock files around remote Prime
sandboxes and Docker Compose. Validation with the local subprocess runtime never
takes those locks. This file lets the import succeed and refuses to pretend: any
real use of a lock raises. It is not part of the bharatops-gym package.
"""

LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN = 1, 2, 4, 8


def flock(fd, operation):
    raise NotImplementedError("fcntl.flock is not available on Windows (verify.py stand-in)")


def __getattr__(name):
    raise AttributeError(f"fcntl.{name} is not available on Windows (verify.py stand-in)")
