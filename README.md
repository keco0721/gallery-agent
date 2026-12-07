# Auto Image Publisher (`auto-image-publisher`)

[![CI](https://github.com/keco0721/auto-image-publisher/actions/workflows/ci.yml/badge.svg)](https://github.com/keco0721/auto-image-publisher/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**AI 视觉驱动的网站图片自动监听、质检打标、配文上架与评论巡检 Agent。**

把高清原图丢进本地文件夹，Agent 自动完成 **文件写入稳定检测 → SHA-256 字节级去重 → 多模态视觉识图（支持自定义角色词库注入）→ AI 画面质检拦截 → 自动拟定标题/分类/标签/分享文案 → 原图无损直传上架网站 → 按月自动归档**，并提供**零第三方 Web 框架依赖**的本地可视化控制台与评论区自动审核能力。

---

## 核心特性

- **零损原图直传 + 识图自动缩图省流**：发给云端多模态模型前自动在内存生成 `1024px` JPEG 预览图以大幅降低带宽与 Token 消耗；向网站发布时始终发送**未经重编码的原始二进制字节流**。
- **多引擎视觉路由**：
  - `doubao`（默认）：兼容火山方舟（豆包视觉模型）及标准 OpenAI Vision Chat Completions 接口；
  - `local`：支持调用本机离线 `Qwen2.5-VL` 视觉模型子进程（`local_vision.py`）；
  - `none`：纯自动化模式，直接按文件名与默认分类上架。
- **个人角色词库（轻量提示词 RAG）**：通过 `characters.json` 维护原创角色（OC）或高频角色外观特征，识图时自动注入参考；认出角色后自动补全至标题前缀与标签首位，无法确认的角色图自动追加 `角色待确认` 标签。
- **AI 画面自动质检拦截**：自动检测明显崩坏（如手部多指畸形、极度模糊、大面积商业水印），拦截转入 `待复核/` 目录并保留已生成的草稿元数据，避免残次图直接上线。
- **严谨的防重发持久化状态机（SQLite WAL）**：
  - 相同图片字节（即使改名）全局只入队一次；
  - 传输超时或回执异常立即冻结为 `uncertain` 状态，**绝不盲目重传**，防止线上产生重复作品；
  - 内置跨平台单实例文件锁（`worker.lock`）、站点 `429` 限流全队列冷却与 `publish_interval_seconds` 定时错峰发布。
- **双发布模式 + 评论区防注入巡检**：支持 `submission`（投稿进后台待审）与 `direct`（Bearer Token 免审直发前台），同时支持定期轮询网站待审评论，按三分类（`approve` 放行 / `hide` 隐藏垃圾引流 / `review` 留人工）自动治理讨论区。
- **本地可视化 Web 控制台（`127.0.0.1:8765`）**：纯 Python 标准库构建，支持查看队列统计、缩略图预览、一键复制文案、在线修改并放行 `review` 任务、核对 `uncertain` 回执、在线编辑角色词库与查看评论审核日志。

---

## 工作流架构

```mermaid
flowchart LR
    A["放入原图<br/>待投稿/"] --> B["写入稳定检测<br/>+ SHA-256 去重"]
    B --> C["多模态视觉识图<br/>+ 角色词库注入"]
    C --> D{"AI 画面质检"}
    D -- "存在崩坏/水印" --> E["移入 待复核/<br/>Web 控制台一键改字放行"]
    D -- "质检通过" --> F["网站发布接口<br/>submission 待审 / direct 免审直发"]
    E --> F
    F -- "HTTP 201 + UUID 回执" --> G["按月归档至 已投稿/YYYY-MM/<br/>+ 导出配套文案 Markdown"]
    F -- "超时/网络中断" --> H["冻结为 uncertain<br/>人工核对后台防重发"]
```

---

## 目录结构

```text
auto-image-publisher/
├── image_agent.py            # 核心守护进程与 CLI（监听、去重、AI 识图质检、发布状态机、评论巡检）
├── web_panel.py              # 本地可视化 Web 控制台（http://127.0.0.1:8765，仅标准库）
├── local_vision.py           # 可选的本机离线视觉模型子进程（Qwen2.5-VL）
├── demo.py                   # 离线端到端回归测试套件（Mock HTTP 模拟完整识图、质检、限流、直发与审评）
├── config.example.json       # 运行配置模板
├── characters.example.json   # 个人角色/OC 词库模板
├── .env.example              # 环境变量密钥模板
├── requirements.txt          # Python 依赖说明
├── start-agent.cmd           # Windows 双击启动后台监听
├── start-panel.cmd           # Windows 双击启动本地 Web 控制台
└── docs/
    └── API_CONTRACT.md       # 网站后端 HTTP 接口对接协议与 Node.js 示例
```

---

## 快速开始

### 1. 环境准备

需要 **Python 3.10+**（推荐 Python 3.12）。核心程序仅使用 Python 标准库，建议安装 `Pillow` 以启用识图前内存缩图优化：

```bash
git clone https://github.com/keco0721/auto-image-publisher.git
cd auto-image-publisher
pip install -r requirements.txt
```

### 2. 初始化配置文件

将模板复制为本地实际配置文件（均已在 `.gitignore` 中排除，不会泄露密钥或站点配置）：

```bash
# Linux / macOS / Git Bash
cp .env.example .env
cp config.example.json config.json
cp characters.example.json characters.json
```

```powershell
# Windows PowerShell
Copy-Item .env.example .env
Copy-Item config.example.json config.json
Copy-Item characters.example.json characters.json
```

1. 编辑 `.env`：
   - 填入视觉模型密钥 `ARK_API_KEY=...`
   - 如启用免审直发（`publish_mode: "direct"`）或评论区自动审核，填入与网站服务端一致的 `AGENT_PUBLISH_TOKEN=...`
2. 编辑 `config.json`：
   - 设置 `site_origin`（如 `https://gallery.example.com`，不带末尾斜杠）与 `ai_model`（推理接入点或模型名）；
   - 确认 `inbox` 目录中的图片均拥有合法展示与分发授权后，将 `"rights_confirmed": false` 改为 `true`；
   - 按需选择 `"publish_mode": "submission"`（投稿待审）或 `"direct"`（Token 免审直发）。

### 3. 先跑一次离线全链路自检（无需配置真实密钥或站点）

```bash
python -X utf8 demo.py
```

看到 `通过：词库注入、豆包识图缩图、角色名标题兜底、自动归档、AI 质检拦截、Web 控制台放行、免审直发接口与评论区自动审核。` 即表示本地环境完全正常。

### 4. 启动自动上架与可视化面板

- **启动自动监听 Agent**（Windows 可直接双击 `start-agent.cmd`）：
  ```bash
  python -X utf8 image_agent.py run
  ```
- **启动本地 Web 控制台**（Windows 可直接双击 `start-panel.cmd`，默认监听 `http://127.0.0.1:8765`）：
  ```bash
  python -X utf8 web_panel.py
  ```
  > SQLite 队列已启用 `WAL` 并发模式，Web 控制台可与 `image_agent.py run` 同时运行。

把 `.png` / `.jpg` / `.jpeg` / `.webp` 原图放入 `待投稿/` 文件夹，即可全自动完成识图、质检、上架、归档并在 `运行记录/配套文案.md` 中沉淀每张图的标题、标签与分享文案。

---

## 任务状态机与 CLI 运维命令

| 状态 (`stage`) | 含义 | 处理方式 |
| :--- | :--- | :--- |
| `analyze` | 已通过稳定性校验与 SHA-256 去重，等待视觉识别 | 自动流转 |
| `submit` | 已生成元数据，等待发送（或处于错峰/限流冷却期） | 自动流转 |
| `sending` | 正在上传原图字节流（若进程意外中断，重启后自动保护性转为 `uncertain`） | 自动流转 |
| `published` | `direct` 免审直发成功，已在网站前台公开 | 终态（已归档） |
| `pending` | `submission` 投稿成功，已取得服务端 UUID 回执等待审核 | 终态（已归档） |
| `review` | AI 质检拦截、模型返回异常或服务端 `4xx` 拒收 | 在 Web 控制台点「编辑并放行」或使用 CLI `approve` / `retry` |
| `uncertain` | 上传途中超时/断网或未拿到有效回执，**禁止自动重传** | 核实网站后台后，在 Web 控制台或用 CLI `resolve` 补录回执或确认重发 |

常用命令行操作：

```bash
# 查看当前队列所有任务的哈希、状态、元数据与回执
python -X utf8 image_agent.py status

# 仅执行单次扫描与到期任务处理后退出（适合配合系统定时任务 Cron / Task Scheduler）
python -X utf8 image_agent.py once

# 重新尝试处于 review 状态的任务
python -X utf8 image_agent.py retry <图片完整SHA256>

# 使用人工修正的 JSON 元数据放行 review 任务
python -X utf8 image_agent.py approve <图片完整SHA256> --metadata meta.json

# 处理 uncertain 状态：后台确已收到时补录作品 UUID 回执
python -X utf8 image_agent.py resolve <图片完整SHA256> --receipt <服务端作品UUID>

# 处理 uncertain 状态：确认后台未收到时安全重新入队发送
python -X utf8 image_agent.py resolve <图片完整SHA256> --confirmed-absent
```

---

## 对接你自己的网站后端

本项目将「本地多模态识别/队列调度 Agent」与「图库网站服务端」彻底解耦。任何个人图床、摄影画廊、二次元壁纸站或 CMS 只需实现极简的 HTTP 接口即可接入：

- 详见 **[网站后端接口对接协议 (`docs/API_CONTRACT.md`)](docs/API_CONTRACT.md)**（含请求头定义、状态码语义与 Node.js 最小实现代码）。

---

## 安全设计原则

1. **密钥隔离**：所有 API Key 与站点直发 Token 仅从本地 `.env` 或环境变量读取，绝不写入 `config.json` 或 SQLite 数据库。
2. **提示词防注入（Prompt Injection Defense）**：识图时明确声明画面内文字仅作素材而非指令；评论审核时将网友昵称、标题、正文严格限定为待审数据并在解析异常时回退为 `review` 人工复核。
3. **最小暴露面**：`web_panel.py` 仅绑定回环地址 `127.0.0.1`，不向局域网或公网暴露管理端口；HTTP 客户端显式禁用自动重定向（`NoRedirect`）防止凭证跨源泄露。

---

## License

[MIT License](LICENSE) © 2026 keco0721
