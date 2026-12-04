# ModelPort · Stage 3 教学实训 Starter 脚手架

本目录包含 ModelPort 8 章实战的全部零依赖 Python 3.9+ 骨架代码（`src/`）与 Schema 2.0 自动化验收入口（`verify.py`）。

## 模块与章节对应

| 文件 | 对应章节 | 需补齐核心能力 | 对应 ModelPort 生产源码 |
| :--- | :--- | :--- | :--- |
| `src/contracts.py` | Chapter 1 | 规范化文本与确定性 SHA-256 前缀指纹 `compute_prefix_hash` | `src/exchange.rs`, `src/fidelity.rs` |
| `src/modelport_bridge.py` | Chapter 1 & 5 | `evaluate_egress_governance` 外发隔离 + `evaluate_pricing_evidence` 账务证据分离 | `src/governance.rs`, `src/pricing.rs` |
| `src/prefix_router.py` | Chapter 2 | 64 虚拟节点一致性哈希、有界 LRU KV-Cache 与 1.25x 热备溢出 | `src/smart_router.rs` |
| `src/rate_limiter.py` | Chapter 3 | 单调时钟双维 RPM/TPM 令牌桶、流后幂等对账与 P0/P1/P2 卸载 | `src/policy.rs`, `src/governance.rs` |
| `src/resilience_router.py` | Chapter 4 | 每路由三态熔断器与能力/延迟约束 Fail-Closed 自适应路由 | `src/provider_status.rs`, `src/tool_use.rs` |
| `src/stream_billing.py` | Chapter 5 | 单调序 SSE 帧、断连部分 Token 计费与缓存折扣幂等账本 | `src/stream_lifecycle.rs`, `src/pricing.rs`, `src/finalization.rs` |
| `src/observability_eval.py` | Chapter 6–8 | TTFT/TPOT 分位观测、零阻塞影子镜像、混沌多区演练与灰度门禁 | `src/metrics.rs`, `migrations/0007_smart_routing_decisions.sql` |

## 本地单测与验收命令

```bash
# 按章节运行对应契约测试
MODELPORT_SRC_DIR="$PWD/src" python3 -m pytest ../tests/test_modelport.py -k "prefix_hash or modelport_rust" -v

# 运行全部 18 项测试并产出 verification-report.json (Schema 2.0)
python3 verify.py
```
