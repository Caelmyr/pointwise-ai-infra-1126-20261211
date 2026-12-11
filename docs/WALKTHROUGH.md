# Lagfolio 校时与领片修复 — 复跑手册与实测

全部代码仅使用 Python 3.11 标准库，离线运行。仓库根目录下：

```sh
export PYTHONPATH=src
python3 -m unittest discover -s tests          # 80 个单测（原 65 + 新增 15 校时/守差回归）
bash scripts/replay.sh                         # 单测 + CLI 全场景 + HTTP 全场景
```

`scripts/replay.sh` 会生成两份完整实测记录：

- `docs/transcript-cli.txt`：每个操作都是一次新的 `python3 -m lagfolio --db <档案> ...` 子进程（天然覆盖重启），76 条断言全部通过；
- `docs/transcript-http.txt`：为每个独立档案拉起真实 `lagfolio serve`，经 HTTP 走完同一套场景，76 条断言全部通过，含 7 次预期的 `409`。

也可以单独运行驱动：

```sh
python3 scripts/walkthrough.py --backend cli  --record docs/transcript-cli.txt
python3 scripts/walkthrough.py --backend http --record docs/transcript-http.txt
```

驱动脚本读取 `fixtures/`，在 `/tmp/lagfolio-walkthrough-*/` 下建立相互独立的 SQLite 档案，并把每个 CLI 请求文档留在 `requests/` 目录，可手工重放。

---

## 1. 修复要点

1. **校时（同时解释全部封存观测）**：每口钟有一个固定未知整数偏移 `x_c`；观测 `from→to, [lo,hi]` 等价于两条差分约束
   `x_to-x_from ≤ hi` 与 `x_from-x_to ≤ -lo`。`lagfolio/bounds/graph.py` 用 Floyd–Warshall
   求 A→B / B→A 最短路径，得到 B 相对 A 的**最紧可实现闭差界**及逐边支持证据；
   任意钟上的负环判为 `incompatible`（无共同赋值），A/B 不连通判为 `unsupported`。
   封存摘要仍只由按观测 ID 排序的观测集合决定，切分/乱序/等值重送不改变证据身份。
2. **修正量**：双轨版的固定整数修正 `c` 必须对界内每个可能真实差 `d` 满足 `|d-c| ≤ budget`，
   即可用整数集为 `[hi-budget, lo+budget]`；签发时取确定性的整数中点。
3. **无显式模式的策略选择**：`issue` 省略 `mode` 时，程序按报告选择合规策略——
   双轨界存在预算内修正则选 `pair`（从 overlap 起拍交 A、B），否则选 `local`（只交 A，自窗口起点）；
   证据矛盾一律拒签（两种模式都拒）。显式 `mode=pair|local` 的授权路径保持原校验。
4. **领片守差核对**：每次实际发片前，`lagfolio/readers/guard.py` 用**当前有效读卡**的 `guard`
   与卡上仅针对同一运行、同一发布对（A,B）的新比测（与版内原差界取交）复核固定修正；
   最坏残差超过卡守差返回 `409 reader-guard`，卡证据与原版界冲突返回 `409 card-evidence-conflict`。
   拒收/缺轨都在写回执的同一事务之外回滚，**不写 receipts**，但写一条 `slice-reject` 顺序日志，
   并可经 `GET status` 的 `rejections` 与 `GET events` 复查。卡上比测只属于该修订卡，不转给下一张卡；
   版内修正与已发原片永不重算。

---

## 2. 普通班次 `demo`（CLI，含重启查票）

```sh
export PYTHONPATH=src
rm -rf /tmp/lag-demo && mkdir -p /tmp/lag-demo
python3 -m lagfolio --db /tmp/lag-demo/viewer.sqlite3 demo \
  | python3 -m json.tool | sed -n '1,40p'
# 新进程凭请求号复查原票：
python3 -m lagfolio --db /tmp/lag-demo/viewer.sqlite3 receipt slice-start
```

实测关键输出（`demo` 内观测为 A→B `[4,6]`，预算 2）：

```json
"edition": {"mode": "pair", "floor": 0, "tracks": ["A", "B"], "band": [4, 6], "correction": 5},
"receipt": {
  "request": "slice-start", "tick": 0, "card_revision": 1, "guard": 2,
  "correction": 5,
  "tracks": [
    {"clock": "A", "raw": 0, "aligned": 0, "trace": "prefill-0"},
    {"clock": "B", "raw": 5, "aligned": 0, "trace": "decode-0"}
  ],
  "support": {"check": "pair-guard", "accepted": true,
              "edition_band": [4, 6], "effective_band": [4, 6],
              "worst_residual": 1, "card_guard": 2}
}
```

`receipt slice-start` 在全新进程中返回同一 `payload_stamp` 与同一张票。不带 `--db` 的
`python3 -m lagfolio demo`（临时柜）同样可用，79 个单测中的既有 demo/交付合同全部保持通过。

---

## 3. 对照窗：同一直接测带，不同双轨签发资格

`fixtures/linked.json` 与 `fixtures/diverted.json` 的直接测带都是 A→B `[0,8]`，
区间数值集合相同（`[0,8]`、`[0,0]`、`[3,7]`），唯一差别是第三条桥接观测的有身份端点：

- `linked`：`zero A→R [0,0]` + `bridge R→B [3,7]`，把 B-A 收紧到 **`[3,7]`**；
- `diverted`：`zero A→R [0,0]` + `bridge R→X [3,7]`，R-X 分量与 B 无关，B-A 仍是 **`[0,8]`**。

可直接复跑的 CLI 序列（把 fixture 拆成请求文档；驱动脚本已把这些命令逐条记录在
`docs/transcript-cli.txt`）：

```sh
export PYTHONPATH=src
W=/tmp/lag; rm -rf "$W"; mkdir -p "$W"
python3 - "$W" <<'PY'
import json, pathlib, sys
w = pathlib.Path(sys.argv[1])
for name in ("linked", "diverted"):
    doc = json.load(open(f"fixtures/{name}.json"))
    d = w / name; d.mkdir(parents=True)
    json.dump(doc["manifest"], open(d / "manifest.json", "w"))
    for i, p in enumerate(doc["packets"]):
        json.dump(p, open(d / f"packet-{i}.json", "w"))
PY
DB=$W/linked.sqlite3
python3 -m lagfolio --db "$DB" open @$W/linked/manifest.json
for p in $W/linked/packet-*.json; do python3 -m lagfolio --db "$DB" upload @"$p"; done
python3 -m lagfolio --db "$DB" seal '{"run":"linked"}'
python3 -m lagfolio --db "$DB" report linked
python3 -m lagfolio --db "$DB" strategy linked
# 无显式模式：程序选择 pair，修正 5（[3,7]、预算 2 的唯一合规整数）
python3 -m lagfolio --db "$DB" issue '{"run":"linked","edition":"linked-auto"}'
# pair 版 floor=overlap=2：启动段 tick0 必须被 watermark 拒绝且不留票
python3 -m lagfolio --db "$DB" connect '{"reader":"viewer","station":"ctrl"}'
python3 -m lagfolio --db "$DB" slide @fixtures/opening-reader.json
python3 -m lagfolio --db "$DB" collect '{"edition":"linked-auto","reader":"viewer","request":"startup-blocked","tick":0}' \
  ; echo "exit=$?"   # stderr: code=watermark, "Edition does not include the primary-only leading segment"
python3 -m lagfolio --db "$DB" footprint linked-auto
```

实测 `report linked`（节录）：

```json
{"run": "linked", "state": "bounded", "band": [3, 7], "proof": ["bridge", "zero"],
 "evidence": "7c99d1d947a84680d4963380863b5933432707fb5428b399b5876c895a713037",
 "bounds": {
   "lower": {"difference": 3, "evidence": [
     {"id": "bridge", "from": "B", "to": "R", "role": "lower", "weight": -3},
     {"id": "zero",   "from": "R", "to": "A", "role": "lower", "weight":  0}]},
   "upper": {"difference": 7, "evidence": [
     {"id": "zero",   "from": "A", "to": "R", "role": "upper", "weight": 0},
     {"id": "bridge", "from": "R", "to": "B", "role": "upper", "weight": 7}]}}}
```

`issue` 返回 `"mode":"pair","floor":2,"tracks":["A","B"],"band":[3,7],"correction":5`；
`strategy linked` 的 `recommendation.corrections` 为 `[5]`。

对照样本 `diverted`：

```sh
DB2=$W/diverted.sqlite3
python3 -m lagfolio --db "$DB2" open @$W/diverted/manifest.json
for p in $W/diverted/packet-*.json; do python3 -m lagfolio --db "$DB2" upload @"$p"; done
python3 -m lagfolio --db "$DB2" seal '{"run":"diverted"}'
python3 -m lagfolio --db "$DB2" report diverted        # -> band [0,8], proof ["wide"]
python3 -m lagfolio --db "$DB2" issue '{"run":"diverted","edition":"div-auto"}'
# -> mode local, correction null, floor 0, tracks ["A"]（程序选择的合规策略）
python3 -m lagfolio --db "$DB2" issue '{"run":"diverted","edition":"div-pair","mode":"pair"}' \
  ; echo "exit=$?"   # -> 409/CLI exit 2, code=publish-budget
```

`[0,8]` 在预算 2 下的可用修正区间是 `[8-2, 0+2]=[6,2]`（空），不存在合规固定修正，
所以无模式签发改走 `local`：A 轨自 tick 0 起全部可领，但整版不能用于两轨对拍。
在另一个独立档案上显式 `mode:"local"` 签 linked（`linked-only`）仍按授权路径成功，
并可领取 tick 0 与 tick 4 的单 A 片（`aligned` 分别为 0、4）。

### 相斥观测拒签

在 linked 同一运行上**追加一条格式合法**的相斥观测 `clash-direct A→B [10,12]`
（与既有 `wide [0,8]` 构成负环，权值和 −2）：

```json
{"run":"clash","packet":"p-clash","observations":[
  {"id":"clash-direct","from":"A","to":"B","band":[10,12]}]}
```

`report` 为 `state:"incompatible", band:null, proof:["clash-direct","wide"]`；
随后无论无模式签发还是显式 `mode:"local"`，均返回 `code=no-model`
（"Conflicting evidence cannot support a publication"）。冲突随封存落库，换进程重开仍拒签。

### 切分/乱序/重送不变性

驱动场景 3 把三条观测打乱并等值重复后放进单个包、再换切分重送：
封存证据始终是 `7c99d1d9…3037`（与 `fixtures/remote-edition.json` 内的 evidence 一致），
报告恒为 `[3,7] / ["bridge","zero"]`，台账 `unique=3`。

---

## 4. 正确进口：兼容双轨件装入“只登记清册”的运行

`fixtures/remote-edition.json` 顶层就是 `{"run":"linked","ticket":{…}}`，
其 `manifest` 摘要等于本地规范化后的 linked 清册摘要
（`58efb3da…affe`，单测 `test_imported_fixture_works_in_isolated_cabinet` 长期合同）。
在**只 open 了 manifest、没有 upload/seal** 的档案里：

```sh
DB3=/tmp/lag-remote.sqlite3; rm -f "$DB3"*
# 只登记清册（manifest 已在第 3 节拆到 /tmp/lag/linked/manifest.json），不上传、不封存
python3 -m lagfolio --db "$DB3" open @/tmp/lag/linked/manifest.json
python3 -m lagfolio --db "$DB3" attach @fixtures/remote-edition.json
python3 -m lagfolio --db "$DB3" attach @fixtures/remote-edition.json   # 幂等
python3 -m lagfolio --db "$DB3" connect '{"reader":"viewer","station":"remote-desk"}'
# 能接受的守差：opening 卡 guard=2、无新比测
python3 -m lagfolio --db "$DB3" slide @fixtures/opening-reader.json
python3 -m lagfolio --db "$DB3" collect '{"edition":"remote","reader":"viewer","request":"remote-opening-1","tick":2}'
```

首片实测：A `raw=2 aligned=2`、B `raw=7 aligned=2`；
`support` 为 `edition_band=[3,7], effective_band=[3,7], correction=5, card_guard=2, worst_residual=2, accepted=true`。

**不能接受的守差**（独立档案，rev1 卡 `guard=1`、无证人）：

```sh
cat > /tmp/lag/weak-card.json <<'JSON'
{"reader":"viewer","run":"linked","revision":1,"guard":1,"socket":"weak-guard","witnesses":[]}
JSON
DB4=/tmp/lag-remote-bad.sqlite3; rm -f "$DB4"*
python3 -m lagfolio --db "$DB4" open @/tmp/lag/linked/manifest.json
python3 -m lagfolio --db "$DB4" attach @fixtures/remote-edition.json
python3 -m lagfolio --db "$DB4" connect '{"reader":"viewer","station":"bad"}'
python3 -m lagfolio --db "$DB4" slide @/tmp/lag/weak-card.json
python3 -m lagfolio --db "$DB4" collect '{"edition":"remote","reader":"viewer","request":"weak-1","tick":2}'
# stderr: code=reader-guard；detail.worst_residual=2, detail.card_guard=1
python3 -m lagfolio --db "$DB4" collected remote          # count=0
python3 -m lagfolio --db "$DB4" status remote 2          # GET 必填参数是位置参数：edition tick
python3 -m lagfolio --db "$DB4" inventory                # tables.receipts = 0
```

GET 子命令的必填参数是位置参数（例如 `status remote 2`、`receipt opening-1`、
`reader-card viewer 2`），可选参数用 `--after`、`--limit`、`--subject` 等。

---

## 5. 一次换卡续领：opening → middle（可续）/ right（拒），独立档案 + 重启原票

两个**相互独立的档案**（各自完整走 open→upload 三包→seal→无模式 issue `linked-pair`，
程序签出与兼容件同坐标的 pair `[3,7] c=5 floor=2`），都先用 `opening-reader.json`
（rev1, guard 2, 无证人）领取 tick 2，请求号 `opening-1`：

```sh
# 档案 M（middle）
python3 -m lagfolio --db /tmp/lag-mid.sqlite3 ... # 同第 3 节 linked 流程 + issue linked-pair
python3 -m lagfolio --db /tmp/lag-mid.sqlite3 connect '{"reader":"viewer","station":"site-mid"}'
python3 -m lagfolio --db /tmp/lag-mid.sqlite3 slide @fixtures/opening-reader.json
python3 -m lagfolio --db /tmp/lag-mid.sqlite3 collect \
  '{"edition":"linked-pair","reader":"viewer","request":"opening-1","tick":2}'
python3 -m lagfolio --db /tmp/lag-mid.sqlite3 slide @fixtures/middle-reader.json   # rev2 guard1 证人 [4,6]
python3 -m lagfolio --db /tmp/lag-mid.sqlite3 collect \
  '{"edition":"linked-pair","reader":"viewer","request":"middle-next","tick":3}'
# 实测成功：rev=2, correction=5；A 3→3，B raw 8 对齐 3；
# support.effective_band=[4,6], worst_residual=1 <= guard=1
# 重启语义：新进程用同一请求号再请首片 -> 同一 payload_stamp、card_revision=1
python3 -m lagfolio --db /tmp/lag-mid.sqlite3 collect \
  '{"edition":"linked-pair","reader":"viewer","request":"opening-1","tick":2}'
python3 -m lagfolio --db /tmp/lag-mid.sqlite3 receipt opening-1
```

middle 档案还续装了 rev3 无证人卡（guard 2）领 tick 4：
`effective_band` 回到版内原界 `[3,7]`、`witness_ids=[]`，证明 middle 的比测不转给下一张卡。

```sh
# 档案 R（right）—— 与 M 完全独立，避免同一读卡机 rev2 内容冲突
python3 -m lagfolio --db /tmp/lag-right.sqlite3 ... # 同样的首片流程
python3 -m lagfolio --db /tmp/lag-right.sqlite3 slide @fixtures/right-reader.json  # rev2 guard1 证人 [6,7]
python3 -m lagfolio --db /tmp/lag-right.sqlite3 collect \
  '{"edition":"linked-pair","reader":"viewer","request":"right-next","tick":3}'
# stderr: code=reader-guard
#   "Card viewer revision 2 guard 1 cannot support correction 5 over effective
#    difference [6, 7]: worst corrected residual 2"
python3 -m lagfolio --db /tmp/lag-right.sqlite3 status linked-pair 3
#   receipt=null；rejections[0].code="reader-guard"（正常入口可查拒收原因）
python3 -m lagfolio --db /tmp/lag-right.sqlite3 collected linked-pair
#   count=1，只有 tick 2 的 opening 票；tick 3 无收片记录
python3 -m lagfolio --db /tmp/lag-right.sqlite3 events --subject linked-pair
#   含 ("slice", tick2) 与 ("slice-reject", reader-guard)
python3 -m lagfolio --db /tmp/lag-right.sqlite3 receipt opening-1   # 原票仍在
```

判定数学：right 卡证人把有效差界收窄/移到 `[6,7]`，固定修正仍是版内的 5，
最坏绝对残差 `max(|6-5|,|7-5|)=2 > 卡守差 1`，故不能续领；
middle 的 `[4,6]` 下最坏残差为 1，恰好满足守差 1。任何卡证人与版内 `[3,7]`
不相交（如 `[10,12]`）则返回 `card-evidence-conflict`。

---

## 6. HTTP 操作（与 CLI 同一工作台动作与错误表示）

```sh
export PYTHONPATH=src
# 服务器 A：对照窗（完整封存 + 无模式签发）
python3 -m lagfolio --db /tmp/lag-http-control.sqlite3 serve --host 127.0.0.1 --port 22891 &
# 服务器 B：只登记清册的兼容进口 + 换卡守差（独立档案，避免与 A 的同运行发布版冲突）
python3 -m lagfolio --db /tmp/lag-http-remote.sqlite3  serve --host 127.0.0.1 --port 22892 &
sleep 1
curl -s http://127.0.0.1:22891/healthz            # {"status":"ok"}
curl -s http://127.0.0.1:22891/routes | python3 -m json.tool | less
```

业务路由为 `/api/<CLI 命令>`：写用 POST JSON，查用 GET query；
错误返回 `{"code","message",("detail")}`，输入问题 400、未登记 404、业务冲突 409。

```sh
# --- 服务器 A：对照窗（manifest 已在第 3 节拆到 /tmp/lag/linked）---
A=http://127.0.0.1:22891/api
curl -s -X POST $A/open   -H 'Content-Type: application/json' -d @/tmp/lag/linked/manifest.json
for p in /tmp/lag/linked/packet-*.json; do
  curl -s -X POST $A/upload -H 'Content-Type: application/json' -d @"$p" >/dev/null
done
curl -s -X POST $A/seal   -H 'Content-Type: application/json' -d '{"run":"linked"}'
curl -s "$A/report?run=linked" | python3 -m json.tool          # band [3,7]
curl -s -X POST $A/issue -H 'Content-Type: application/json' \
  -d '{"run":"linked","edition":"linked-auto"}' | python3 -m json.tool
curl -s "$A/strategy?run=linked" | python3 -m json.tool

# --- 服务器 B：正确进口 + opening 首片 + right 换卡拒收 ---
B=http://127.0.0.1:22892/api
curl -s -X POST $B/open   -H 'Content-Type: application/json' -d @/tmp/lag/linked/manifest.json
curl -s -X POST $B/attach  -H 'Content-Type: application/json' -d @fixtures/remote-edition.json
curl -s -X POST $B/connect -H 'Content-Type: application/json' \
  -d '{"reader":"viewer","station":"http-desk"}'
curl -s -X POST $B/slide  -H 'Content-Type: application/json' -d @fixtures/opening-reader.json
curl -s -X POST $B/collect -H 'Content-Type: application/json' \
  -d '{"edition":"remote","reader":"viewer","request":"http-open-1","tick":2}' \
  | python3 -c 'import json,sys; r=json.load(sys.stdin); print([(t["clock"],t["aligned"]) for t in r["tracks"]], r["support"]["worst_residual"])'
# -> [["A", 2], ["B", 2]] 2
curl -s -X POST $B/slide -H 'Content-Type: application/json' -d @fixtures/right-reader.json >/dev/null
curl -s -i -X POST $B/collect -H 'Content-Type: application/json' \
  -d '{"edition":"remote","reader":"viewer","request":"http-right-2","tick":3}' \
  | grep -E '^HTTP|reader-guard|worst_residual|effective_band'
# HTTP/1.0 409 ... "code":"reader-guard" ... "effective_band":[6,7],"worst_residual":2,"card_guard":1
curl -s "$B/status?edition=remote&tick=3" | python3 -m json.tool   # receipt=null, rejections=[reader-guard]
curl -s "$B/events?subject=remote&limit=20" | python3 -m json.tool
```

手工片段演示了“opening 领首片成功 → right 换卡被守差拦下”。要求的 **middle 可续 / right
不可续两个相互独立档案** 由 `python3 scripts/walkthrough.py --backend http` 自动拉起 5 个
独立 server 完成（每个档案一个 SQLite 与端口，避免同一读者机 rev2 内容冲突），逐条
请求/响应与 76 条断言见 `docs/transcript-http.txt`：其中 7 次预期 `409` 分别是
one-edition、watermark、publish-budget、两次 no-model、两次 reader-guard（remote 弱卡
与 right 换卡）。CLI 版的同等完整记录见 `docs/transcript-cli.txt`。演示结束用
`jobs` 查看后台 server 并 `kill` 对应 PID。

---

## 7. 实测汇总（本次修复后本机执行）

| 检查 | 命令 | 结果 |
|---|---|---|
| 全量单测 | `python3 -m unittest discover -s tests` | **80 passed**（原 65 + 新增 15） |
| CLI 全场景 | `scripts/walkthrough.py --backend cli` | **76 assertions passed** |
| HTTP 全场景 | `scripts/walkthrough.py --backend http` | **76 assertions passed**，预期 409 ×7 |
| 回归基准 | `python3 -m lagfolio demo` | pair c=5，tick0 双轨对齐 `[0,0]` |
| 性能 | `python3 -m lagfolio bench --count 1024 --runs 5` | 约 3.4 万行/秒，p95 ≈ 32 ms（4 钟图） |
| 拆合对拍 | `python3 -m lagfolio fuzz --seed 827 --rounds 25` | `mismatch: null` |
| linked 校时 | report | `[3,7] bounded`，证据 `zero`+`bridge`，唯一修正 5 |
| diverted 校时 | report | `[0,8] bounded`，证据 `wide`，pair 预算无解 → 自动 local |
| 相斥观测 | clash run | `incompatible`，auto/local 签发均 `no-model` |
| 换卡 middle | tick3 | 成功，`[4,6]` 最坏残差 1 ≤ guard 1，修正保持 5 |
| 换卡 right | tick3 | `409 reader-guard`，`[6,7]` 最坏残差 2 > guard 1，零回执 |
| 重启原票 | 新进程同请求号 / `receipt` | 同一 `payload_stamp`，首票 card_revision=1 |

复跑环境：Linux、Python 3.11.2、仅标准库；SQLite 随 Python 内置。
