"""Entrypoint for the frozen CLI and its server subprocess."""

import os
import sys

from src import cli, server


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--_beanrunner-server":
        # PyInstaller modifies this variable; child jobs should use system libraries.
        original = os.environ.pop("LD_LIBRARY_PATH_ORIG", None)
        if original is None:
            os.environ.pop("LD_LIBRARY_PATH", None)
        else:
            os.environ["LD_LIBRARY_PATH"] = original
        return server.main(sys.argv[2:])
    return cli.main()


if __name__ == "__main__":
    raise SystemExit(main())
