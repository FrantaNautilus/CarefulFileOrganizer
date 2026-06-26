"""Command-line interface for CarefulFileOrganizer."""

import argparse
import sys

from carefulfileorganizer import __version__


def main():
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="carefulfileorganizer",
        description="Smart File Organizer with Git-like workflow",
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Web UI server command
    server_parser = subparsers.add_parser("serve", help="Start the web UI server")
    server_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host to bind to (default: 127.0.0.1)",
    )
    server_parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port to bind to (default: 8000)",
    )

    # Version command
    subparsers.add_parser("version", help="Show version information")

    args = parser.parse_args()

    if args.command == "serve":
        try:
            from carefulfileorganizer.webui import run_server
            print(f"Starting CarefulFileOrganizer Web UI at http://{args.host}:{args.port}")
            run_server(host=args.host, port=args.port)
        except ImportError:
            print("Error: WebUI dependencies not installed.")
            print("Install with: pip install carefulfileorganizer[webui]")
            sys.exit(1)

    elif args.command == "version":
        print(f"CarefulFileOrganizer v{__version__}")

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
