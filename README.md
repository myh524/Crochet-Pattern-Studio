# Crochet Pattern Studio · 定制钩织图解智能打版系统

面向自用定制图解业务的 **Local-First AI 辅助打版工作台**。采用 **「AI 规划结构 + 确定性数学引擎算针 + 自动化 Linter 校验 + 离线 3D 轮廓预览 + 实物试钩闭环」** 架构，杜绝大模型裸算针数导致的“AI 假图解”。

---

## 核心 7 步业务工作流（含三道人工审核关卡）

1. **理解需求**：解析客户文字/参考图、目标尺寸、线材密度基准与可拆卸部件，生成可逐项核对的设计清单。
2. **规划部件 → 【Gate 1 人工确认】**：拆解头/身/四肢/服饰/配件，提供多工艺方案优缺点对比并记录选择理由；支持打回重规划或拍板放行。
3. **查找经验（按部件并行）**：检索 `knowledge_base/primitives/` 结构化工艺原语库，核对来源原页、适用条件与差异；找不到依据处显式标为 **「设计假设」**。
4. **写出针法（按部件并行）**：AI 确定几何轮廓与关键工艺，**确定性引擎 (`stitch_math.py`)** 自动计算逐圈针法、错开加针防六边形、中/美式术语与用线估算。
5. **写出装配**：生成封合方式、精确到圈/针的缝合锚点、装配依赖顺序与可拆卸衣物的穿脱操作。
6. **自动检查与修订 → 【Gate 2 人工确认】**：程序 Linter 自动校验针数守恒、曲率（防起波浪/死折）、BLO/FLO 暴露针位、装配死锁及可拆卸衣物通过性周长，并结合 **3D 旋转体预览** 供打版师预检，通过后导出 **试钩校验版**。
7. **实物试钩验证与交付**：录入试钩员实测高度、穿脱松紧与稳定性反馈，系统自动反向校准密度系数并增量重算受影响部件，复检通过后发布 **已实钩验证客户交付版（Markdown / 可打印 A4 HTML）**，并支持将验证部件一键沉淀回经验库。

---

## 目录结构

```text
crochet-pattern-studio/
├── run.py                          # 一键启动工作台与 API 服务
├── start.ps1                       # Windows PowerShell 一键启动脚本
├── .env.example                    # LLM_MODE=mock|live 环境变量模板
├── backend/app/
│   ├── config.py                   # 路径、模型配置与常见毛线密度预设
│   ├── db.py                       # SQLite (SQLModel) 工单与版本快照持久化
│   ├── main.py                     # FastAPI REST + SSE + 静态工作台服务
│   ├── schemas/dsl.py              # Crochet DSL v1 强类型数据契约
│   ├── engines/
│   │   ├── stitch_math.py          # 密度换算、错开加针与逐圈确定性算针引擎
│   │   ├── linter.py               # 针数守恒、曲率、装配拓扑与穿脱周长校验器
│   │   ├── knowledge.py            # 结构化工艺原语混合检索与试钩沉淀引擎
│   │   ├── llm_adapter.py          # Mock / Live (OpenAI 兼容多模态) 适配器
│   │   └── exporter.py             # 试钩版 / 客户交付版 Markdown & 打印级 HTML 导出
│   └── workflow/pipeline.py        # 7 步状态机流水线（并行扇出 + 自动检修订 + 增量修订）
├── knowledge_base/primitives/      # 16+ 条内置结构化钩织工艺原语 JSON
├── frontend/                       # 零构建离线可用 Web 工作台 + HTML5 Canvas 3D 预览
├── tests/                          # 76 项后端单元与全链路集成测试
├── scripts/e2e_demo.py             # 18cm 垂耳小兔旗舰定制单端到端演示脚本
└── workspace/                      # 运行时 SQLite 数据库、工单产物与 demo_output/
```

---

## 快速开始

### 1. 一键启动工作台（默认 Mock 模式，无需 API Key）

在项目根目录运行：

```powershell
.\start.ps1
```

或手动执行：

```powershell
.\.venv\Scripts\python.exe run.py
```

打开浏览器访问：**http://127.0.0.1:8765**

### 2. 切换至真实大模型（Live 模式）

复制 `.env.example` 为 `.env` 并填写你的 OpenAI 兼容接口配置（支持 Gemini OpenAI 兼容端点、OpenAI、DeepSeek、OpenRouter 等）：

```ini
LLM_MODE=live
LLM_API_KEY=sk-xxxx
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o
```

重启 `run.py` 即可生效。

---

## 运行测试与端到端演示

```powershell
# 运行全量 76 项单元与集成测试
$env:PYTHONPATH="."; .\.venv\Scripts\python.exe -m pytest -v

# 运行旗舰定制单（18cm 戴可拆卸毛线帽和背带裤的垂耳小兔）端到端演示
.\.venv\Scripts\python.exe scripts\e2e_demo.py
```

演示产物将输出至 `workspace/demo_output/`（包含试钩版与已验证客户交付版的 `.md` 和 `.html` 文件，浏览器打开 `.html` 后按 `Ctrl+P` 可直接另存为精美 A4 PDF 交付给客户）。

---

## 如何持续扩充你的专属工艺经验库

1. **自动沉淀（推荐）**：每个定制单完成 Step 7 实物验证后，在工作台点击 **「沉淀验证部件到工艺库」**，系统会自动生成 JSON 原语并立即纳入后续检索。
2. **手动新增**：在 `knowledge_base/primitives/` 中按现有 JSON 结构新增工艺卡片（如特定娃衣领型、动物耳朵、鞋底折角），重启或刷新即生效。
