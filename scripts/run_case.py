#!/usr/bin/env python3
"""Zero-argument entry point for agent harnesses.

Reads ``/input/case.json`` (or ``./case.json``) and writes ``/app/output``
(or ``./output``) with the full result set.  Equivalent to::

    python3 scripts/litsearch.py run --case /input/case.json --out /app/output

Exists so that an agent with a single "run this script" tool does not need to
assemble arguments or discover paths.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from litsearch import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(["run"]))
