"""Local journal owned by the signed-in OS user. Run via ./start.sh --personal."""
import argparse
import fcntl
import getpass
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
import webbrowser
from contextlib import ExitStack, contextmanager
from datetime import datetime
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
HOME = Path.home() / "Library/Application Support/TradingNoobs"
DATA = HOME / "pg16"
HOST = "127.0.0.1"
WEB = f"http://{HOST}:3016"
API = f"http://{HOST}:8016"


def configure():
    os.umask(0o077)
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    if HOME.is_symlink() or HOME.stat().st_uid != os.getuid() or HOME.stat().st_mode & 0o077 or DATA.is_symlink():
        raise SystemExit(f"个人目录必须由当前用户独占，且不能链接到其他数据库。请核对 {HOME}")
    # A user's development or remote PostgreSQL settings must not select this database.
    for key in list(os.environ):
        if key.startswith("PG"):
            del os.environ[key]
    os.environ.update(
        PATH="/opt/homebrew/opt/postgresql@16/bin:/usr/local/opt/postgresql@16/bin:"
             "/opt/homebrew/bin:/usr/local/bin:" + os.environ["PATH"],
        PGHOST=str(DATA), PGPORT="5432", PGDATABASE="postgres",
        DATABASE_URL="postgresql+psycopg2:///postgres",
        SECRET_KEY=secrets.token_urlsafe(48), ACCESS_TOKEN_EXPIRE_MINUTES="720",
        RELEASE_PROFILE="JOURNAL_BASELINE", DEPLOYMENT_CAPABILITY_ALLOWLIST="",
        AUTO_CREATE_SCHEMA="false", ENV_NAME="production", CORS_ORIGINS=WEB,
        UPLOAD_DIR=str(HOME / "uploads"), TRADINGNOOBS_IMPORT_TMP_DIR=str(HOME / "imports"),
        NEXT_PUBLIC_API_URL=API, NEXT_TELEMETRY_DISABLED="1",
    )
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))


def backup():
    directory = HOME / "backups"
    directory.mkdir(exist_ok=True)
    dest = directory / datetime.now().strftime("journal-%Y%m%d-%H%M%S-%f.dump")
    temp = dest.with_suffix(".partial")
    subprocess.run(["pg_dump", "-Fc", "-f", temp, "postgres"], check=True)
    temp.rename(dest)
    print(f"数据库备份已保存到 {dest}")


@contextmanager
def database_server():
    version = subprocess.check_output(["initdb", "--version"], text=True)
    if " 16." not in version:
        raise SystemExit("个人版需要 PostgreSQL 16。")
    if not DATA.exists():
        subprocess.run(["initdb", "-D", DATA, "--auth-local=peer", "--auth-host=reject",
                        "--encoding=UTF8", "--no-locale"], check=True, stdout=subprocess.DEVNULL)
    if (DATA / "PG_VERSION").read_text().strip() != "16":
        raise SystemExit("个人版需要 PostgreSQL 16。")
    control = ["pg_ctl", "-D", DATA, "-w"]
    # Keep the socket inside the private cluster, with no network listener.
    subprocess.run([*control, "start", "-l", HOME / "postgres.log", "-o", "-h '' -k ."], check=True)
    try:
        if subprocess.check_output(["psql", "-XAtc", "SELECT to_regclass('public.users')"], text=True).strip():
            backup()
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
        yield
    finally:
        subprocess.run([*control, "stop", "-m", "fast"], check=True)


def setup_owner():
    """Only the local OS owner can provision the first regular user, from a TTY."""
    from database import SessionLocal
    from models import User, UserSettings
    from schemas import UserBase
    from services.auth_service import create_user
    from services.security_audit_service import add_security_audit_event
    from services.timezone_service import normalize_iana_timezone
    from sqlalchemy import text

    with SessionLocal() as db:
        if db.query(User.id).first():
            return
        db.rollback()  # Don't hold a transaction while the owner chooses a password.
        if not sys.stdin.isatty():
            print("首次使用请双击 scripts/启动交易日志.command，在本机终端设置登录信息。")
            return
        print("首次使用，在本机创建个人日志。邮箱只用于登录。")
        while True:
            try:
                email = UserBase(email=input("登录邮箱：").strip()).email
                break
            except ValueError:
                print("请输入有效的邮箱地址。")
        while True:
            try:
                zone = normalize_iana_timezone(input("时区（回车使用 Asia/Shanghai）：") or "Asia/Shanghai")
                break
            except ValueError:
                print("请输入 IANA 时区，例如 Asia/Shanghai。")
        while True:
            password = getpass.getpass("设置登录密码（至少 8 个字符，输入隐藏）：")
            if len(password) < 8 or len(password.encode()) > 72:
                print("密码至少 8 个字符且不能超过 72 字节。")
            elif password == getpass.getpass("再次输入密码："):
                break
            else:
                print("两次输入不一致，请重试。")
        # Two Terminal windows can both reach the prompt before either has saved.
        db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
        if db.query(User.id).first():
            raise SystemExit("已创建本机登录账户，请直接登录。")
        user = create_user(db, email, password, timezone_name=zone, commit=False)
        db.add(UserSettings(user_id=user.id))
        add_security_audit_event(db, event_type="LOCAL_OWNER_CREATED", outcome="SUCCESS", actor_user_id=user.id)
        db.commit()
        print("已创建登录账户。登录后在「设置」中添加交易账户。")


@contextmanager
def serve(command, cwd, url):
    env = os.environ.copy()
    if cwd == FRONTEND:
        env.pop("SECRET_KEY", None)
        env.pop("DATABASE_URL", None)
    process = subprocess.Popen(command, cwd=cwd, start_new_session=True, env=env)
    try:
        opener = build_opener(ProxyHandler({}))
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise SystemExit(f"{url} 启动失败。")
            try:
                with opener.open(url, timeout=5):
                    break
            except OSError:
                time.sleep(0.3)
        else:
            raise SystemExit(f"{url} 启动超时。")
        yield process
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=15)


def open_journal():
    setup_owner()
    print(f"本机交易日志 {WEB}/login")
    if sys.stdin.isatty():
        webbrowser.open(WEB + "/login")


def main():
    parser = argparse.ArgumentParser(description="启动本机个人交易日志，首次从终端运行时设置登录账户。")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--backup", action="store_true", help="备份运行中的个人库")
    actions.add_argument("--stop", action="store_true", help="停止个人日志")
    args = parser.parse_args()
    configure()
    with (HOME / "journal.lock").open("a") as lock, ExitStack() as stack:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if args.stop:
                (HOME / "stop").touch()
            elif args.backup:
                backup()
            else:
                open_journal()
            return
        if args.stop or args.backup:
            raise SystemExit("个人交易日志未运行。")
        for port in (3016, 8016):
            with socket.socket() as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    sock.bind((HOST, port))
                except OSError as error:
                    raise SystemExit(f"本机端口 {port} 无法使用，请检查是否已被占用。") from error
        (HOME / "stop").unlink(missing_ok=True)
        stack.enter_context(database_server())
        from job_worker_cli import run_worker_batch
        from outbox_relay_cli import relay_once

        api = stack.enter_context(serve(
            [sys.executable, "-m", "uvicorn", "main:app", "--host", HOST, "--port", "8016",
             "--no-access-log"], BACKEND, API + "/api/health"))
        web = stack.enter_context(serve(
            ["node", "node_modules/next/dist/bin/next", "dev", "--hostname", HOST, "--port", "3016"],
            FRONTEND, WEB + "/login"))
        open_journal()
        print("请保持窗口打开。按 Ctrl+C 停止，或运行 ./start.sh --personal --stop。")
        while not (HOME / "stop").exists():
            if web.poll() is not None or api.poll() is not None:
                raise SystemExit("服务已退出，请重新启动。")
            relay_once()
            run_worker_batch(queue_name="derived", limit=20, recover_stale=True)
            time.sleep(2)


if __name__ == "__main__":
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        pass
