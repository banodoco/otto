#!/usr/bin/env python3
"""The candidate's added tool: ``reconcile verify-window`` (inert fixture data).

A new declared operation, so the candidate's ``[[contributes.tools]]`` lists two
operations where the previous source listed one. Never imported, only hashed.
"""
import argparse


def main(argv=None):
    parser = argparse.ArgumentParser(prog="verify-window")
    parser.add_argument("operation", choices=["verify-window"])
    parser.add_argument("--root", default=".")
    parser.parse_args(argv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
