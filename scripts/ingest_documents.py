"""Download, process and index the five papers. Usage: python scripts/ingest_documents.py"""

import argparse
import sys

import _bootstrap  # noqa: F401

from app.core.config import get_settings
from app.core.container import build_services
from app.core.logging import configure_logging


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="re-embed chunks that did not change")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    services = build_services(settings)
    status = services.ingestion.run(force=args.force)
    for doc in services.ingestion.documents():
        print(f"{doc['short_name']:<12} {doc['status']:<10} "
              f"{doc['page_count']:>3} pages {doc['chunk_count']:>4} chunks")
    print(f"Ingestion {status['state']}. Vectors in index: {services.store.size}")
    if status["error"]:
        print(status["error"], file=sys.stderr)
    return 0 if status["state"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
