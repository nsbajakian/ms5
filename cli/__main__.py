"""Run the command-line tool: ``python -m cli``."""

import sys

from cli import main

raise SystemExit(main(sys.argv[1:]))
