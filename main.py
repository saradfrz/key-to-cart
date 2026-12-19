import argparse
from app.utils.config import load_config
from app.utils.logger import setup_logger
from app.pipeline.invoice_pipeline import InvoicePipeline


def main():
    parser = argparse.ArgumentParser(description="KeyToCart")
    commands = parser.add_subparsers(dest="command", required=True)
    download = commands.add_parser("download", help="Download missing receipts")
    group = download.add_mutually_exclusive_group()
    group.add_argument("--nf", action="append", help="Refresh an ID or 44-digit key (repeatable)")
    group.add_argument("--failed", action="store_true", help="Retry failed downloads")
    group.add_argument("--all", action="store_true", help="Refresh all input receipts")
    commands.add_parser("process", help="Convert saved HTML to CSV offline")
    args = parser.parse_args()
    config = load_config("config.json")
    log = setup_logger(config.dir.logs)
    log.info("Starting %s for %s", args.command, config.year)
    try:
        pipeline = InvoicePipeline(config)
        if args.command == "process":
            return pipeline.process()
        return pipeline.download(args.nf, args.failed, args.all)
    except Exception:
        log.exception("%s aborted", args.command)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
