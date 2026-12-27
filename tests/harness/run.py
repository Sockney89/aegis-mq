#!/usr/bin/env python3
"""Run the aegis-mq integration harness.

    python tests/harness/run.py              # full matrix (except soak)
    python tests/harness/run.py --soak       # include long-running tests
    python tests/harness/run.py --tls-pfx cert.pfx
    python tests/harness/run.py -k websocket

The server binary defaults to <repo>/aegis-mq.exe (or aegis-mq on POSIX) and is
built with `aegis build` when missing, unless --no-build is given.
"""

import argparse
import os
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=None, help="path to the aegis-mq executable")
    ap.add_argument("--soak", action="store_true", help="include long-running soak tests")
    ap.add_argument("--tls-pfx", default=None, help="PKCS#12 bundle for the opt-in TLS tests")
    ap.add_argument("--no-build", action="store_true", help="never invoke aegis build")
    ap.add_argument("-k", "--pattern", default=None, help="only tests whose name contains this")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    binary = Path(args.binary) if args.binary else REPO / ("aegis-mq.exe" if os.name == "nt" else "aegis-mq")
    if not binary.exists() and not args.no_build:
        aegis = os.environ.get("AEGIS", "aegis")
        print("building with %s build ..." % aegis)
        subprocess.run([aegis, "build"], cwd=str(REPO), check=True)
    if not binary.exists():
        sys.exit("server binary not found: %s" % binary)

    os.environ["AEGIS_MQ_BINARY"] = str(binary)
    os.environ["AEGIS_MQ_SOAK"] = "1" if args.soak else ""
    if args.tls_pfx:
        os.environ["AEGIS_MQ_TEST_PFX"] = args.tls_pfx

    loader = unittest.TestLoader()
    if args.pattern:
        loader.testNamePatterns = ["*%s*" % args.pattern]
    suite = loader.discover(str(HERE), pattern="test_*.py", top_level_dir=str(HERE.parent))
    verbosity = 2 if args.verbose else 1
    result = unittest.TextTestRunner(verbosity=verbosity).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
