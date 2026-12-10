"""Run the local Windows development stack. Stop with Ctrl+C."""
import argparse
import hashlib
import hmac
import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".local"
# Keep database files outside OneDrive. This is a disposable development cluster.
DATA = Path(tempfile.gettempdir()) / ("ve-intelligence-" + hashlib.sha256(str(ROOT).encode()).hexdigest()[:12])
ARCHIVE = "Redis-8.12.2-Windows-x64-msys2.zip"
SHA256 = "885bbe7c561448d65b7330a74b173a215a9003ef6299eaf765d6e0f9f775c16a"
FLAGS = subprocess.CREATE_NO_WINDOW


def redis_binary():
    binary = shutil.which("redis-server")
    if binary:
        return Path(binary)
    TOOLS.mkdir(exist_ok=True)
    archive = TOOLS / "redis.zip"
    if not archive.exists():
        urllib.request.urlretrieve("https://github.com/redis-windows/redis-windows/releases/download/8.12.2/" + ARCHIVE, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("Redis download checksum mismatch. Inspect .local/redis.zip.")
    path = TOOLS / "redis"
    with zipfile.ZipFile(archive) as bundle:
        exe = next(p for p in bundle.namelist() if p.endswith("redis-server.exe"))
        if not (path / exe).is_file():
            bundle.extractall(path)
    return path / exe


def available(port):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", port))


def stop(process):
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=15)


def local_environment():
    password = (DATA / "password").read_text(encoding="ascii")
    secret_file = DATA / "crm-secret"
    if not secret_file.exists():
        with secret_file.open("x", encoding="ascii") as secret:
            secret.write(secrets.token_hex(32))
    return {**os.environ,
            "DATABASE_URL": f"postgresql+asyncpg://ve:{password}@127.0.0.1:55432/postgres",
            "REDIS_URL": f"redis://:{password}@127.0.0.1:56379/0",
            "CRM_WEBHOOK_SECRET": secret_file.read_text(encoding="ascii")}


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command")
    user = commands.add_parser("create-user", help="Create a local API user and show its token once")
    user.add_argument("username")
    user.add_argument("role", choices=["admin", "sales", "analyst", "read-only"])
    commands.add_parser("test-intake", help="Test Phase 2 in a fresh disposable database")
    commands.add_parser("test-providers", help="Run provider acceptance tests in disposable databases")
    provider = commands.add_parser("provider", help="Run one provider for a local job")
    provider.add_argument("job")
    provider.add_argument("name", choices=["dns","rdap","website","tavily","firecrawl"])
    commands.add_parser("sample-webhook", help="Submit one signed synthetic lead to the local sandbox")
    args = parser.parse_args()
    python = ROOT / "backend/.venv/Scripts/python.exe"
    if args.command:
        env = local_environment()
        if args.command == "sample-webhook":
            event = str(uuid4())
            timestamp = str(int(time.time()))
            body = json.dumps({"company_name": "Synthetic CRM demo", "website": "https://example.org",
                               "crm_external_id": "ve-sandbox-example-1"}).encode()
            signature = hmac.new(env["CRM_WEBHOOK_SECRET"].encode(),
                                 f"{timestamp}.{event}.".encode() + body, hashlib.sha256).hexdigest()
            request = urllib.request.Request("http://127.0.0.1:8081/api/v1/webhooks/crm", data=body,
                       headers={"Content-Type": "application/json", "X-CRM-Event-Id": event,
                                "X-CRM-Timestamp": timestamp, "X-CRM-Signature": signature})
            with urllib.request.urlopen(request, timeout=10) as response:
                print(response.status, response.read().decode())
            return
        if args.command == "create-user":
            cmd = [python, "-m", "app.access", args.username, args.role]
        elif args.command == "provider":
            cmd = [python, "-m", "app.providers.service", args.job, args.name]
        elif args.command == "test-providers":
            env["VE_INTEGRATION_TEST"] = "1"
            cmd = [python, "-m", "pytest", "-q", "tests/test_providers.py"]
        else:
            env["VE_INTEGRATION_TEST"] = "1"
            cmd = [python, "-m", "pytest", "-q", "tests"]
        subprocess.run(cmd, cwd=ROOT / "backend", env=env, check=True)
        return
    for port in (55432, 56379, 8081):
        available(port)
    pg = shutil.which("pg_ctl")
    if not pg:
        installs = list(Path(os.environ["ProgramFiles"]).glob("PostgreSQL/*/bin/pg_ctl.exe"))
        if not installs:
            raise SystemExit("Install PostgreSQL with its command-line tools.")
        pg = str(max(installs, key=lambda p: int(p.parents[1].name)))
    bin_dir = Path(pg).parent
    redis = redis_binary()
    if not python.exists() or not (ROOT / "frontend/dist/index.html").exists():
        raise SystemExit("Install backend dependencies and build the frontend first. See README.md.")
    DATA.mkdir(parents=True, exist_ok=True)
    password_file = DATA / "password"
    if not password_file.exists():
        password_file.write_text(secrets.token_hex(32), encoding="ascii")
    password = password_file.read_text(encoding="ascii")
    cluster = DATA / "postgres"
    if not (cluster / "PG_VERSION").exists():
        subprocess.run([bin_dir / "initdb.exe", "-D", cluster, "-U", "ve", "-A", "scram-sha-256", "--encoding=UTF8", "--locale=C", "--pwfile", password_file], check=True)
    env = local_environment()
    config = DATA / "redis.conf"
    config.write_text(f"bind 127.0.0.1\nport 56379\nrequirepass {password}\nappendonly yes\n", encoding="ascii")
    with ExitStack() as stack:
        subprocess.run([pg, "start", "-w", "-D", cluster, "-l", DATA / "postgres.log", "-o", "-h 127.0.0.1 -p 55432"], check=True)
        stack.callback(subprocess.run, [pg, "stop", "-w", "-m", "fast", "-D", cluster])
        broker = subprocess.Popen([redis, "redis.conf"], cwd=DATA, creationflags=FLAGS)
        stack.callback(stop, broker)
        subprocess.run([python, "-m", "alembic", "upgrade", "head"], cwd=ROOT / "backend", env=env, check=True)
        processes = []
        for command in (["celery", "-A", "app.delivery:celery", "worker", "--pool=solo", "--concurrency=1",
                         "--without-gossip", "--without-mingle"],
                        ["app.delivery"]):
            child = subprocess.Popen([python, "-m", *command], cwd=ROOT / "backend", env=env, creationflags=FLAGS)
            processes.append(child)
            stack.callback(stop, child)
        api = subprocess.Popen([python, "-m", "uvicorn", "app.windows:app", "--host", "127.0.0.1", "--port", "8081"], cwd=ROOT / "backend", env=env)
        stack.callback(stop, api)
        for _ in range(40):
            if api.poll() is not None or broker.poll() is not None:
                raise SystemExit("A development service exited during startup.")
            try:
                with urllib.request.urlopen("http://127.0.0.1:8081/api/v1/health/ready", timeout=4):
                    break
            except OSError:
                time.sleep(0.5)
        else:
            raise SystemExit("Development services did not become ready.")
        print("VE Intelligence is ready at http://127.0.0.1:8081", flush=True)
        while all(child.poll() is None for child in [api, broker, *processes]):
            time.sleep(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
