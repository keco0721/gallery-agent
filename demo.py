"""离线运行真实的单次扫描入口，只替换 HTTP 传输。"""
import base64
import hashlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import unquote
from urllib.request import Request, urlopen
from uuid import uuid4

import image_agent as agent
import web_panel


class Created(io.BytesIO):
    status = 201


class OkJson(io.BytesIO):
    status = 200


def main():
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jY9sAAAAASUVORK5CYII=")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        cfg = json.loads(Path(__file__).with_name("config.example.json").read_text(encoding="utf-8-sig"))
        cfg.update(site_origin="http://localhost:3000", rights_confirmed=True,
                   ai_model="ep-test-demo", settle_seconds=0.01, poll_seconds=0.01,
                   comment_moderation={"enabled": False, "poll_seconds": 30, "auto_hide_spam": True})
        config = root / "config.json"
        config.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
        (root / ".env").write_text("ARK_API_KEY=test-ark-key\nAGENT_PUBLISH_TOKEN=test-site-token\n", encoding="utf-8")
        (root / "characters.json").write_text(json.dumps({
            "characters": [{"name": "星野凛", "series": "原创OC", "traits": "蓝白披肩", "tags": ["原创OC"]}]
        }, ensure_ascii=False), encoding="utf-8")
        inbox = root / cfg["inbox"]
        inbox.mkdir()
        original = inbox / "测试图.png"
        original.write_bytes(png)
        receipt = str(uuid4())
        submit_calls = []
        doubao_calls = []

        def receive(req, timeout):
            if req.full_url == cfg["ai_endpoint"]:
                doubao_calls.append(req)
                headers = dict((k.lower(), v) for k, v in req.header_items())
                assert headers["authorization"] == "Bearer test-ark-key"
                payload = json.loads(req.data.decode("utf-8"))
                assert payload["model"] == cfg["ai_model"]
                assert "星野凛" in payload["messages"][0]["content"]
                img_url = payload["messages"][1]["content"][0]["image_url"]["url"]
                assert img_url.startswith("data:image/jpeg;base64,")
                reply = {
                    "choices": [{
                        "message": {
                            "content": '```json\n{"title":"星夜少女","category":"角色","description":"星空下的二次元少女。","tags":["星空","长发"],"character":"","series":"","quality_ok":true,"quality_issue":""}\n```'
                        }
                    }]
                }
                return OkJson(json.dumps(reply, ensure_ascii=False).encode("utf-8"))
            submit_calls.append(req.data)
            assert req.method == "POST" and req.full_url == cfg["site_origin"] + "/api/submissions"
            headers = dict((k.lower(), v) for k, v in req.header_items())
            assert headers["origin"] == cfg["site_origin"] and headers["content-type"] == "image/png"
            meta = json.loads(unquote(headers["x-image-meta"]))
            assert meta == dict(title="星夜少女", contributor=cfg["contributor"], category="角色",
                                tags=["角色待确认", "星空", "长发"], description="星空下的二次元少女。",
                                rights=True, filename=original.name)
            assert req.data == png
            return Created(json.dumps({"receipt": receipt}).encode())

        def scan():
            with patch.object(sys, "argv", ["image_agent.py", "once", "--config", str(config)]):
                agent.main()

        def rows():
            db = sqlite3.connect(root / cfg["state_dir"] / "queue.sqlite3")
            try:
                return db.execute("SELECT id,stage,listing_id FROM jobs ORDER BY rowid").fetchall()
            finally:
                db.close()

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ARK_API_KEY", None)
            os.environ.pop("DOUBAO_API_KEY", None)
            os.environ.pop("IMAGE_AI_KEY", None)
            # 验证认出角色但标题漏写角色名时，自动补全角色名到标题
            normalized = agent.normalize_vision_payload({
                "title": "星夜漫步",
                "category": "角色",
                "description": "芙宁娜在星空下漫步。",
                "tags": ["星空", "礼帽"],
                "character": "芙宁娜",
                "series": "原神",
                "quality_ok": True,
                "quality_issue": "",
            }, cfg)
            assert normalized["title"] == "芙宁娜 · 星夜漫步"
            assert normalized["tags"][:2] == ["芙宁娜", "原神"]

            with patch.object(agent, "build_opener") as factory:
                send = factory.return_value.open
                send.side_effect = receive
                scan()
                # 验证投稿成功后自动归档到 已投稿/YYYY-MM/
                assert not original.exists()
                archived_files = list((root / cfg["archive_dir"]).rglob("测试图.png"))
                assert len(archived_files) == 1
                # 放回改名后的同字节图验证去重
                (inbox / "改名.png").write_bytes(png)
                scan()
                assert len(doubao_calls) == 1 and submit_calls == [png]
                assert rows() == [(hashlib.sha256(png).hexdigest(), "pending", receipt)]
                copy_md = (root / cfg["state_dir"] / "配套文案.md").read_text(encoding="utf-8")
                assert "星夜少女" in copy_md and "星空下的二次元少女。" in copy_md

                # 验证 AI 质检拦截：保留 meta 进入 review 并移入 待复核/
                bad_img = inbox / "崩坏图.png"
                bad_img.write_bytes(png + b"bad")
                def qa_reject(req, timeout):
                    if req.full_url == cfg["ai_endpoint"]:
                        reply = {"choices": [{"message": {"content": json.dumps({
                            "title": "崩坏测试", "category": "角色", "description": "测试文案",
                            "tags": ["少女"], "character": "", "series": "",
                            "quality_ok": False, "quality_issue": "手部明显多指"
                        }, ensure_ascii=False)}}]}
                        return OkJson(json.dumps(reply, ensure_ascii=False).encode("utf-8"))
                    return receive(req, timeout)
                send.side_effect = qa_reject
                scan()
                assert not bad_img.exists()
                assert (root / cfg["review_dir"] / "崩坏图.png").is_file()
                bad_id = hashlib.sha256(png + b"bad").hexdigest()
                assert rows()[-1][0] == bad_id and rows()[-1][1] == "review"

                # 验证本地 Web 控制台读取与一键放行
                srv = ThreadingHTTPServer(("127.0.0.1", 0), web_panel.make_handler(config))
                port = srv.server_address[1]
                t = threading.Thread(target=srv.serve_forever, daemon=True)
                t.start()
                try:
                    with urlopen(f"http://127.0.0.1:{port}/api/jobs", timeout=5) as resp:
                        panel_data = json.loads(resp.read().decode("utf-8"))
                    assert panel_data["counts"]["pending"] == 1 and panel_data["counts"]["review"] == 1
                    approve_req = Request(
                        f"http://127.0.0.1:{port}/api/jobs/{bad_id}/approve",
                        json.dumps({"title": "人工修正标题", "category": "角色", "tags": ["人工放行"], "description": "人工文案"}).encode("utf-8"),
                        {"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urlopen(approve_req, timeout=5) as resp:
                        assert json.loads(resp.read().decode("utf-8"))["ok"] is True
                    assert rows()[-1][1] == "submit"
                finally:
                    srv.shutdown()
                    srv.server_close()

                # 验证回执丢失保护与限流冷却
                (inbox / "回执丢失.png").write_bytes(png + b"a")
                def fail_submit(req, timeout):
                    if req.full_url == cfg["ai_endpoint"]:
                        return receive(req, timeout)
                    raise TimeoutError()
                send.side_effect = fail_submit
                scan()
                scan()
                assert rows()[-1][1] == "uncertain"

                (inbox / "限流.png").write_bytes(png + b"b")
                def rate_limit_submit(req, timeout):
                    if req.full_url == cfg["ai_endpoint"]:
                        return receive(req, timeout)
                    raise HTTPError(cfg["site_origin"], 429, "rate", {}, io.BytesIO(b"{}"))
                send.side_effect = rate_limit_submit
                scan()
                scan()
                assert rows()[-1][1] == "submit"

                # 验证 direct 免审直发模式（/api/agent/publish + Bearer Token + description）
                cfg["publish_mode"] = "direct"
                config.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
                db = sqlite3.connect(root / cfg["state_dir"] / "queue.sqlite3")
                db.execute("DELETE FROM cooldown")
                db.commit()
                db.close()
                direct_img = inbox / "直发图.png"
                direct_img.write_bytes(png + b"direct")
                direct_receipt = str(uuid4())
                def direct_receive(req, timeout):
                    if req.full_url == cfg["ai_endpoint"]:
                        return receive(req, timeout)
                    assert req.full_url == cfg["site_origin"] + "/api/agent/publish"
                    headers = dict((k.lower(), v) for k, v in req.header_items())
                    assert headers["authorization"] == "Bearer test-site-token"
                    meta = json.loads(unquote(headers["x-image-meta"]))
                    assert meta["description"] == "星空下的二次元少女。"
                    return Created(json.dumps({"status": "published", "receipt": direct_receipt}).encode())
                send.side_effect = direct_receive
                scan()
                assert rows()[-1] == (hashlib.sha256(png + b"direct").hexdigest(), "published", direct_receipt)

                # 验证评论区豆包自动审核（放行正常夸图、隐藏广告引流、边缘留人工）
                cfg["comment_moderation"] = {"enabled": True, "poll_seconds": 5, "auto_hide_spam": True}
                comment_actions = []
                def comment_receive(req, timeout):
                    if req.full_url == cfg["site_origin"] + "/api/agent/comments?state=pending":
                        return OkJson(json.dumps({"comments": [
                            {"id": "11111111-1111-4111-8111-111111111111", "board": "作品交流", "title": "好喜欢芙宁娜", "nickname": "小晴", "body": "这张画风太治愈了，谢谢分享原图！"},
                            {"id": "22222222-2222-4222-8222-222222222222", "board": "闲聊", "title": "兼职日结", "nickname": "引流号", "body": "加V xxxxx 日赚500"},
                            {"id": "33333333-3333-4333-8333-333333333333", "board": "站务", "title": "提个建议", "nickname": "路人", "body": "不确定这张图有没有授权问题"}
                        ]}, ensure_ascii=False).encode("utf-8"))
                    if req.full_url == cfg["ai_endpoint"]:
                        payload = json.loads(req.data.decode("utf-8"))
                        user_msg = payload["messages"][1]["content"]
                        if "日赚500" in user_msg:
                            verdict = {"decision": "hide", "reason": "垃圾广告引流"}
                        elif "授权问题" in user_msg:
                            verdict = {"decision": "review", "reason": "涉及版权争议需站长确认"}
                        else:
                            verdict = {"decision": "approve", "reason": "友善夸图留言"}
                        return OkJson(json.dumps({"choices": [{"message": {"content": json.dumps(verdict, ensure_ascii=False)}}]}, ensure_ascii=False).encode("utf-8"))
                    if "/api/agent/comments/" in req.full_url:
                        comment_actions.append(req.full_url.split("/api/agent/comments/")[1])
                        return OkJson(b'{"ok":true}')
                    return direct_receive(req, timeout)
                send.side_effect = comment_receive
                db = agent.init_db(root / cfg["state_dir"] / "queue.sqlite3")
                try:
                    agent.process_comments(db, cfg)
                    agent.process_comments(db, cfg)  # 第二次调用应跳过已审记录，不重复操作
                    reviewed = db.execute("SELECT id, action FROM comment_reviews ORDER BY id").fetchall()
                finally:
                    db.close()
                assert comment_actions == [
                    "11111111-1111-4111-8111-111111111111/approve",
                    "22222222-2222-4222-8222-222222222222/hide",
                ]
                assert [(r["id"][0], r["action"]) for r in reviewed] == [("1", "approved"), ("2", "hidden"), ("3", "review")]
        print("通过：词库注入、豆包识图缩图、角色名标题兜底、自动归档、AI 质检拦截、Web 控制台放行、免审直发接口与评论区自动审核。")


if __name__ == "__main__":
    main()
