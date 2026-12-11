# Lagfolio HTTP

`GET /healthz` 查看可用状态，`GET /routes` 列出可用路由。业务路由为 `/api/<CLI 命令>`。写入路由接收 JSON，查询路由读取 URL 查询。回执用 GET `receipt?request=<标识>` 复查。失败返回 `code`、`message`，输入格式问题用 400，资源未登记用 404，业务状态冲突用 409。

| 写入路由 | 请求内容 |
|---|---|
| `open` | `fixtures/linked.json` 的 `manifest` |
| `upload` | 同一文件的一个 `packets` 元素 |
| `seal` | `run` |
| `issue` | `run`、`edition`，旧调用支持显式 `mode` 为 `pair` 或 `local` |
| `attach` | `run`、`ticket` |
| `connect` | `reader`、`station` |
| `slide` | `reader`、`run`、`revision`、`socket`、`guard`、可选 `witnesses` |
| `collect` | `edition`、`reader`、`request`、`tick` |

| 查询路由 | 参数 |
|---|---|
| `run`、`coverage`、`samples`、`upload-ledger`、`report`、`support`、`review`、`active` | `run` |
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
| `status` | `edition`、`tick` |
| `preview` | `edition`、`reader`、`tick` |
| `receipt` | `request` |
| `events` | 可选 `after`、`limit`、`subject` |
| `inventory` | 无 |

补充查询可直接用于核对交付：`pair-witnesses` 取 `run`、`start`、`end`，`sensitivity` 取 `run`，`frozen-coordinates` 取 `name`、`tick`，`card-history` 取 `reader`。
