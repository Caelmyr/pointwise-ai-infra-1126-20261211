#!/usr/bin/env python3
"""Lagfolio end-to-end walkthrough and assertion driver (Python 3.11 stdlib).

Runs the exact scenarios from the repair brief against either:

  * ``cli``  - one fresh ``python3 -m lagfolio --db <archive> ...`` process
               per operation (so cross-process restart is exercised naturally);
  * ``http`` - real ``lagfolio serve`` processes, one per independent archive,
               driven with urllib over HTTP.

Examples:

    python3 scripts/walkthrough.py --backend cli \
        --workdir /tmp/lagfolio-walkthrough --record docs/transcript-cli.txt
    python3 scripts/walkthrough.py --backend http \
        --workdir /tmp/lagfolio-walkthrough-http --record docs/transcript-http.txt

The script exits 0 only when every narrative assertion holds.
"""

import argparse
import json
import os
import random
import shlex
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
FIXTURES = ROOT / "fixtures"
sys.path.insert(0, str(SRC))

from lagfolio.desk import GET  # noqa: E402
from lagfolio.examples import manifest, pulse  # noqa: E402

REMOTE_EVIDENCE = (
    "7c99d1d947a84680d4963380863b5933432707fb5428b399b5876c895a713037"
)


class CheckFailure(RuntimeError):
    pass


class CallError(RuntimeError):
    def __init__(self, status, code, message, detail=None):
        super().__init__(f"{code}: {message}")
        self.status = status
        self.code = code
        self.message = message
        self.detail = detail


class Log:
    def __init__(self, record=None):
        self.record_path = Path(record) if record else None
        self.lines = []
        self.checks = 0

    def out(self, text=""):
        print(text, flush=True)
        self.lines.append(str(text))

    def header(self, title):
        bar = "=" * 78
        self.out(f"\n{bar}\n# {title}\n{bar}")

    def note(self, text):
        self.out(f"  · {text}")

    def json(self, value):
        self.out(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False))

    def check(self, condition, label):
        self.checks += 1
        if not condition:
            raise CheckFailure(f"assertion failed: {label}")
        self.out(f"  PASS  {label}")

    def close(self):
        if self.record_path:
            self.record_path.parent.mkdir(parents=True, exist_ok=True)
            self.record_path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


def load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def expect_error(log, fn, code):
    try:
        fn()
    except CallError as error:
        log.check(error.code == code, f"rejected with code {code} (got {error.code})")
        log.note(f"rejection message: {error.message}")
        return error
    raise CheckFailure(f"expected {code} rejection but the call succeeded")


# ---------------------------------------------------------------------------
# Backends
# ---------------------------------------------------------------------------


class Cabinet:
    backend = "?"

    def post(self, action, body):
        raise NotImplementedError

    def get(self, action, **params):
        raise NotImplementedError

    def close(self):
        pass


class CliCabinet(Cabinet):
    backend = "cli"

    def __init__(self, db, log, name, request_dir):
        self.db = Path(db)
        self.log = log
        self.name = name
        self.request_dir = Path(request_dir)
        self.request_dir.mkdir(parents=True, exist_ok=True)
        self.env = dict(
            os.environ,
            PYTHONPATH=str(SRC),
            PYTHONDONTWRITEBYTECODE="1",
        )
        self.counter = 0

    def _command(self, argv, document=None):
        cmd = [sys.executable, "-m", "lagfolio", "--db", str(self.db), *argv]
        shown = " ".join(shlex.quote(part) for part in cmd)
        self.log.out(f"\n$ {shown}")
        if document is not None:
            self.log.out("  request document:")
            self.log.json(document)
        proc = subprocess.run(
            cmd,
            input=json.dumps(document) if document is not None else None,
            capture_output=True,
            text=True,
            env=self.env,
            cwd=str(ROOT),
            timeout=30,
        )
        if proc.stdout.strip():
            try:
                result = json.loads(proc.stdout)
            except json.JSONDecodeError:
                result = {"raw_stdout": proc.stdout}
            self.log.out("  response:")
            self.log.json(result)
        else:
            result = None
        if proc.returncode != 0:
            try:
                error = json.loads(proc.stderr)
            except json.JSONDecodeError:
                error = {"code": "cli-process", "message": proc.stderr.strip()}
            self.log.out("  stderr:")
            self.log.json(error)
            raise CallError(
                2,
                error.get("code", "cli-process"),
                error.get("message", proc.stderr.strip()),
                error.get("detail"),
            )
        return result

    def post(self, action, body):
        # Persist the exact request document and invoke the CLI with @file,
        # mirroring the documented operator workflow.
        self.counter += 1
        path = self.request_dir / f"{self.name}-{self.counter:03d}-{action}.json"
        path.write_text(json.dumps(body, ensure_ascii=False, indent=2), encoding="utf-8")
        return self._command([action, f"@{path}"], document=body)

    def get(self, action, **params):
        required, optional = GET[action][2], GET[action][3]
        argv = [action]
        for key in required:
            argv.append(str(params[key]))
        for key in optional:
            value = params.get(key)
            if value is not None:
                argv.extend([f"--{key}", str(value)])
        return self._command(argv)


class HttpCabinet(Cabinet):
    backend = "http"

    def __init__(self, base, log, server_process=None, server_log=None):
        self.base = base.rstrip("/")
        self.log = log
        self.server_process = server_process
        self.server_log = server_log

    def _request(self, method, action, body=None, query=None):
        url = f"{self.base}/api/{action}"
        if query:
            url += "?" + urllib.parse.urlencode(
                {k: v for k, v in query.items() if v is not None}
            )
        self.log.out(f"\n→ {method} {url}")
        if body is not None:
            self.log.out("  request body:")
            self.log.json(body)
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"}, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as reply:
                raw = reply.read().decode("utf-8")
                status = reply.status
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8")
            status = error.code
        result = json.loads(raw) if raw.strip() else None
        self.log.out(f"  <- HTTP {status}")
        if result is not None:
            self.log.json(result)
        if status >= 400:
            raise CallError(
                status,
                result.get("code", "http"),
                result.get("message", ""),
                result.get("detail"),
            )
        return result

    def post(self, action, body):
        return self._request("POST", action, body=body)

    def get(self, action, **params):
        return self._request("GET", action, query=params)

    def close(self):
        if self.server_process is not None:
            self.server_process.terminate()
            try:
                self.server_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.server_process.kill()
                self.server_process.wait(timeout=5)
        if self.server_log is not None:
            self.server_log.close()


def free_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def spawn_http_archive(db, log):
    db = Path(db)
    db.parent.mkdir(parents=True, exist_ok=True)
    port = free_port()
    server_log = (db.with_suffix(".server.log")).open("w", encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "lagfolio",
            "--db",
            str(db),
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        stdout=server_log,
        stderr=subprocess.STDOUT,
        env=env,
        cwd=str(ROOT),
    )
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 20
    last_error = None
    while time.time() < deadline:
        if proc.poll() is not None:
            server_log.close()
            raise RuntimeError(f"HTTP server exited early; see {db.with_suffix('.server.log')}")
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=1) as reply:
                if reply.status == 200:
                    break
        except (urllib.error.URLError, OSError) as error:
            last_error = error
            time.sleep(0.2)
    else:
        proc.terminate()
        raise RuntimeError(f"HTTP server did not become healthy: {last_error}")
    log.note(f"HTTP archive {db.stem} serving on {base}")
    return HttpCabinet(base, log, proc, server_log)


class World:
    def __init__(self, backend, workdir, log):
        self.backend = backend
        self.workdir = Path(workdir)
        self.request_dir = self.workdir / "requests"
        self.log = log
        self.cabinets = []

    def archive(self, name):
        db = self.workdir / f"{name}.sqlite3"
        if self.backend == "cli":
            cabinet = CliCabinet(db, self.log, name, self.request_dir)
        else:
            cabinet = spawn_http_archive(db, self.log)
        self.cabinets.append(cabinet)
        return cabinet

    def close(self):
        for cabinet in reversed(self.cabinets):
            cabinet.close()


# ---------------------------------------------------------------------------
# Scenario helpers
# ---------------------------------------------------------------------------


def upload_fixture(cabinet, document):
    cabinet.post("open", document["manifest"])
    for packet in document["packets"]:
        cabinet.post("upload", packet)
    return cabinet.post("seal", {"run": document["manifest"]["run"]})


def card_body(reader_file, **overrides):
    body = load_fixture(reader_file)
    body.update(overrides)
    return body


def assert_tracks(log, receipt, expected):
    actual = [[point["clock"], point["aligned"]] for point in receipt["tracks"]]
    log.check(actual == expected, f"aligned tracks {actual} == {expected}")
    log.check(receipt["correction"] == (5 if len(expected) == 2 else None),
              "receipt carries the edition's fixed correction")


# ---------------------------------------------------------------------------
# Scenarios
# ---------------------------------------------------------------------------


def scenario_demo_cli(workdir, log):
    log.header("0. 普通班次：现有 `demo` 一键走通并可凭原票复查 (CLI)")
    db = Path(workdir) / "demo.sqlite3"
    env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONDONTWRITEBYTECODE="1")
    cmd = [sys.executable, "-m", "lagfolio", "--db", str(db), "demo"]
    log.out("$ " + " ".join(shlex.quote(part) for part in cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=str(ROOT), timeout=60)
    if proc.returncode != 0:
        log.out(proc.stderr)
        raise CheckFailure("demo command failed")
    demo = json.loads(proc.stdout)
    log.json(demo)
    log.check(demo["edition"]["mode"] == "pair", "demo issues the existing pair edition")
    log.check(demo["edition"]["correction"] == 5, "demo correction is 5 for band [4,6]")
    receipt = demo["receipt"]
    assert_tracks(log, receipt, [["A", 0], ["B", 0]])

    checker = CliCabinet(db, log, "demo-receipt", Path(workdir) / "requests")
    original = checker.get("receipt", request="slice-start")
    log.check(original["payload_stamp"] == receipt["payload_stamp"],
              "fresh CLI process `receipt slice-start` returns the same ticket")
    checker.close()


def scenario_ordinary_shift(world, log):
    log.header("1. 普通班次（routine）：清册→脉冲→封存→无模式签发→读卡→真实领片")
    cabinet = world.archive("01-routine")
    cabinet.post("open", manifest("routine"))
    cabinet.post("upload", {
        "run": "routine",
        "packet": "regular",
        "observations": [pulse("handshake", "A", "B", 4, 6)],
    })
    cabinet.post("seal", {"run": "routine"})
    edition = cabinet.post("issue", {"run": "routine", "edition": "morning"})
    log.check(edition["mode"] == "pair" and edition["correction"] == 5,
              "无显式模式时程序选择 pair：[4,6] 中点修正 5，预算 2 可覆盖")
    cabinet.post("connect", {"reader": "viewer", "station": "analysis"})
    cabinet.post("slide", {
        "reader": "viewer", "run": "routine", "revision": 1,
        "guard": 2, "socket": "normal",
    })
    receipt = cabinet.post("collect", {
        "edition": "morning", "reader": "viewer",
        "request": "ordinary-start", "tick": 0,
    })
    assert_tracks(log, receipt, [["A", 0], ["B", 0]])
    log.check(receipt["support"]["check"] == "pair-guard"
              and receipt["support"]["accepted"] is True
              and receipt["support"]["worst_residual"] == 1,
              "本次读卡守差 2 支持修正 5（[4,6] 最坏残差 1）")
    ticket = cabinet.get("receipt", request="ordinary-start")
    log.check(ticket["payload_stamp"] == receipt["payload_stamp"],
              "回执查询返回同一张票")
    cabinet.close()


def scenario_control_window(world, log):
    log.header("2. 对照窗：linked 经 R 链收紧到 [3,7]；diverted 的桥接到 X，B-A 仍为 [0,8]")
    linked = load_fixture("linked.json")
    diverted = load_fixture("diverted.json")

    linked_cab = world.archive("02-linked")
    upload_fixture(linked_cab, linked)
    report_l = linked_cab.get("report", run="linked")
    log.check(report_l["state"] == "bounded" and report_l["band"] == [3, 7],
              "linked 全部封存观测同时解释后 B-A 最紧界为 [3,7]")
    log.check(report_l["proof"] == ["bridge", "zero"],
              "linked 紧界支持证据为 R 链上的 zero 与 bridge")
    upper_ids = [item["id"] for item in report_l["bounds"]["upper"]["evidence"]]
    lower_ids = [item["id"] for item in report_l["bounds"]["lower"]["evidence"]]
    log.check(upper_ids == ["zero", "bridge"] and lower_ids == ["bridge", "zero"],
              "report.bounds 给出上下界各自可核对的观测边与权值")
    strategy = linked_cab.get("strategy", run="linked")
    log.check(strategy["recommendation"]["corrections"] == [5],
              "预算 2 下 [3,7] 唯一合规整数修正为 5")
    edition_l = linked_cab.post("issue", {"run": "linked", "edition": "linked-auto"})
    log.check(edition_l["mode"] == "pair" and edition_l["correction"] == 5
              and edition_l["floor"] == 2 and edition_l["tracks"] == ["A", "B"],
              "linked 无模式签发由程序选定 pair：重叠起拍 2、修正 5、双轨")

    err = expect_error(log, lambda: linked_cab.post(
        "issue", {"run": "linked", "edition": "second-edition", "mode": "local"}),
        "one-edition")
    log.check("already has a published edition" in err.message,
              "同一运行不能再装第二份发布版")

    linked_cab.post("connect", {"reader": "viewer", "station": "control-linked"})
    linked_cab.post("slide", card_body("opening-reader.json"))
    expect_error(log, lambda: linked_cab.post("collect", {
        "edition": "linked-auto", "reader": "viewer",
        "request": "startup-blocked", "tick": 0}), "watermark")
    footprint = linked_cab.get("footprint", name="linked-auto")
    log.check(footprint["ticks"] == [2, 3, 4] and footprint["pending"] == [2, 3, 4],
              "pair 版足迹只含重叠窗 [2,4]，启动段 0/1 无法领取")
    linked_cab.close()

    div_cab = world.archive("03-diverted")
    upload_fixture(div_cab, diverted)
    report_d = div_cab.get("report", run="diverted")
    log.check(report_d["state"] == "bounded" and report_d["band"] == [0, 8]
              and report_d["proof"] == ["wide"],
              "diverted 同一直接测带 [0,8] 不被 R-X 桥收紧，B-A 仍为 [0,8]")
    edition_d = div_cab.post("issue", {"run": "diverted", "edition": "diverted-auto"})
    log.check(edition_d["mode"] == "local" and edition_d["correction"] is None
              and edition_d["floor"] == 0 and edition_d["tracks"] == ["A"],
              "diverted 无模式签发：pair 修正无解，程序改选合规 local（A 轨自 0 起）")
    expect_error(log, lambda: div_cab.post(
        "issue", {"run": "diverted", "edition": "diverted-pair", "mode": "pair"}),
        "publish-budget")
    div_cab.post("connect", {"reader": "viewer", "station": "control-diverted"})
    div_cab.post("slide", {
        "reader": "viewer", "run": "diverted", "revision": 1,
        "guard": 0, "socket": "local-only",
    })
    receipt_d0 = div_cab.post("collect", {
        "edition": "diverted-auto", "reader": "viewer",
        "request": "diverted-a0", "tick": 0,
    })
    assert_tracks(log, receipt_d0, [["A", 0]])
    log.check(receipt_d0["support"]["check"] == "single-track",
              "单轨无 B 校时承诺，guard=0 也可领，但仍匹配运行与实际片")
    div_cab.close()

    local_cab = world.archive("04-linked-local")
    upload_fixture(local_cab, linked)
    edition_ll = local_cab.post("issue", {
        "run": "linked", "edition": "linked-only", "mode": "local"})
    log.check(edition_ll["mode"] == "local" and edition_ll["floor"] == 0
              and edition_ll["correction"] is None,
              "显式 mode=local 的授权路径仍可用：A 轨从启动段开始")
    local_cab.post("connect", {"reader": "viewer", "station": "local-path"})
    local_cab.post("slide", {
        "reader": "viewer", "run": "linked", "revision": 1,
        "guard": 0, "socket": "local-socket",
    })
    for tick, request_id in ((0, "linked-local-0"), (4, "linked-local-4")):
        receipt = local_cab.post("collect", {
            "edition": "linked-only", "reader": "viewer",
            "request": request_id, "tick": tick,
        })
        assert_tracks(log, receipt, [["A", tick]])
    log.note("local 版保住：启动段 0..4 全部 A 片；放弃：A/B 两轨对拍与 B 修正承诺")
    local_cab.close()


def scenario_repackaging(world, log):
    log.header("3. 采集包改切分 / 乱序 / 等值重送：统计与证据身份不变")
    linked = load_fixture("linked.json")
    cabinet = world.archive("05-repack")
    cabinet.post("open", linked["manifest"])
    rows = [obs for packet in linked["packets"] for obs in packet["observations"]]
    shuffled = list(rows)
    random.Random(20261211).shuffle(shuffled)
    shuffled_twice = shuffled + [dict(row) for row in rows]  # 等值重送
    first = cabinet.post("upload", {
        "run": "linked", "packet": "reshard-all", "observations": shuffled_twice})
    replay = cabinet.post("upload", {
        "run": "linked", "packet": "reshard-all", "observations": shuffled_twice})
    log.check(first == replay, "同一包名等值重送原样返回运输凭证")
    other_split = cabinet.post("upload", {
        "run": "linked", "packet": "reshard-again",
        "observations": list(reversed(rows)),
    })
    log.check(other_split["added"] == 0 and other_split["submitted"] == 3,
              "换切分/乱序的同一批观测按身份去重，不新增观测")
    seal = cabinet.post("seal", {"run": "linked"})
    report = cabinet.get("report", run="linked")
    log.check(seal["evidence"] == REMOTE_EVIDENCE
              and report["evidence"] == REMOTE_EVIDENCE,
              "封存证据摘要与标准三包切分完全一致")
    log.check(report["band"] == [3, 7] and report["proof"] == ["bridge", "zero"],
              "乱序/重送后最紧差界与支持证据不变")
    ledger = cabinet.get("upload-ledger", run="linked")
    log.check(ledger["unique"] == 3 and ledger["sealed"] is True,
              f"台账唯一观测=3（实际 duplicate_transmissions={ledger['duplicate_transmissions']}）")
    cabinet.close()


def scenario_contradiction(world, log):
    log.header("4. 合法格式的相斥观测：无共同赋值时拒签新证据版")
    linked = load_fixture("linked.json")
    clash_manifest = dict(linked["manifest"], run="clash")
    cabinet = world.archive("06-clash")
    cabinet.post("open", clash_manifest)
    for packet in linked["packets"]:
        cabinet.post("upload", dict(packet, run="clash"))
    cabinet.post("upload", {
        "run": "clash",
        "packet": "p-clash",
        "observations": [
            {"id": "clash-direct", "from": "A", "to": "B", "band": [10, 12]}
        ],
    })
    cabinet.post("seal", {"run": "clash"})
    report = cabinet.get("report", run="clash")
    log.check(report["state"] == "incompatible" and report["band"] is None,
              "任意钟观测矛盾被全局负环检出，状态 incompatible，不给单边数值")
    log.check("clash-direct" in report["proof"],
              f"矛盾证据链可查：proof={report['proof']}")
    expect_error(log, lambda: cabinet.post(
        "issue", {"run": "clash", "edition": "clash-auto"}), "no-model")
    expect_error(log, lambda: cabinet.post(
        "issue", {"run": "clash", "edition": "clash-local", "mode": "local"}),
        "no-model")
    log.note("冲突已随封存延用：重新打开该档案签发仍被拒绝（见后续独立进程重放）")
    cabinet.close()


def scenario_remote_import(world, log):
    log.header("5. 正确进口：remote-edition 装入只登记清册的运行，守差可接受/不可接受")
    remote = load_fixture("remote-edition.json")
    linked = load_fixture("linked.json")

    good = world.archive("07-remote-good")
    good.post("open", linked["manifest"])  # 只登记清册：不上传、不封存
    attached = good.post("attach", remote)
    log.check(attached == remote["ticket"], "兼容双轨工件按稳定摘要校验后原样装入")
    attached_again = good.post("attach", remote)
    log.check(attached_again == remote["ticket"], "重复进口幂等")
    footprint = good.get("footprint", name="remote")
    log.check(footprint["ticks"] == [2, 3, 4] and footprint["pending"] == [2, 3, 4],
              "进口版足迹 floor=2，待领 [2,3,4]")
    good.post("connect", {"reader": "viewer", "station": "remote-desk"})
    good.post("slide", card_body("opening-reader.json"))
    first = good.post("collect", {
        "edition": "remote", "reader": "viewer",
        "request": "remote-opening-1", "tick": 2,
    })
    assert_tracks(log, first, [["A", 2], ["B", 2]])
    log.check(first["support"]["effective_band"] == [3, 7]
              and first["support"]["worst_residual"] == 2
              and first["support"]["card_guard"] == 2
              and first["support"]["accepted"] is True,
              "opening 卡守差 2 恰好覆盖版内 [3,7]×修正5 的最坏残差 2")
    good.close()

    bad = world.archive("08-remote-bad")
    bad.post("open", linked["manifest"])
    bad.post("attach", remote)
    bad.post("connect", {"reader": "viewer", "station": "remote-desk-bad"})
    bad.post("slide", {
        "reader": "viewer", "run": "linked", "revision": 1,
        "guard": 1, "socket": "weak-guard", "witnesses": [],
    })
    error = expect_error(log, lambda: bad.post("collect", {
        "edition": "remote", "reader": "viewer",
        "request": "remote-weak-1", "tick": 2}), "reader-guard")
    log.check(error.detail is not None
              and error.detail["worst_residual"] == 2
              and error.detail["card_guard"] == 1,
              "守差 1 无法支持修正 5（原差界最坏残差 2），拒绝细节随错误返回")
    collected = bad.get("collected", edition="remote")
    log.check(collected["count"] == 0 and collected["receipts"] == [],
              "不可接受守差：不留任何领片记录")
    status = bad.get("status", edition="remote", tick=2)
    log.check(status["receipt"] is None
              and any(item["code"] == "reader-guard" for item in status["rejections"]),
              "正常入口 status 可查拒收原因，且无票")
    inventory = bad.get("inventory")
    log.check(inventory["tables"]["receipts"] == 0, "台账 receipts 表为 0")
    bad.close()


def build_swap_archive(world, name, log):
    """Independent archive: canonical linked seal + program pair issue + opening."""
    linked = load_fixture("linked.json")
    cabinet = world.archive(name)
    upload_fixture(cabinet, linked)
    edition = cabinet.post("issue", {"run": "linked", "edition": "linked-pair"})
    log.check(edition["mode"] == "pair" and edition["correction"] == 5,
              f"{name}: 修复后的校时把 linked 签成 c=5 双轨版")
    cabinet.post("connect", {"reader": "viewer", "station": f"station-{name}"})
    cabinet.post("slide", card_body("opening-reader.json"))
    first = cabinet.post("collect", {
        "edition": "linked-pair", "reader": "viewer",
        "request": "opening-1", "tick": 2,
    })
    assert_tracks(log, first, [["A", 2], ["B", 2]])
    log.check(first["card_revision"] == 1 and first["payload_stamp"],
              f"{name}: opening 卡（rev1, guard2, 无新比测）领出首片 tick2")
    return cabinet, first


def scenario_card_swap(world, log):
    log.header("6. 一次换卡续领（独立档案）：middle 可续，right 被守差拦下；重启原票不变")

    middle, first_m = build_swap_archive(world, "09-swap-middle", log)
    middle.post("slide", card_body("middle-reader.json"))
    next_m = middle.post("collect", {
        "edition": "linked-pair", "reader": "viewer",
        "request": "middle-next", "tick": 3,
    })
    assert_tracks(log, next_m, [["A", 3], ["B", 3]])
    log.check(next_m["card_revision"] == 2 and next_m["correction"] == 5,
              "middle 卡 rev2 续领 tick3：修正量仍为版内固定值 5，坐标未重算")
    log.check(next_m["support"]["effective_band"] == [4, 6]
              and next_m["support"]["worst_residual"] == 1
              and next_m["support"]["card_guard"] == 1
              and next_m["support"]["witness_ids"] == ["cold-middle-reader"],
              "middle 新比测 [4,6] 收窄有效差界，最坏残差 1 ≤ 卡守差 1，可续领")

    # A third, witness-free card must fall back to the edition's original band;
    # the middle card's witness must not transfer.
    middle.post("slide", {
        "reader": "viewer", "run": "linked", "revision": 3,
        "guard": 2, "socket": "after-middle", "witnesses": [],
    })
    third = middle.post("collect", {
        "edition": "linked-pair", "reader": "viewer",
        "request": "middle-tick4", "tick": 4,
    })
    assert_tracks(log, third, [["A", 4], ["B", 4]])
    log.check(third["card_revision"] == 3
              and third["support"]["effective_band"] == [3, 7]
              and third["support"]["witness_ids"] == [],
              "换卡后其观测不自动转移：无新比测的 rev3 按版内原差界 [3,7] 校验")

    replay_m = middle.post("collect", {
        "edition": "linked-pair", "reader": "viewer",
        "request": "opening-1", "tick": 2,
    })
    log.check(replay_m["payload_stamp"] == first_m["payload_stamp"]
              and replay_m["card_revision"] == 1,
              "重启/换卡后用原请求号再请首片，返回同一张 opening 票（rev1）")
    ticket_m = middle.get("receipt", request="opening-1")
    log.check(ticket_m["payload_stamp"] == first_m["payload_stamp"],
              "正常入口 receipt?request=opening-1 复查到原票")
    card2 = middle.get("reader-card", reader="viewer", revision=2)
    log.check(card2["witness_ids"] == ["cold-middle-reader"],
              "读卡编号与发布编号分别可查：middle 比测只挂在 rev2 卡上")
    middle.close()

    right, first_r = build_swap_archive(world, "10-swap-right", log)
    right.post("slide", card_body("right-reader.json"))
    error = expect_error(log, lambda: right.post("collect", {
        "edition": "linked-pair", "reader": "viewer",
        "request": "right-next", "tick": 3}), "reader-guard")
    log.check(error.detail is not None
              and error.detail["effective_band"] == [6, 7]
              and error.detail["worst_residual"] == 2
              and error.detail["card_guard"] == 1,
              "right 新比测 [6,7] 与原版界相交后，固定修正 5 的最坏残差 2 > 守差 1")
    status_r = right.get("status", edition="linked-pair", tick=3)
    log.check(status_r["receipt"] is None
              and [item["code"] for item in status_r["rejections"]] == ["reader-guard"],
              "right 下一片拒收原因可经 status 正常入口验证，且无领片记录")
    collected_r = right.get("collected", edition="linked-pair")
    log.check(collected_r["count"] == 1
              and [row["tick"] for row in collected_r["receipts"]] == [2],
              "right 档案只有 opening 首片一张实物收片")
    replay_r = right.post("collect", {
        "edition": "linked-pair", "reader": "viewer",
        "request": "opening-1", "tick": 2,
    })
    log.check(replay_r["payload_stamp"] == first_r["payload_stamp"],
              "right 档案重启后原请求号仍给回同一张首片票")
    ticket_r = right.get("receipt", request="opening-1")
    log.check(ticket_r["payload_stamp"] == first_r["payload_stamp"],
              "receipt 入口复查 right 档案首片原票一致")
    history = right.get("reader-history", reader="viewer")
    log.check([card["revision"] for card in history["cards"]] == [1, 2],
              "同一读卡机修订顺序 [1 opening, 2 right] 完整留痕")
    events = right.get("events", subject="linked-pair", limit=50)
    kinds = [(event["kind"], event["detail"].get("code")) for event in events["events"]]
    log.check(("slice-reject", "reader-guard") in kinds and ("slice", None) in kinds,
              "顺序日志同时保留首片交付与换卡拒收")
    right.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("cli", "http"), default="cli")
    parser.add_argument("--workdir", default="/tmp/lagfolio-walkthrough")
    parser.add_argument("--record", default=None)
    args = parser.parse_args(argv)

    log = Log(args.record)
    workdir = Path(args.workdir)
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    log.out(f"Lagfolio walkthrough  backend={args.backend}  workdir={workdir}")
    log.out(f"Python {sys.version.split()[0]}  root={ROOT}")
    try:
        scenario_demo_cli(workdir, log)
        world = World(args.backend, workdir / args.backend, log)
        try:
            scenario_ordinary_shift(world, log)
            scenario_control_window(world, log)
            scenario_repackaging(world, log)
            scenario_contradiction(world, log)
            scenario_remote_import(world, log)
            scenario_card_swap(world, log)
        finally:
            world.close()
        log.header(f"ALL CHECKS PASSED — {log.checks} assertions on backend={args.backend}")
    except CheckFailure as error:
        log.out(f"\nWALKTHROUGH FAILED: {error}")
        log.close()
        return 1
    except Exception as error:  # noqa: BLE001 - report any harness/runtime failure
        log.out(f"\nWALKTHROUGH ERROR: {type(error).__name__}: {error}")
        log.close()
        raise
    log.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
