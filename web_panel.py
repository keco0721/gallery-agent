"""Auto Image Publisher · 本地自动上架 Web 控制台（仅本机 127.0.0.1 访问，零第三方依赖）。"""

import argparse
import json
import sqlite3
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import image_agent as agent


HTML_PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Auto Image Publisher · 本地自动上架控制台</title>
<style>
  :root {
    --bg: #f3f6fb;
    --card: #ffffff;
    --line: #e2e8f0;
    --text: #0f172a;
    --muted: #64748b;
    --primary: #2563eb;
    --primary-hover: #1d4ed8;
    --ok: #16a34a;
    --warn: #d97706;
    --danger: #dc2626;
    --chip: #eef2ff;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: "Segoe UI", "Microsoft YaHei", sans-serif; background: var(--bg); color: var(--text); }
  .wrap { max-width: 1180px; margin: 0 auto; padding: 20px; }
  header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 18px; }
  h1 { margin: 0; font-size: 22px; }
  .sub { color: var(--muted); font-size: 13px; margin-top: 4px; }
  .toolbar { display: flex; gap: 8px; align-items: center; }
  button { border: 1px solid var(--line); background: var(--card); color: var(--text); padding: 7px 13px; border-radius: 8px; cursor: pointer; font-size: 13px; transition: .15s; }
  button:hover { border-color: #cbd5e1; background: #f8fafc; }
  button.primary { background: var(--primary); color: #fff; border-color: var(--primary); }
  button.primary:hover { background: var(--primary-hover); }
  button.warn { background: #fffbeb; color: #b45309; border-color: #fde68a; }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 16px; }
  .stat { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; }
  .stat .label { font-size: 12px; color: var(--muted); }
  .stat .val { font-size: 24px; font-weight: 700; margin-top: 4px; }
  .tabs { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }
  .tab { padding: 6px 14px; border-radius: 999px; border: 1px solid var(--line); background: var(--card); font-size: 13px; cursor: pointer; }
  .tab.active { background: var(--primary); color: #fff; border-color: var(--primary); }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 14px; }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 14px; overflow: hidden; display: flex; flex-direction: column; }
  .thumb { height: 210px; background: #e8eef7; display: flex; align-items: center; justify-content: center; overflow: hidden; position: relative; }
  .thumb img { width: 100%; height: 100%; object-fit: contain; background: #eef2f7; }
  .badge { position: absolute; top: 10px; left: 10px; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; background: #fff; box-shadow: 0 2px 8px rgba(15,23,42,.08); }
  .badge.pending, .badge.published { color: var(--ok); }
  .badge.review { color: var(--danger); }
  .badge.uncertain { color: var(--warn); }
  .badge.analyze, .badge.submit, .badge.sending { color: var(--primary); }
  .body { padding: 14px; display: flex; flex-direction: column; gap: 8px; flex: 1; }
  .title { font-size: 16px; font-weight: 600; word-break: break-word; }
  .meta-line { font-size: 12px; color: var(--muted); display: flex; flex-wrap: wrap; gap: 8px; }
  .tags { display: flex; flex-wrap: wrap; gap: 6px; }
  .tag { background: var(--chip); color: #3730a3; padding: 2px 8px; border-radius: 6px; font-size: 12px; }
  .desc { font-size: 13px; color: #334155; background: #f8fafc; border-radius: 8px; padding: 8px 10px; line-height: 1.5; white-space: pre-wrap; }
  .note { font-size: 12px; color: var(--danger); background: #fef2f2; border: 1px solid #fecaca; border-radius: 8px; padding: 7px 10px; }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: auto; padding-top: 6px; }
  .empty { grid-column: 1 / -1; text-align: center; color: var(--muted); padding: 48px 12px; background: var(--card); border-radius: 12px; border: 1px dashed var(--line); }
  dialog { border: 1px solid var(--line); border-radius: 14px; padding: 20px; width: min(520px, 92vw); box-shadow: 0 20px 50px rgba(15,23,42,.18); }
  dialog::backdrop { background: rgba(15, 23, 42, .45); }
  .field { margin-bottom: 12px; }
  .field label { display: block; font-size: 13px; font-weight: 600; margin-bottom: 4px; }
  .field input, .field select, .field textarea { width: 100%; padding: 8px 10px; border: 1px solid #cbd5e1; border-radius: 8px; font-size: 13px; font-family: inherit; }
  .field textarea { min-height: 82px; resize: vertical; }
  .toast { position: fixed; right: 20px; bottom: 20px; background: #0f172a; color: #fff; padding: 10px 16px; border-radius: 10px; font-size: 13px; opacity: 0; pointer-events: none; transition: .2s; }
  .toast.show { opacity: 1; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>Auto Image Publisher · 本地自动上架控制台</h1>
      <div class="sub" id="sys-info">正在加载状态...</div>
    </div>
    <div class="toolbar">
      <button onclick="openComments()">评论审核记录</button>
      <button onclick="openGlossary()">角色词库</button>
      <button class="primary" onclick="loadJobs()">刷新队列</button>
    </div>
  </header>

  <section class="stats" id="stats"></section>
  <nav class="tabs" id="tabs"></nav>
  <main class="grid" id="grid"></main>
</div>

<dialog id="edit-dialog">
  <h3 style="margin:0 0 12px">人工复核并放行投稿</h3>
  <input type="hidden" id="edit-id">
  <div class="field"><label>作品标题</label><input id="edit-title"></div>
  <div class="field"><label>分类</label><select id="edit-category"></select></div>
  <div class="field"><label>标签（用中文或英文逗号分隔，最多 10 个）</label><input id="edit-tags"></div>
  <div class="field"><label>配套文案</label><textarea id="edit-desc"></textarea></div>
  <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:14px">
    <button onclick="document.getElementById('edit-dialog').close()">取消</button>
    <button class="primary" onclick="submitApprove()">保存并放行投稿</button>
  </div>
</dialog>

<dialog id="glossary-dialog">
  <h3 style="margin:0 0 8px">个人角色词库（characters.json）</h3>
  <p class="sub" style="margin:0 0 10px">豆包每次识图时会自动参考这里的自设 OC 与常画角色特征。</p>
  <div class="field"><textarea id="glossary-text" style="min-height:260px;font-family:Consolas,monospace"></textarea></div>
  <div style="display:flex;justify-content:flex-end;gap:8px">
    <button onclick="document.getElementById('glossary-dialog').close()">取消</button>
    <button class="primary" onclick="saveGlossary()">保存词库</button>
  </div>
</dialog>

<dialog id="comments-dialog" style="width:min(680px,94vw)">
  <h3 style="margin:0 0 8px">豆包评论自动审核记录（最近 50 条）</h3>
  <div id="comments-list" style="max-height:60vh;overflow:auto;display:flex;flex-direction:column;gap:10px;margin:10px 0"></div>
  <div style="display:flex;justify-content:flex-end">
    <button onclick="document.getElementById('comments-dialog').close()">关闭</button>
  </div>
</dialog>

<div class="toast" id="toast"></div>

<script>
const STAGE_LABELS = {
  published: "已直接上架",
  pending: "待网站审核",
  review: "需人工复核",
  uncertain: "需核对回执",
  analyze: "待识别",
  submit: "待投稿",
  sending: "发送中"
};
let currentFilter = "all";
let allJobs = [];
let categories = [];

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 2600);
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, m => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[m]));
}

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
  return data;
}

async function loadJobs() {
  try {
    const data = await api("/api/jobs");
    allJobs = data.jobs;
    categories = data.config.categories || [];
    const cd = data.cooldown_left > 0 ? ` · 队列冷却剩余 ${Math.ceil(data.cooldown_left)} 秒` : "";
    const pace = data.config.publish_interval_seconds > 0 ? ` · 错峰间隔 ${data.config.publish_interval_seconds}s` : "";
    document.getElementById("sys-info").textContent =
      `视觉引擎：${data.config.vision_mode} (${data.config.ai_model || "未设置"}) · 质检：${data.config.quality_check ? "开" : "关"}${pace}${cd}`;
    renderStats(data.counts);
    renderTabs(data.counts);
    renderGrid();
  } catch (err) {
    toast("加载失败：" + err.message);
  }
}

function renderStats(c) {
  const items = [
    ["总任务", c.total],
    ["已上架 / 待审", c.pending],
    ["需人工复核", c.review],
    ["需核对回执", c.uncertain],
    ["队列进行中", c.active]
  ];
  document.getElementById("stats").innerHTML = items.map(([k, v]) =>
    `<div class="stat"><div class="label">${k}</div><div class="val">${v}</div></div>`
  ).join("");
}

function renderTabs(c) {
  const tabs = [
    ["all", `全部 (${c.total})`],
    ["review", `需复核 (${c.review})`],
    ["uncertain", `需核对 (${c.uncertain})`],
    ["active", `进行中 (${c.active})`],
    ["pending", `已投稿待审 (${c.pending})`]
  ];
  document.getElementById("tabs").innerHTML = tabs.map(([key, label]) =>
    `<button class="tab ${currentFilter === key ? "active" : ""}" onclick="setFilter('${key}')">${label}</button>`
  ).join("");
}

function setFilter(key) {
  currentFilter = key;
  renderGrid();
  document.querySelectorAll(".tab").forEach(btn => {
    btn.classList.toggle("active", btn.getAttribute("onclick") === `setFilter('${key}')`);
  });
}

function renderGrid() {
  const list = allJobs.filter(j => {
    if (currentFilter === "all") return true;
    if (currentFilter === "active") return ["analyze", "submit", "sending"].includes(j.stage);
    if (currentFilter === "pending") return ["pending", "published"].includes(j.stage);
    return j.stage === currentFilter;
  });
  const grid = document.getElementById("grid");
  if (!list.length) {
    grid.innerHTML = `<div class="empty">当前分类下暂无任务</div>`;
    return;
  }
  grid.innerHTML = list.map(j => {
    const meta = j.meta || {};
    const title = meta.title || j.name;
    const tags = (meta.tags || []).map(t => `<span class="tag">#${esc(t)}</span>`).join("");
    const desc = meta.description ? `<div class="desc">${esc(meta.description)}</div>` : "";
    const note = j.note ? `<div class="note">${esc(j.note)}</div>` : "";
    let btns = "";
    if (meta.description) {
      btns += `<button onclick="copyText('${esc(j.id)}')">复制文案</button>`;
    }
    if (j.stage === "review") {
      btns += `<button class="primary" onclick="openEdit('${esc(j.id)}')">编辑并放行</button>`;
      btns += `<button onclick="retryJob('${esc(j.id)}', true)">重新豆包识图</button>`;
    }
    if (j.stage === "uncertain") {
      btns += `<button class="warn" onclick="resolveReceipt('${esc(j.id)}')">填入后台回执</button>`;
      btns += `<button onclick="resolveAbsent('${esc(j.id)}')">后台未收到，重发</button>`;
    }
    return `
      <article class="card">
        <div class="thumb">
          <img src="/api/image/${encodeURIComponent(j.id)}" loading="lazy" alt="${esc(title)}" onerror="this.style.display='none'">
          <span class="badge ${esc(j.stage)}">${STAGE_LABELS[j.stage] || esc(j.stage)}</span>
        </div>
        <div class="body">
          <div class="title">${esc(title)}</div>
          <div class="meta-line">
            <span>文件：${esc(j.name)}</span>
            ${meta.category ? `<span>分类：${esc(meta.category)}</span>` : ""}
            ${j.listing_id ? `<span>回执：${esc(j.listing_id.slice(0, 8))}…</span>` : ""}
          </div>
          ${tags ? `<div class="tags">${tags}</div>` : ""}
          ${desc}
          ${note}
          <div class="actions">${btns}</div>
        </div>
      </article>
    `;
  }).join("");
}

function copyText(id) {
  const job = allJobs.find(x => x.id === id);
  if (!job || !job.meta) return;
  const tags = (job.meta.tags || []).map(t => "#" + t).join(" ");
  const text = `${job.meta.title}\n${job.meta.description || ""}\n${tags}`.trim();
  navigator.clipboard.writeText(text).then(() => toast("已复制标题、文案与标签"));
}

function openEdit(id) {
  const job = allJobs.find(x => x.id === id);
  if (!job) return;
  const meta = job.meta || {};
  document.getElementById("edit-id").value = id;
  document.getElementById("edit-title").value = meta.title || job.name.replace(/\\.[^.]+$/, "");
  const sel = document.getElementById("edit-category");
  sel.innerHTML = categories.map(c => `<option value="${esc(c)}" ${meta.category === c ? "selected" : ""}>${esc(c)}</option>`).join("");
  document.getElementById("edit-tags").value = (meta.tags || []).join("，");
  document.getElementById("edit-desc").value = meta.description || "";
  document.getElementById("edit-dialog").showModal();
}

async function submitApprove() {
  const id = document.getElementById("edit-id").value;
  const tagsRaw = document.getElementById("edit-tags").value;
  const tags = tagsRaw.split(/[,，、;；]/).map(s => s.trim()).filter(Boolean);
  try {
    await api(`/api/jobs/${encodeURIComponent(id)}/approve`, {
      method: "POST",
      body: JSON.stringify({
        title: document.getElementById("edit-title").value.trim(),
        category: document.getElementById("edit-category").value,
        tags,
        description: document.getElementById("edit-desc").value.trim()
      })
    });
    document.getElementById("edit-dialog").close();
    toast("已放行，等待投稿进程发送");
    loadJobs();
  } catch (err) {
    toast("放行失败：" + err.message);
  }
}

async function retryJob(id, reanalyze) {
  try {
    await api(`/api/jobs/${encodeURIComponent(id)}/retry`, {
      method: "POST",
      body: JSON.stringify({ reanalyze })
    });
    toast("已重新入队");
    loadJobs();
  } catch (err) {
    toast("重试失败：" + err.message);
  }
}

async function resolveReceipt(id) {
  const receipt = prompt("请粘贴网站后台该作品的 UUID 回执：");
  if (!receipt) return;
  try {
    await api(`/api/jobs/${encodeURIComponent(id)}/resolve`, {
      method: "POST",
      body: JSON.stringify({ receipt: receipt.trim() })
    });
    toast("已补录回执");
    loadJobs();
  } catch (err) {
    toast("操作失败：" + err.message);
  }
}

async function resolveAbsent(id) {
  if (!confirm("请先确认网站后台确实没有收到这张图，确认重新排队发送？")) return;
  try {
    await api(`/api/jobs/${encodeURIComponent(id)}/resolve`, {
      method: "POST",
      body: JSON.stringify({ confirmed_absent: true })
    });
    toast("已重新排队发送");
    loadJobs();
  } catch (err) {
    toast("操作失败：" + err.message);
  }
}

async function openComments() {
  try {
    const data = await api("/api/comments");
    const box = document.getElementById("comments-list");
    if (!data.comments.length) {
      box.innerHTML = `<div class="sub">暂无自动审核记录</div>`;
    } else {
      const label = { approved: "已放行", hidden: "已隐藏", review: "留待人工" };
      box.innerHTML = data.comments.map(c => `
        <div style="border:1px solid var(--line);border-radius:10px;padding:10px 12px;background:#f8fafc">
          <div style="display:flex;justify-content:space-between;gap:8px;font-size:13px;font-weight:600">
            <span>[${esc(c.board)}] ${esc(c.nickname)}：${esc(c.title || "(回复)")}</span>
            <span style="color:${c.action==='approved'?'var(--ok)':c.action==='hidden'?'var(--danger)':'var(--warn)'}">${label[c.action] || esc(c.action)}</span>
          </div>
          <div style="font-size:13px;color:#334155;margin:6px 0;white-space:pre-wrap">${esc(c.body)}</div>
          <div style="font-size:12px;color:var(--muted)">审核理由：${esc(c.reason || "无")}</div>
        </div>
      `).join("");
    }
    document.getElementById("comments-dialog").showModal();
  } catch (err) {
    toast("读取评论记录失败：" + err.message);
  }
}

async function openGlossary() {
  try {
    const data = await api("/api/characters");
    document.getElementById("glossary-text").value = data.raw;
    document.getElementById("glossary-dialog").showModal();
  } catch (err) {
    toast("读取词库失败：" + err.message);
  }
}

async function saveGlossary() {
  try {
    const raw = document.getElementById("glossary-text").value;
    JSON.parse(raw);
    await api("/api/characters", { method: "POST", body: JSON.stringify({ raw }) });
    document.getElementById("glossary-dialog").close();
    toast("角色词库已保存");
  } catch (err) {
    toast("保存失败（请检查 JSON 格式）：" + err.message);
  }
}

loadJobs();
setInterval(loadJobs, 8000);
</script>
</body>
</html>
"""


def make_handler(config_path):
    base_dir = config_path.parent

    def load_cfg():
        return json.loads(config_path.read_text(encoding="utf-8-sig"))

    def open_db(cfg):
        state = base_dir / cfg["state_dir"]
        state.mkdir(parents=True, exist_ok=True)
        return agent.init_db(state / "queue.sqlite3")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def send_json(self, code, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def read_json(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, 2 * 1024 * 1024))
            return json.loads(raw.decode("utf-8")) if raw else {}

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path == "/":
                data = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            if parsed.path == "/api/jobs":
                cfg = load_cfg()
                db = open_db(cfg)
                try:
                    rows = db.execute(
                        "SELECT id,name,mime,stage,meta,tries,note,listing_id,source_path,updated_at FROM jobs ORDER BY rowid DESC"
                    ).fetchall()
                    cd = db.execute("SELECT until FROM cooldown WHERE id=1").fetchone()
                    cooldown_left = max(0.0, (cd["until"] - time.time())) if cd else 0.0
                finally:
                    db.close()
                jobs = []
                counts = {"total": 0, "pending": 0, "review": 0, "uncertain": 0, "active": 0}
                for r in rows:
                    counts["total"] += 1
                    st = r["stage"]
                    if st == "published":
                        counts["pending"] += 1
                    elif st in counts:
                        counts[st] += 1
                    elif st in ("analyze", "submit", "sending"):
                        counts["active"] += 1
                    meta_obj = None
                    if r["meta"]:
                        try:
                            meta_obj = json.loads(r["meta"])
                        except Exception:
                            meta_obj = None
                    jobs.append({
                        "id": r["id"],
                        "name": r["name"],
                        "stage": st,
                        "meta": meta_obj,
                        "tries": r["tries"],
                        "note": r["note"],
                        "listing_id": r["listing_id"],
                        "updated_at": r["updated_at"],
                    })
                self.send_json(200, {
                    "jobs": jobs,
                    "counts": counts,
                    "cooldown_left": cooldown_left,
                    "config": {
                        "vision_mode": agent.get_vision_mode(cfg),
                        "ai_model": cfg.get("ai_model", ""),
                        "categories": cfg.get("categories", []),
                        "quality_check": bool(cfg.get("quality_check")),
                        "publish_interval_seconds": cfg.get("publish_interval_seconds", 0),
                    },
                })
                return

            if parsed.path.startswith("/api/image/"):
                job_id = parsed.path[len("/api/image/"):]
                cfg = load_cfg()
                db = open_db(cfg)
                try:
                    row = db.execute("SELECT data,mime,source_path,name FROM jobs WHERE id=?", (job_id,)).fetchone()
                finally:
                    db.close()
                if not row:
                    self.send_error(404)
                    return
                img_bytes = row["data"]
                mime = row["mime"] or "image/png"
                if not img_bytes:
                    candidates = []
                    if row["source_path"]:
                        candidates.append(Path(row["source_path"]))
                    candidates.append(base_dir / cfg["inbox"] / row["name"])
                    for cand in candidates:
                        if cand.is_file():
                            img_bytes = cand.read_bytes()
                            break
                if not img_bytes:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(img_bytes)))
                self.send_header("Cache-Control", "max-age=60")
                self.end_headers()
                self.wfile.write(img_bytes)
                return

            if parsed.path == "/api/comments":
                cfg = load_cfg()
                db = open_db(cfg)
                try:
                    rows = db.execute(
                        "SELECT id,board,title,nickname,body,decision,action,reason,reviewed_at FROM comment_reviews ORDER BY reviewed_at DESC LIMIT 50"
                    ).fetchall()
                finally:
                    db.close()
                self.send_json(200, {"comments": [dict(r) for r in rows]})
                return

            if parsed.path == "/api/characters":
                cfg = load_cfg()
                gpath = base_dir / (cfg.get("character_glossary") or "characters.json")
                raw = gpath.read_text(encoding="utf-8-sig") if gpath.is_file() else '{"characters": []}\n'
                self.send_json(200, {"raw": raw})
                return

            self.send_error(404)

        def do_POST(self):
            parsed = urlparse(self.path)
            try:
                cfg = load_cfg()
                payload = self.read_json()
                if parsed.path == "/api/characters":
                    raw = payload.get("raw", "")
                    json.loads(raw)
                    gpath = base_dir / (cfg.get("character_glossary") or "characters.json")
                    gpath.write_text(raw, encoding="utf-8")
                    self.send_json(200, {"ok": True})
                    return

                parts = [p for p in parsed.path.split("/") if p]
                if len(parts) == 4 and parts[0] == "api" and parts[1] == "jobs":
                    job_id, action = parts[2], parts[3]
                    db = open_db(cfg)
                    try:
                        with db:
                            if action == "approve":
                                meta = agent.metadata(payload, cfg)
                                res = db.execute(
                                    "UPDATE jobs SET stage='submit',meta=?,tries=0,next_at=0,note='',updated_at=? WHERE id=? AND stage='review'",
                                    (agent.encode(meta), time.time(), job_id),
                                )
                            elif action == "retry":
                                if payload.get("reanalyze"):
                                    res = db.execute(
                                        "UPDATE jobs SET stage='analyze',meta=NULL,tries=0,next_at=0,note='',updated_at=? WHERE id=? AND stage='review'",
                                        (time.time(), job_id),
                                    )
                                else:
                                    res = db.execute(
                                        "UPDATE jobs SET stage=CASE WHEN meta IS NULL THEN 'analyze' ELSE 'submit' END,tries=0,next_at=0,note='',updated_at=? WHERE id=? AND stage='review'",
                                        (time.time(), job_id),
                                    )
                            elif action == "resolve":
                                if payload.get("receipt"):
                                    res = db.execute(
                                        "UPDATE jobs SET stage='pending',listing_id=?,data=NULL,note='',updated_at=? WHERE id=? AND stage IN ('uncertain','sending')",
                                        (agent.receipt_id(payload["receipt"]), time.time(), job_id),
                                    )
                                elif payload.get("confirmed_absent"):
                                    res = db.execute(
                                        "UPDATE jobs SET stage='submit',next_at=0,note='',updated_at=? WHERE id=? AND stage IN ('uncertain','sending')",
                                        (time.time(), job_id),
                                    )
                                else:
                                    raise ValueError("需提供 receipt 或 confirmed_absent")
                            else:
                                self.send_json(404, {"error": "未知操作"})
                                return
                            if res.rowcount != 1:
                                raise ValueError("没有符合操作条件的任务记录")
                    finally:
                        db.close()
                    self.send_json(200, {"ok": True})
                    return
                self.send_json(404, {"error": "接口不存在"})
            except (ValueError, KeyError, sqlite3.Error, json.JSONDecodeError) as err:
                self.send_json(400, {"error": str(err)})

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    config_path = Path(args.config).resolve()
    if not config_path.is_file():
        raise SystemExit(f"未找到配置文件 {config_path.name}，请先将 config.example.json 复制为 config.json 并按需修改")
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(config_path))
    url = f"http://127.0.0.1:{args.port}"
    print(f"本地 Web 控制台已启动：{url}（按 Ctrl+C 退出）", flush=True)
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
