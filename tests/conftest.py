"""On Windows, let `verifiers` import by way of two small stand-ins. See findings/."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHIM = str(ROOT / "tools" / "winshim")
if sys.platform == "win32" and SHIM not in sys.path:
    sys.path.append(SHIM)
    os.environ["PYTHONPATH"] = os.pathsep.join(x for x in (os.environ.get("PYTHONPATH"), str(ROOT), SHIM) if x)
