"""``python -m parola`` and the frozen Windows executable both enter through here."""

import sys

from parola.cli import main

if __name__ == "__main__":
    sys.exit(main())
