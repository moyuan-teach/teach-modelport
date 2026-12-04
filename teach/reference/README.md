# ModelPort · Stage 3 参考实现与 Schema 2.0 验收

本目录提供与 `starter/` 严格对齐的完整参考实现（零第三方运行时依赖，支持 Python 3.9–3.13），并直接对接仓库根目录中的真实 ModelPort Rust 生产源码。

## 一键运行全量 18 项契约验收

```bash
python3 -m pytest ../tests/test_modelport.py -v
python3 verify.py
```

验收通过时 `verify.py` 退出码为 `0`，并产出 `verification-report.json`（`schema_version: "2.0"`, `project_slug: "modelport"`, `passed: true`, `score: 100.0`, `total_tests: 18`）。
