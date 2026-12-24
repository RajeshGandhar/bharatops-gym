# `verifiers` 0.5.2 cannot be imported on Windows

Not sent to anyone. The owner of this repository can decide whether to report it.

**What happens.** On Windows 11 with Python 3.13, `import verifiers.v1` fails:

```
File ".../verifiers/v1/runtimes/limiters.py", line 11, in <module>
    import fcntl
ModuleNotFoundError: No module named 'fcntl'
```

If `fcntl` is present, the same happens with `termios`. Both modules exist only on Unix. They are imported at the top of files that every command loads, so `vf-validate --help` fails too.

**Why it matters.** `pip install verifiers` succeeds on Windows and nothing in the package metadata says that it will not run.

**Smallest fix.** Import the two modules inside the functions that use them, or declare the supported systems in the package classifiers and README.

**What this project does.** `tools/winshim/` holds two small stand-in modules that raise an error if a function in them is really called. `verify.py` and the tests add that folder to the module path on Windows only. With them, `vf-validate` with the `subprocess` runtime works. On Linux nothing is changed. The library's own `scratchpad` environment validates with them as well.

**Seen in:** verifiers 0.5.2 from PyPI, December 2026.
