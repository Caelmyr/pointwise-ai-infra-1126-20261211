# Lagfolio 推理切片台

## 本机 Python 测试与 CLI

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src pytest -q -p no:cacheprovider  # 如本机已有 pytest
PYTHONPATH=src python3 -m lagfolio demo
PYTHONPATH=src python3 -m lagfolio bench --count 1024 --runs 5
PYTHONPATH=src python3 -m lagfolio fuzz --seed 827 --rounds 25
```

运行和单测仅需 Python 3.11 标准库。`demo` 从清册到实际领片，`bench` 测量观察归档前的数据处理，`fuzz` 对拍拆合、重送的报告。指定 `--db` 可在同一台账上重启追踪。

```sh
export PYTHONPATH=src
python3 -m lagfolio --db viewer.sqlite3 demo
python3 -m lagfolio --db viewer.sqlite3 receipt slice-start
python3 -m lagfolio --db viewer.sqlite3 serve --port 22891
```

写命令接受 JSON、`@文件` 或 `-` 标准输入。`fixtures/linked.json`、`diverted.json` 各含一份 `manifest` 和若干 `packets`，分别交给 `open` 和 `upload` 后，以 `{"run":"linked"}` 或 `{"run":"diverted"}` 调用 `seal`。`fixtures/remote-edition.json` 可直接交给兼容的 `attach`，须已有对应清册。`connect` 后按同一读卡机的修订顺序切换 `slide`。

接口参数、片段格式和历史兼容行为见 [接口](docs/HTTP.md) 与 [状态合同](docs/SPEC.md)。

## 可选 Docker Compose 部署

```sh
docker compose up --build
```
