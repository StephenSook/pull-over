#!/usr/bin/env python3
"""Check published result counts and the Devpost image inventory offline."""


def main():
    import argparse
    import sys
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", required=True)
    parser.parse_args()
    sys.path.append(str(Path(__file__).resolve().parent))
    from verify_evidence import ROOT, published

    try:
        results = published(ROOT, "all")
    except (OSError, ValueError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(f"MATCH README.md, JUDGES.md, docs/devpost/README.md ({', '.join(results)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
