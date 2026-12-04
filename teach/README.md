# Stage 3 教学实训伴侣（`teach-modelport`）

> 在线分屏源码工作台与 8 章逐行剖析：[https://cs.playoffer.cn/projects/modelport](https://cs.playoffer.cn/projects/modelport)

本目录提供与墨圆大模型 Stage 3 旗舰项目 **ModelPort** 配套的 **零依赖 Python 架构契约脚手架 (`starter/`)**、**完整参考实现 (`reference/`)** 与 **18 项 Schema 2.0 自动化验收测试 (`tests/`)**，直接锚定仓库根目录中的真实 Rust 生产模型网关源码（基线 commit `7bee0fb829f7f9b68cba335d377db349aacc251f`，v0.1.3）。

## 快速运行教学契约验收（零外部依赖，仅需 Python 3.9+ 与 pytest）

```bash
python3 -m pytest teach/tests/test_modelport.py -v
python3 teach/reference/verify.py
```

---

# ModelPort · 生产级自托管多协议 AI 模型路由与计费网关全景

## 1. 业务目标：从“裸反向代理”升级为可治理、可核账、可容灾的模型网关

当研发团队（20–50 人）同时使用 Claude Code、Qwen Code、OpenAI SDK 与内部 Agent 工作流接入本地推理服务（vLLM / SGLang / Ollama）与云端商用模型（DeepSeek / Anthropic / OpenAI-compatible）时，简单转发请求会迅速撞上五大生产级事故：

1. **多协议语义失真与静默降级**：Anthropic Messages 与 OpenAI Chat Completions 在 `system` 块、Tool Use Schema、流式事件与错误语义上存在显著差异；若网关不做类型化中间表示（Exchange IR）和严格保真门禁（Strict Fidelity），就会在转换中悄悄丢失工具约束或结构化输出。
2. **敏感代码外泄缺乏 Fail-Closed 边界**：开发者误将含密钥、未分级或内部源码的请求发往云端模型；若无默认 `local_strict` 与 `DataClassification` 强制拦截机制，敏感上下文会直接流出内网。
3. **轮询打碎 KV-Cache 与单维 RPM 限流失效**：朴素轮询将共享 System Prompt / 多轮前缀打散到不同副本导致 TTFT 飙升；单一 RPM 限流挡不住 64K 长上下文大包打爆显存，离线批处理挤垮前台实时交互。
4. **多供应商抖动雪崩与凭证冷却缺失**：面对上游 401/402 余额不足、429 限流风暴或 503 区域中断，缺少错误分类、凭证轮换冷却与每路由三态熔断器会引发雪崩重试。
5. **估算值冒充账单、SSE 断连漏计费与进程退出丢账**：流式中断若不取消上游或不核算已发部分 Token 会造成账务漏损；若把粗略估算（`cost_estimate`）静默当成可结算账单（`billable_cost`），更会引发财务对账灾难。

**ModelPort** 以单进程 Rust（Axum + Tokio + SQLx/PostgreSQL + Rustls）构建了真实生产级多协议模型网关，并配套独立 React 管理控制台。本专题采用「**真实 Rust 生产源码精读 + 零依赖 Python 契约仿真与算法实验室 + 18 项 Schema 2.0 自动验收**」双轨模式，覆盖网关协议、外发治理、KV 前缀路由、双维限流、三态熔断、流式计费、影子帕累托寻优与混沌跨区容灾全链路。

## 2. 八大核心模块映射：真实 Rust 生产源码 × Python 契约实验室

```mermaid
flowchart TD
    IN["Claude Code / Qwen Code / OpenAI SDK"] --> IR["1. 多协议 IR 与保真门禁<br/>src/exchange.rs + src/fidelity.rs<br/>Lab: src/contracts.py"]
    IR --> GOV["2. 身份、策略与数据外发治理<br/>src/policy.rs + src/governance.rs<br/>Lab: src/modelport_bridge.py"]
    GOV --> RL["3. 双维 RPM/TPM 限流与优先级卸载<br/>src/governance.rs (Interactive/Batch 队列)<br/>Lab: src/rate_limiter.py"]
    RL --> PR["4. 前缀亲和一致性哈希与智能路由<br/>src/smart_router.rs + 0007_smart_routing_decisions.sql<br/>Lab: src/prefix_router.py"]
    PR --> RES["5. 凭证冷却、三态熔断与 Tool Use 硬护栏<br/>src/provider_status.rs + src/tool_use.rs<br/>Lab: src/resilience_router.py"]
    RES --> SSE["6. SSE 生命周期、优雅排空与计费账本<br/>src/stream_lifecycle.rs + src/pricing.rs + src/finalization.rs<br/>Lab: src/stream_billing.py"]
    SSE --> OBS["7. 有界基数指标、TTFT/TPOT 与影子镜像<br/>src/metrics.rs + src/smart_router.rs (shadow)<br/>Lab: src/observability_eval.py"]
    OBS --> CHAOS["8. 多区混沌容灾演练与灰度门禁<br/>src/provider_status.rs + src/finalization.rs<br/>Lab: ChaosGatewayDrill + evaluate_gateway_canary"]
```

## 3. 生产级架构取舍矩阵（Why This Design）

| 架构决策维度 | ModelPort 生产级设计 | 常见 Demo / 朴素反向代理 | 核心工程收益与代价取舍 |
| :--- | :--- | :--- | :--- |
| **多协议转换边界** | **类型化 `ExchangeRequest` IR + `fidelity.rs` 严格保真拒绝静默丢块** | 裸 JSON 字典拼接转发，不识别字段直接丢弃 | 杜绝 Tool Use / System Block 静默失真；代价是新增协议字段需显式扩展 IR |
| **数据外发与安全默认** | **`DataClassification::Unknown/Sensitive` 强制本地执行（`local_strict`）** | 默认全量路由云端 API，靠人工口头约定 | 彻底封堵敏感源码外泄风险；代价是开启云路由前必须显式配置项目策略与数据分级 |
| **前缀亲和与热点保护** | **64 虚拟节点一致性哈希 + `1.25x` 有界负载热备溢出 + SmartRouter 会话亲和** | Round-Robin 轮询或纯静态哈希 | 兼顾高 KV-Cache 命中率与热点抗打爆；代价是网关需维护轻量负载/槽位视图 |
| **多租户限流与背压** | **双维 RPM+TPM 令牌桶 + 流后幂等对账 + `P0/P1/P2` 优先级卸载** | 仅按 RPM 固定窗口限流 | 防止 64K 长上下文大包打爆显存，拥塞时保活核心交互业务 |
| **成本归因与账务诚信** | **`UsageCharge` 严格分离 `cost_estimate` / `actual_cost` / `billable_cost` + `FinalizationTracker` 优雅排空** | 把估算值直接当成账单写库，断连或重启直接丢账 | 估算绝不静默变成正式计费，断连精准部分结算，进程停机不丢在途账本 |
| **新模型切流与容灾** | **`shadow` 零阻塞影子对比 + 确定性混沌跨区演练 + `PROMOTE/HOLD/ROLLBACK` 门禁** | 直接切线上流量、靠人工看大盘决定回滚 | 零用户延迟风险评估性价比帕累托前沿，错误率/TTFT/成本越线自动拦截 |

## 4. 八章精读与实训通关路线

- **Chapter 1**：多协议 Exchange IR、严格保真校验、`DataClassification` 外发治理与规范化前缀指纹（`src/exchange.rs`、`src/fidelity.rs`、`src/governance.rs` + `contracts.py`、`modelport_bridge.py`）
- **Chapter 2**：KV-Cache 前缀亲和一致性哈希、有界负载热备溢出与 ModelPort `SmartRouter` 会话亲和（`src/smart_router.rs` + `prefix_router.py`）
- **Chapter 3**：多租户 RPM/TPM 双维令牌桶、优先级卸载与 `policy.rs` / `governance.rs` 配额治理（`src/policy.rs`、`src/governance.rs` + `rate_limiter.py`）
- **Chapter 4**：多 Provider 三态熔断、凭证冷却轮换与 `tool_use.rs` 能力安全 Fail-Closed 选路（`src/provider_status.rs`、`src/tool_use.rs` + `resilience_router.py`）
- **Chapter 5**：SSE 流式生命周期、断连即时取消部分结算、`UsageCharge` 账务证据分离与优雅排空（`src/stream_lifecycle.rs`、`src/pricing.rs`、`src/finalization.rs` + `stream_billing.py`、`modelport_bridge.py`）
- **Chapter 6**：TTFT/TPOT 分位观测、有界基数 Prometheus 指标（`MAX_MESSAGE_SERIES = 512`）与 Schema 2.0 门禁（`src/metrics.rs` + `observability_eval.py`）
- **Chapter 7**：影子流量非阻塞镜像（`shadow_disagreement`）、PostgreSQL 路由决策账本与帕累托成本寻优（`src/smart_router.rs`、`migrations/0007_smart_routing_decisions.sql` + `observability_eval.py`）
- **Chapter 8**：上游断供混沌演练、多区灾备切换与自动化灰度放量门禁（`src/provider_status.rs`、`src/finalization.rs` + `observability_eval.py`）

## 5. 本地拉取、实验与自动化验收（双渠道）

### 方式一：公开教学仓库（GitHub）

```bash
git clone https://github.com/moyuan-teach/teach-modelport.git
cd teach-modelport

# 运行 18 项架构契约测试 & 生成 Schema 2.0 验收报告
python3 -m pytest teach/tests/test_modelport.py -v
python3 teach/reference/verify.py
```

### 方式二：训练营 Git 网关（Bootcamp Git Gateway）

```bash
git clone https://cs.playoffer.cn/git/modelport.git
cd modelport

# 1. 在 teach/starter/ 完成各章 TODO 后运行自检
cd teach/starter && python3 verify.py

# 2. 运行参考实现校验，对比 Schema 2.0 满分报告
cd ../reference && python3 verify.py
```

> 若想启动完整的 Rust 网关 + React Dashboard + PostgreSQL 生产环境，直接回到仓库根目录按照 [快速开始](../README.zh-CN.md#快速开始) 执行 `scripts/setup.sh` 与 Docker Compose 流程即可。
