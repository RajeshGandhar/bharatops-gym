"""Stand-in for the POSIX-only `termios` module; see fcntl.py in this folder."""


class error(Exception):
    pass


def __getattr__(name):
    raise AttributeError(f"termios.{name} is not available on Windows (verify.py stand-in)")
