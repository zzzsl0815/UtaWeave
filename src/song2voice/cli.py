"""Start the MIDI and reference-audio singer."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(prog="utaweave", description=__doc__)
    serve_parser = parser.add_subparsers(dest="command", required=True).add_parser(
        "serve", help="打开本机生成页"
    )
    serve_parser.add_argument("--config", type=Path, default=Path("configs/web.local.json"))
    serve_parser.add_argument("--port", type=int, default=8770)
    args = parser.parse_args()
    from .web.server import serve

    serve(args.config, args.port)
