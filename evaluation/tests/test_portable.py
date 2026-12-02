import os
import subprocess
import sys
import threading

import cases
import db
from conftest import ROOT


def test_code_works_without_unix_only_modules():
    code = ("import sys\nfor m in ('fcntl','pwd','grp','resource','termios'): sys.modules[m] = None\n"
            "import db, cases, accounts, ticket_store, pathlib\n"
            "source = [p.read_text(encoding='utf-8') for p in pathlib.Path('.').glob('*.py')]\n"
            "assert not any('fcntl' in s or 'os.kill' in s for s in source)\nprint('ok')")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT / "backend", capture_output=True, text=True)
    assert out.stdout.strip() == "ok", out.stderr


def row(n):
    return {"order_id": f"RG-{n}", "customer_name": "A", "customer_email": "a@example.test", "item": "x",
            "amount_rm": 1.0, "status": "delivered"}


def test_no_change_is_lost_between_threads():
    count = iter(range(10_000))
    lock = threading.Lock()

    def work():
        for _ in range(10):
            with lock:
                n = next(count)
            db.change("orders", lambda d, n=n: d.append(row(n)))

    threads = [threading.Thread(target=work) for _ in range(6)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert len(db.load("orders")) == 60


def test_no_change_is_lost_between_processes():
    code = ("import db, sys\nfor i in range(15): db.change('orders', lambda d, i=i: d.append("
            "{'order_id': f'RG-{sys.argv[1]}{i:03d}', 'customer_name': 'A', 'customer_email': 'a@example.test',"
            " 'item': 'x', 'amount_rm': 1.0, 'status': 'delivered'}))")
    env = dict(os.environ)
    running = [subprocess.Popen([sys.executable, "-c", code, str(p)], cwd=ROOT / "backend", env=env) for p in range(4)]
    assert all(p.wait() == 0 for p in running) and len(db.load("orders")) == 60


def test_failed_change_saves_nothing():
    db.replace("orders", [row(1)])

    def broken(data):
        data.clear()
        raise ValueError

    try:
        db.change("orders", broken)
    except ValueError:
        pass
    assert [o["order_id"] for o in db.load("orders")] == ["RG-1"]


def test_unknown_column_is_refused():
    try:
        db.replace("orders", [{**row(1), "colour": "red"}])
    except db.DatabaseError:
        pass
    assert db.load("orders") == []


def test_stopped_server_is_recognised():
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    assert not cases._server_stopped({"server": [other.pid, "x"]})
    other.kill()
    other.wait()
    assert cases._server_stopped({"server": [other.pid, "x"]})
    assert not cases._server_stopped({"server": [os.getpid(), cases.BOOT]})
    assert cases._server_stopped({"server": [os.getpid(), "old"]}) and cases._server_stopped({})


def test_child_programs_keep_the_test_schema(tmp_path):
    code = "import db\nprint(db.SCHEMA)"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT / "backend", env=dict(os.environ),
                         capture_output=True, text=True)
    assert out.stdout.strip() == "riverside_test", out.stderr
