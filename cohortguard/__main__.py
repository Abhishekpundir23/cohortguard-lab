import argparse


def main():
    parser = argparse.ArgumentParser(description="Synthetic server-workload containment laboratory")
    commands = parser.add_subparsers(dest="command", required=True)
    bench = commands.add_parser("bench", help="run deterministic store-level comparisons")
    bench.add_argument("--output", default="work/benchmark")
    smoke = commands.add_parser("smoke", help="verify real isolated Linux worker and sink behavior")
    smoke.add_argument("--output", default="work/docker-smoke")
    smoke.add_argument("--image", default="python:3.12.15-slim")
    serve = commands.add_parser("serve", help="start the loopback research API")
    serve.add_argument("--db", default="work/lab.sqlite")
    serve.add_argument("--token-file", default="work/control.token")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--image", default="python:3.12.15-slim")
    args = parser.parse_args()
    if args.command == "bench":
        from . import bench as benchmark
        benchmark.main(["--output", args.output])
    elif args.command == "smoke":
        from .smoke import main as run_smoke
        run_smoke(["--output", args.output, "--image", args.image])
    else:
        from .server import serve as run_server
        from pathlib import Path
        Path(args.db).parent.mkdir(parents=True, exist_ok=True)
        run_server(args.db, args.token_file, args.port, args.image)


if __name__ == "__main__":
    main()
