"""Run the ten evaluation questions.

  python scripts/run_evaluation.py                    full run, needs OPENAI_API_KEY
  python scripts/run_evaluation.py --mode retrieval   search metrics only, no key needed
"""

import argparse
import sys

import _bootstrap  # noqa: F401

from app.core.config import get_settings
from app.core.container import build_services
from app.core.errors import AppError
from app.core.logging import configure_logging


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--mode", choices=("full", "retrieval"), default="full")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    try:
        run = build_services(settings).evaluation.run(args.mode)
    except AppError as exc:
        print(f"Evaluation stopped: {exc.message}", file=sys.stderr)
        return 1
    for result in run["results"]:
        print(f"{result['id']:<4} {result['type']:<40} overall={result['scores']['overall']}")
    print("\nAggregate (mean over applicable questions)")
    for name, value in run["aggregate"].items():
        print(f"  {name:<22} {'n/a' if value is None else value}")
    print(f"\nSaved evaluation/results/{run['run_id']}.json and .csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())
