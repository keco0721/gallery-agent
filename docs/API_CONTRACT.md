# 网站后端接口对接协议（Backend API Contract）

`auto-image-publisher` 采用**原图二进制直传 + 请求头携带 URL-encoded JSON 元数据**的轻量 HTTP 协议，不依赖特定后端语言或对象存储 SDK。你的图库 / 内容管理网站只需实现以下接口即可无缝接入。

---

## 1. 图片上架接口（二选一或同时支持）

Agent 支持两种发布模式（由 `config.json` 中的 `publish_mode` 控制）：

| 模式 (`publish_mode`) | 目标端点 | 适用场景 | 鉴权方式 | 成功后本地任务状态 |
| :--- | :--- | :--- | :--- | :--- |
| `"submission"` | `POST /api/submissions` | 投稿进网站后台待审队列 | `Origin` 校验 | `pending` |
| `"direct"` | `POST /api/agent/publish` | 站长自用 Token 免审直接上架前台 | `Authorization: Bearer <AGENT_PUBLISH_TOKEN>` | `published` |

### 1.1 请求格式

- **Method**: `POST`
- **Headers**:
  - `Content-Type`: `image/png` | `image/jpeg` | `image/webp`（由 Agent 根据文件魔数自动识别）
  - `Origin`: 与 `site_origin` 一致（例如 `https://gallery.example.com`）
  - `Authorization`: `Bearer <AGENT_PUBLISH_TOKEN>`（仅 `publish_mode: "direct"` 时携带）
  - `X-Image-Meta`: 使用 `encodeURIComponent`（RFC 3986 URL 编码）编码后的 UTF-8 JSON 字符串
- **Body**: 原始图片二进制字节流（未经重编码或有损压缩，上限 `20 MiB`）

### 1.2 `X-Image-Meta` 解码后的 JSON 结构

```json
{
  "title": "星野凛 · 星夜漫步",
  "category": "角色",
  "tags": ["星野凛", "原创OC", "星空", "长发"],
  "description": "晚风拂过星轨发卡，夜色温柔地落在白色斗篷边沿。",
  "filename": "starry_rin.png",
  "contributor": "YourName",
  "rights": true
}
```

| 字段 | 类型 | 约束说明 |
| :--- | :--- | :--- |
| `title` | `string` | 必填，1–100 字符（UTF-16 码元长度） |
| `category` | `string` | 必填，属于 `config.json` 的 `categories` 列表，不超过 30 字符 |
| `tags` | `string[]` | 最多 10 项，每项 1–30 字符；若识别出角色与作品会自动前置 |
| `description` | `string` | 可选，AI 生成的配套展示文案（最多 2000 字符） |
| `filename` | `string` | 本地原始文件名 |
| `contributor` | `string` | 投稿署名（1–40 字符） |
| `rights` | `boolean` | 恒为 `true`（本地 `rights_confirmed: true` 时才会发送） |

### 1.3 响应规范与状态码约定

Agent 严格依据 HTTP 状态码决定任务状态流转，防止网络抖动导致重复发图：

- **`201 Created`（上架/投稿成功）**：
  响应体需返回 JSON，其中 **`receipt` 必须是标准小写 UUID 字符串**：
  ```json
  {
    "status": "published",
    "receipt": "3fed61e9-10c2-41ce-a06a-76198669254d"
  }
  ```
- **`429 Too Many Requests`（触发站点限流）**：
  - 若响应文本包含 `"正在处理"`：全队列暂停 **30 秒**后重试。
  - 其他 `429`：全队列进入冷却，暂停 **3605 秒（约 1 小时）**后自动恢复。
- **`503 Service Unavailable`（存储配额满）**：
  - 若响应文本包含 `"收满"`：全队列暂停 **3605 秒**。
- **`400 / 401 / 403 / 413 / 415 / 422`（明确的参数或鉴权拒绝）**：
  - 不做盲目重试，任务转入 `review`（需人工复核），原图移入 `待复核/` 并在 Web 控制台展示服务端错误详情。
- **连接超时 / 连接中断 / 非 `201` 未知状态 / 回执非有效 UUID**：
  - 任务立即冻结为 `uncertain`（**绝不自动重传**），需在 Web 控制台或 CLI 执行 `resolve` 核实后台是否已落库，彻底杜绝重复上架。

---

## 2. 评论区 AI 自动审核接口（可选）

当 `config.json` 中 `comment_moderation.enabled` 为 `true` 且配置了 `AGENT_PUBLISH_TOKEN` 时，Agent 会按 `poll_seconds` 周期轮询以下接口。

### 2.1 拉取待审留言

- **Endpoint**: `GET /api/agent/comments?state=pending`
- **Header**: `Authorization: Bearer <AGENT_PUBLISH_TOKEN>`
- **Response (`200 OK`)**:

```json
{
  "comments": [
    {
      "id": "11111111-1111-4111-8111-111111111111",
      "board": "作品交流",
      "title": "好喜欢这张光影",
      "nickname": "小晴",
      "body": "色彩太治愈了，感谢分享高清原图！",
      "parent": {
        "nickname": "楼主昵称",
        "title": "主帖标题",
        "body": "主帖正文摘要"
      }
    }
  ]
}
```
> `parent` 为可选字段（当该留言属于某条主帖下的回复时提供上下文，有助于视觉/文本模型更准确判断语境）。

### 2.2 执行放行或隐藏

- **Endpoint**: `POST /api/agent/comments/:id/approve` 或 `POST /api/agent/comments/:id/hide`
- **Header**: `Authorization: Bearer <AGENT_PUBLISH_TOKEN>`
- **Body**: `{}`
- **Response (`200 OK`)**:
  ```json
  { "ok": true, "state": "published" }
  ```
- **三分类策略**：
  - AI 判定 `approve` → 调用 `/approve` 自动公开；
  - AI 判定 `hide`（且 `auto_hide_spam: true`）→ 调用 `/hide` 自动隐藏；
  - AI 判定 `review`（边缘争议）→ **不调用任何写接口**，保留网站后台 `pending` 状态供站长人工裁决，并在本地 SQLite `comment_reviews` 表标记已审，避免重复消耗模型 Token。

---

## 3. Node.js 最小服务端鉴权与解析示例

> [!IMPORTANT]
> 校验 `AGENT_PUBLISH_TOKEN` 时请务必使用常量时间比对（如 `crypto.timingSafeEqual`），且独立于后台管理员登录密码，便于单独轮换或吊销。

```javascript
import { timingSafeEqual, randomUUID } from 'node:crypto';

function verifyAgentToken(req, expectedToken) {
  if (!expectedToken) return false;
  const auth = String(req.headers.authorization || '');
  if (!auth.startsWith('Bearer ')) return false;
  const actual = Buffer.from(auth.slice(7).trim());
  const expected = Buffer.from(expectedToken);
  return actual.length === expected.length && timingSafeEqual(actual, expected);
}

function parseImageMeta(req) {
  const raw = req.headers['x-image-meta'];
  if (!raw) throw new Error('Missing X-Image-Meta header');
  return JSON.parse(decodeURIComponent(String(raw)));
}

// POST /api/agent/publish 处理示意：
// 1. verifyAgentToken(req, process.env.AGENT_PUBLISH_TOKEN) -> 失败返回 401
// 2. const meta = parseImageMeta(req) -> 校验 title / category / tags / description
// 3. 读取 req 二进制流落盘并用 sharp 生成缩略图，写入数据库 publication_state = 'published'
// 4. 返回 HTTP 201: { status: 'published', receipt: randomUUID() }
```
