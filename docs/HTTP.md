# Lagfolio HTTP

`GET /healthz` 查看可用状态，`GET /routes` 列出可用路由。业务路由为 `/api/<CLI 命令>`。写入路由接收 JSON，查询路由读取 URL 查询。回执用 GET `receipt?request=<标识>` 复查。失败返回 `code`、`message`，输入格式问题用 400，资源未登记用 404，业务状态冲突用 409。

| 写入路由 | 请求内容 |
|---|---|
| `open` | `fixtures/linked.json` 的 `manifest` |
| `upload` | 同一文件的一个 `packets` 元素 |
| `seal` | `run` |
| `issue` | `run`、`edition`；`mode` 可省略，省略时程序按封存差界与清册预算自动选择 `pair`（存在预算内固定修正）或 `local`（否则只发 A 轨）；旧调用支持显式 `mode` 为 `pair` 或 `local` |
| `attach` | `run`、`ticket`（兼容另一柜的稳定摘要原样工件；本地已有封存且证据不同则 409） |
| `connect` | `reader`、`station` |
| `slide` | `reader`、`run`、`revision`、`socket`、`guard`、可选 `witnesses` |
| `collect` | `edition`、`reader`、`request`、`tick` |

`collect` 在写回执前核对当前有效读卡：双轨版用版内原差界与卡上同运行、同发布对（主钟/对照钟）的新比测取交，固定修正下的最坏绝对残差必须 `<= guard`；不足返回 `409 reader-guard`，卡证据与版界冲突返回 `409 card-evidence-conflict`。拒收、缺轨、重复拍都不写 receipts，但会写 `slice-reject` 事件；`status` 同时返回该拍的 `rejections`。回执 `support` 为本次守差判定的完整证据（`effective_band`、`worst_residual`、`witnesses`、保住/放弃用途）。

| 查询路由 | 参数 |
|---|---|
| `run`、`coverage`、`samples`、`upload-ledger`、`report`、`support`、`review`、`active`、`strategy` | `run` |
| `frame` | `run`、`tick` |
| `timeline` | `run`，可选 `after`、`limit` |
| `packet` | `run`、`packet` |
| `witness` | `run`、`name` |
| `compare` | `first`、`second` |
| `deviation` | `run`、`correction` |
| `edition`、`footprint` | `name` |
| `reader`、`reader-history` | `reader`，历史可加 `after` |
| `reader-diff` | `reader`、`first`、`second`（修订号） |
| `reader-card` | `reader`、`revision` |
| `collected` | `edition`，可选 `after`、`limit` |
| `status` | `edition`、`tick`（含 `rejections`） |
| `preview` | `edition`、`reader`、`tick`（只读，不写回执也不写拒收事件） |
| `receipt` | `request` |
| `events` | 可选 `after`、`limit`、`subject`（含 `slice` 与 `slice-reject`） |
| `inventory` | 无 |

补充查询可直接用于核对交付：`pair-witnesses` 取 `run`、`start`、`end`，`sensitivity` 取 `run`，`frozen-coordinates` 取 `name`、`tick`，`card-history` 取 `reader`。`report` 的 `band/state/proof/bounds` 来自全部封存观测的差分约束联立解释：`state` 为 `bounded`、`unsupported`（发布两钟未连通）或 `incompatible`（任意钟存在负环矛盾）；`bounds.lower/upper.evidence` 给出紧界路径上的观测边。`support` 额外返回 `derived` 完整求解结果与全部观测。

端到端复跑（CLI 与 HTTP 两套、含实测记录）见 [WALKTHROUGH.md](WALKTHROUGH.md) 与 `scripts/replay.sh`。
