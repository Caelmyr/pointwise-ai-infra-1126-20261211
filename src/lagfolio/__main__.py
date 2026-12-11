import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from lagfolio.desk import Desk, GET, POST, query
from lagfolio.examples import bench, demo, fuzz
from lagfolio.rules import Reject, encode
from lagfolio.web import Server, invalid_constant


def parser():
    root = argparse.ArgumentParser(
        prog="lagfolio", description="Clock comparison and trace slice desk"
    )
    root.add_argument("--db", type=Path)
    commands = root.add_subparsers(dest="action", required=True)
    for action in POST:
        commands.add_parser(action).add_argument("document")
    for action, (_, _, required, optional) in GET.items():
        item = commands.add_parser(action)
        for key in required:
            item.add_argument(key)
        for key in optional:
            item.add_argument(f"--{key}")
    commands.add_parser("demo")
    run = commands.add_parser("serve")
    run.add_argument("--host", default="127.0.0.1")
    run.add_argument("--port", type=int, default=22891)
    timing = commands.add_parser("bench")
    timing.add_argument(
        "--count", type=int, choices=range(1, 4097), metavar="1..4096", default=1024
    )
    timing.add_argument(
        "--runs", type=int, choices=range(1, 21), metavar="1..20", default=5
    )
    mixing = commands.add_parser("fuzz")
    mixing.add_argument("--seed", type=int, default=827)
    mixing.add_argument(
        "--rounds", type=int, choices=range(1, 101), metavar="1..100", default=25
    )
    return root


def document(value):
    if value == "-":
        value = sys.stdin.read()
    elif value.startswith("@"):
        value = Path(value[1:]).read_text(encoding="utf-8")
    return json.loads(value, parse_constant=invalid_constant)


def command(args, factory):
    action = args.action
    if action == "bench":
        return bench(args.count, args.runs)
    if action == "fuzz":
        return fuzz(args.seed, args.rounds)
    if action == "demo":
        if args.db is not None:
            return demo(factory(args.db))
        with TemporaryDirectory() as directory:
            return demo(factory(Path(directory) / "demo.sqlite3"))
    if args.db is None:
        raise Reject("database", "Specify a persistent cabinet with --db", 400)
    desk = factory(args.db)
    if action == "serve":
        with Server((args.host, args.port), desk) as server:
            print(encode({"port": server.server_port}), flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
        return None
    if action in POST:
        return desk.call(action, document(args.document))
    return desk.call(
        action,
        query(
            action,
            {
                key: value
                for key, value in vars(args).items()
                if key not in ("action", "db") and value is not None
            },
        ),
    )


def main(argv=None, factory=Desk):
    args = parser().parse_args(argv)
    try:
        result = command(args, factory)
        if result is not None:
            print(encode(result))
        return 0
    except Reject as error:
        payload = {"code": error.code, "message": str(error)}
        if error.detail is not None:
            payload["detail"] = error.detail
        print(encode(payload), file=sys.stderr)
    except (OSError, ValueError, UnicodeError, RecursionError) as error:
        print(encode({"code": "input", "message": str(error)}), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
