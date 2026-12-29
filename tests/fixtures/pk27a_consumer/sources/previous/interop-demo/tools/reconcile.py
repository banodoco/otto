#!/usr/bin/env python3
"""The pack's declared tool: ``reconcile compare-windows`` (inert fixture data).

This file is pack content: the trust grant records the digest of the whole pack
tree, so editing this file without a new grant is refused as ``untrusted-bytes``.
It is never imported by the test suite, only hashed.
"""
import argparse


def main(argv=None):
    parser = argparse.ArgumentParser(prog="reconcile")
    parser.add_argument("operation", choices=["compare-windows"])
    parser.add_argument("--root", default=".")
    parser.parse_args(argv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
