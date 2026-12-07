"""Run the local MongoDB teaching project, verify it, or open mongosh."""

import argparse
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
import time

from pymongo import MongoClient
from pymongo.errors import PyMongoError
import uvicorn

from school.api import create_app
from school.database import BASELINE, DEMO, run_index_experiment, seed_pair, verify_migration
from school.fixtures import open_source
from school.queries import Query, Status, as_mongosh, verify_queries

ROOT = Path(__file__).resolve().parent
MONGO_PORT = 27028
WEB_PORT = 8765


def binary(name):
    supplied = os.environ.get("SCHOOL_" + name.upper())
    prefix = "mongodb-" if name == "mongod" else "mongosh-"
    candidates = [supplied] if supplied else [
        *map(str, sorted(ROOT.parent.parent.glob(f"{prefix}*/bin/{name}"))), shutil.which(name),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return str(Path(candidate).resolve())
    raise RuntimeError(f"Cannot find {name}. Set SCHOOL_{name.upper()} to its executable path.")


def available_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def managed_mongo(port=0):
    port = port or available_port()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as exc:
            raise RuntimeError(f"MongoDB port {port} is in use. Choose a different --mongo-port.") from exc
    with TemporaryDirectory(prefix="school-explorer-") as tmp:
        db_path = (Path(tmp) / "data").resolve()
        db_path.mkdir()
        logfile = Path(tmp) / "mongod.log"
        with logfile.open("wb") as output:
            process = subprocess.Popen(
                [binary("mongod"), "--dbpath", str(db_path), "--bind_ip", "127.0.0.1", "--port", str(port)],
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
            )
            client = MongoClient(
                f"mongodb://127.0.0.1:{port}/?directConnection=true",
                serverSelectionTimeoutMS=500, connectTimeoutMS=500, tz_aware=True,
            )
            try:
                deadline = time.monotonic() + 16
                while time.monotonic() < deadline and process.poll() is None:
                    try:
                        options = client.admin.command("getCmdLineOpts")
                        actual = options["parsed"].get("storage", {}).get("dbPath")
                        if not actual or Path(actual).resolve() != db_path:
                            raise RuntimeError("The listener does not own this run's temporary database directory.")
                        break
                    except PyMongoError:
                        time.sleep(0.12)
                else:
                    tail = "\n".join(logfile.read_text(errors="replace").splitlines()[-5:])
                    raise RuntimeError(f"Could not start the isolated MongoDB instance.\n{tail}")
                yield client, port
            finally:
                client.close()
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


def prepare(client, *, small=False):
    counts = seed_pair(client, small=small)
    with closing(open_source(small=small)) as source:
        if verify_migration(client[DEMO], source) != counts:
            raise RuntimeError("Demo fixture counts differ from the baseline.")
        cases = verify_queries(client[BASELINE], source)
    benchmark = run_index_experiment(client.school_explorer_index_lab)
    return counts, cases, benchmark


def serve(args):
    with managed_mongo(args.mongo_port) as (client, port):
        counts, cases, benchmark = prepare(client)
        print(f"School Data Explorer   http://127.0.0.1:{args.web_port}/", flush=True)
        print(f"MongoDB shell          mongodb://127.0.0.1:{port}/{DEMO}", flush=True)
        print(f"Migration verified     {counts} · {cases} SQL/MongoDB query comparisons", flush=True)
        app = create_app(client, counts, cases, benchmark)
        uvicorn.run(app, host="127.0.0.1", port=args.web_port)


def verify(args):
    with managed_mongo() as (client, _):
        counts, cases, benchmark = prepare(client, small=args.small)
        print(json.dumps({
            "sourceRowsVerified": counts, "matchingQueryCases": cases, "indexExperiment": benchmark,
        }, indent=2))


def shell(args):
    db_name = BASELINE if args.baseline else DEMO
    uri = f"mongodb://127.0.0.1:{args.mongo_port}/{db_name}?directConnection=true&serverSelectionTimeoutMS=3000"
    argv = [binary("mongosh"), uri, "--norc"]
    if args.query:
        identifier = args.id or (101 if args.query in (Query.STUDENT_COURSES, Query.STUDENT_GRADES) else 201)
        status = Status.PENDING if args.query == Query.PENDING_GRADES else args.status
        expression = as_mongosh(db_name, args.query, identifier, args.course_id, status)
        if args.print_query:
            print(expression, flush=True)
        argv += ["--quiet", "--eval", f"printjson({expression})"]
    return subprocess.call(argv, env={**os.environ, "MONGOSH_DISABLE_TELEMETRY": "1"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    web = sub.add_parser("serve", help="Start MongoDB and the browser workbench.")
    web.add_argument("--mongo-port", type=int, default=MONGO_PORT)
    web.add_argument("--web-port", type=int, default=WEB_PORT)
    web.set_defaults(action=serve)
    check = sub.add_parser("verify", help="Re-run migration, query comparisons and index measurement.")
    check.add_argument("--small", action="store_true", help="Use the two-student teaching slice.")
    check.set_defaults(action=verify)
    mongo = sub.add_parser("shell", help="Connect mongosh to the running demo or run a teaching query.")
    mongo.add_argument("--mongo-port", type=int, default=MONGO_PORT)
    mongo.add_argument("--baseline", action="store_true")
    mongo.add_argument("--query", type=Query, choices=list(Query))
    mongo.add_argument("--id", type=int, help="Student ID for student queries or course ID for course queries.")
    mongo.add_argument("--course-id", type=int, default=201, help="Course ID for student_grades.")
    mongo.add_argument("--status", type=Status, choices=list(Status), default=Status.ALL)
    mongo.add_argument("--print-query", action="store_true")
    mongo.set_defaults(action=shell)
    args = parser.parse_args()
    try:
        return args.action(args)
    except (RuntimeError, PyMongoError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
