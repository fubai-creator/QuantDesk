"""V3.5/V3.6 multi-conversation backend tests (SQLite schema >= v8).

Everything runs offline against a per-test ``tmp_path`` database. Market/LLM
helpers used by the streaming chat and report paths are stubbed, and the
``AI_CACHE_PATH`` / ``MARKET_CACHE_PATH`` / ``SETTINGS_PATH`` module globals are
redirected so no real project data is read or written.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from quantdesk import db
from quantdesk import service as service_module
from quantdesk.service import QuantService

SHANGHAI = timezone(timedelta(hours=8))


class _AdvancingClock:
    """Deterministic ``iso_now`` replacement: every call advances one second."""

    def __init__(self) -> None:
        self._start = datetime(2026, 12, 27, 9, 0, 0, tzinfo=SHANGHAI)
        self._step = 0

    def __call__(self) -> str:
        value = self._start + timedelta(seconds=self._step)
        self._step += 1
        return value.isoformat(timespec="seconds")


@pytest.fixture()
def env(tmp_path, monkeypatch):
    db_path = tmp_path / "v35_conversations.db"
    monkeypatch.setattr(db, "DB_PATH", db_path)
    # service.py imports these paths by value; keep every read/write in tmp_path.
    monkeypatch.setattr(service_module, "AI_CACHE_PATH", tmp_path / "ai_latest.json")
    monkeypatch.setattr(service_module, "MARKET_CACHE_PATH", tmp_path / "market_cache.json")
    monkeypatch.setattr(service_module, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(
        service_module,
        "llm_status",
        lambda: {"provider": "test", "model": "stub-model", "model_display": "Stub Model", "connected": False},
    )
    clock = _AdvancingClock()
    monkeypatch.setattr(service_module, "iso_now", clock)
    db.init_db()
    return SimpleNamespace(tmp_path=tmp_path, db_path=db_path, ai_cache=tmp_path / "ai_latest.json", clock=clock)


def _service() -> QuantService:
    return QuantService()


def _count_rows(table: str) -> int:
    assert table in {"ai_conversations", "ai_messages"}
    with db.read_conn() as conn:
        return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def _list_ids(svc: QuantService) -> list[str]:
    return [c["id"] for c in svc.list_ai_conversations()]


def _seed_message(
    conversation_id: str,
    role: str,
    content: str,
    *,
    kind: str = "followup",
    meta: dict | None = None,
    created_at: str = "2026-12-27T09:30:00+08:00",
) -> int:
    """Insert one ai_messages row directly through the DB layer."""

    with db.write_conn() as conn:
        cur = conn.execute(
            "INSERT INTO ai_messages(conversation_id,role,content,kind,meta_json,created_at) VALUES (?,?,?,?,?,?)",
            (conversation_id, role, content, kind, json.dumps(meta or {}, ensure_ascii=False), created_at),
        )
        return int(cur.lastrowid)


def _setup_offline_stream(monkeypatch) -> QuantService:
    """Build a service whose market/context reads are offline stubs."""

    svc = QuantService()
    monkeypatch.setattr(svc, "build_market_payload", lambda _settings: {"meta": {"fetched_at": "2026-12-26T18:08:01+08:00"}})
    monkeypatch.setattr(svc, "_market_context_for_ai", lambda _settings: "离线测试事实快照：不读取真实行情。")
    return svc


def _install_fake_llm(monkeypatch, *answers: str) -> list[dict]:
    """Replace ``call_llm_stream`` with a scripted stream and capture its inputs."""

    replies = list(answers)
    assert replies, "at least one fake answer is required"
    calls: list[dict] = []

    def fake_stream(**kwargs):
        index = len(calls)
        calls.append({"system": kwargs["system"], "messages": [dict(m) for m in kwargs["messages"]]})
        answer = replies[min(index, len(replies) - 1)]
        cut = max(1, len(answer) // 2)
        yield {"type": "delta", "text": answer[:cut]}
        if answer[cut:]:
            yield {"type": "delta", "text": answer[cut:]}
        yield {
            "type": "done",
            "text": answer,
            "provider": "dsh_account",
            "model": "stub-model",
            "model_display": "Stub Model",
            "elapsed_seconds": 0.25,
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }

    monkeypatch.setattr(service_module, "call_llm_stream", fake_stream)
    return calls


# ---------------------------------------------------------------------------
# Schema v8 migration / idempotence
# ---------------------------------------------------------------------------


def test_fresh_schema_v8_has_pinned_and_init_db_is_idempotent(env):
    assert db.SCHEMA_VERSION >= 8
    assert db.db_stats()["schema_version"] == db.SCHEMA_VERSION

    def snapshot():
        with db.read_conn() as conn:
            columns = [tuple(r) for r in conn.execute("PRAGMA table_info(ai_conversations)").fetchall()]
            migrations = [tuple(r) for r in conn.execute("SELECT version, applied_at FROM schema_migrations ORDER BY version").fetchall()]
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
        return columns, migrations, tables

    columns, migrations, tables = snapshot()
    by_name = {c[1]: c for c in columns}
    assert "pinned" in by_name
    pinned = by_name["pinned"]
    assert pinned[2].upper() == "INTEGER"
    assert pinned[3] == 1  # NOT NULL
    assert str(pinned[4]) == "0"  # DEFAULT 0
    assert "user_id" in by_name  # V3.6 per-user ownership
    assert [m[0] for m in migrations] == [db.SCHEMA_VERSION]

    # The fixture already initialized once; two more calls must not drift.
    db.init_db()
    db.init_db()
    assert snapshot() == (columns, migrations, tables)
    assert db.db_stats()["schema_version"] == db.SCHEMA_VERSION
    assert _count_rows("ai_conversations") == 0


def test_init_db_migrates_legacy_ai_conversations_and_is_idempotent(tmp_path, monkeypatch):
    legacy_path = tmp_path / "legacy_v7.db"
    conn = sqlite3.connect(str(legacy_path))
    try:
        conn.executescript(
            """
            CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
            INSERT INTO schema_migrations(version,applied_at) VALUES (7,'2026-12-26T09:00:00+08:00');
            CREATE TABLE ai_conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT '今日作战会议',
                model TEXT NOT NULL DEFAULT '',
                model_display TEXT NOT NULL DEFAULT '',
                base_report_id TEXT,
                market_fetched_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE ai_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL REFERENCES ai_conversations(id) ON DELETE CASCADE,
                role TEXT NOT NULL CHECK(role IN ('user','assistant')),
                content TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'followup',
                meta_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            INSERT INTO ai_conversations(id,title,created_at,updated_at)
                VALUES ('conv_legacy','旧对话','2026-12-26T09:00:00+08:00','2026-12-26T09:00:00+08:00');
            INSERT INTO ai_messages(conversation_id,role,content,created_at)
                VALUES ('conv_legacy','user','旧消息','2026-12-26T09:00:00+08:00');
            """
        )
        conn.commit()
    finally:
        conn.close()

    monkeypatch.setattr(db, "DB_PATH", legacy_path)
    db.init_db()

    def snapshot():
        with db.read_conn() as conn:
            columns = [tuple(r) for r in conn.execute("PRAGMA table_info(ai_conversations)").fetchall()]
            migrations = [tuple(r) for r in conn.execute("SELECT version, applied_at FROM schema_migrations ORDER BY version").fetchall()]
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
        return columns, migrations, tables

    columns, migrations, tables = snapshot()
    by_name = {c[1]: c for c in columns}
    assert "pinned" in by_name
    pinned = by_name["pinned"]
    assert pinned[2].upper() == "INTEGER" and pinned[3] == 1 and str(pinned[4]) == "0"
    assert [m[0] for m in migrations] == [7, db.SCHEMA_VERSION]

    with db.read_conn() as conn:
        legacy = conn.execute("SELECT id,title,pinned,user_id FROM ai_conversations WHERE id='conv_legacy'").fetchone()
        assert tuple(legacy) == ("conv_legacy", "旧对话", 0, "")
        assert conn.execute("SELECT content FROM ai_messages WHERE conversation_id='conv_legacy'").fetchone()[0] == "旧消息"

    db.init_db()
    db.init_db()
    assert snapshot() == (columns, migrations, tables)
    with db.read_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM ai_conversations WHERE id='conv_legacy'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM ai_messages WHERE conversation_id='conv_legacy'").fetchone()[0] == 1
    assert db.db_stats()["schema_version"] == db.SCHEMA_VERSION


# ---------------------------------------------------------------------------
# Create / list / messages / preview
# ---------------------------------------------------------------------------


def test_create_ai_conversation_defaults_unique_ids_and_list_position(env):
    svc = _service()
    assert svc.list_ai_conversations() == []

    first = svc.create_ai_conversation()
    first_conv = first["conversation"]
    first_id = first_conv["id"]
    assert isinstance(first_id, str) and first_id
    assert first["messages"] == []
    assert first_conv["title"].startswith("新对话")
    assert first_conv["message_count"] == 0
    # get_ai_conversation() exposes SQLite 0/1 here; list_ai_conversations normalizes to bool.
    assert bool(first_conv["pinned"]) is False
    assert _list_ids(svc) == [first_id]

    second = svc.create_ai_conversation()
    second_conv = second["conversation"]
    second_id = second_conv["id"]
    assert second_id != first_id
    assert second_conv["title"].startswith("新对话")
    assert second_conv["message_count"] == 0
    assert bool(second_conv["pinned"]) is False
    assert second["messages"] == []

    listed = svc.list_ai_conversations()
    assert [c["id"] for c in listed] == [second_id, first_id]
    for item in listed:
        assert item["message_count"] == 0
        assert item["preview"] == ""
        assert item["pinned"] is False

    loaded = svc.get_ai_conversation(first_id)
    assert loaded["conversation"]["id"] == first_id
    assert loaded["conversation"]["message_count"] == 0
    assert loaded["messages"] == []
    assert bool(loaded["conversation"]["pinned"]) is False


def test_direct_messages_update_list_count_and_preview(env):
    svc = _service()
    cid = svc.create_ai_conversation()["conversation"]["id"]
    user_id = _seed_message(cid, "user", "请分析盐田港")
    answer_id = _seed_message(cid, "assistant", "第一行\n第二行   第三行")

    listed = svc.list_ai_conversations()
    assert len(listed) == 1
    item = listed[0]
    assert item["id"] == cid
    assert item["message_count"] == 2
    assert item["preview"] == "第一行 第二行 第三行"

    loaded = svc.get_ai_conversation(cid)
    assert loaded["conversation"]["message_count"] == 2
    assert [(m["id"], m["role"], m["content"], m["kind"]) for m in loaded["messages"]] == [
        (user_id, "user", "请分析盐田港", "followup"),
        (answer_id, "assistant", "第一行\n第二行   第三行", "followup"),
    ]
    assert loaded["messages"][0]["meta"] == {}

    long_text = "长" * 300
    last_id = _seed_message(cid, "assistant", long_text)
    item = svc.list_ai_conversations()[0]
    assert item["message_count"] == 3
    preview = item["preview"]
    assert preview.startswith("长" * 40)
    assert len(preview) < len(long_text)
    assert set(preview.rstrip("…. ")) == {"长"}

    loaded = svc.get_ai_conversation(cid)
    assert loaded["conversation"]["message_count"] == 3
    assert loaded["messages"][-1]["id"] == last_id
    assert loaded["messages"][-1]["content"] == long_text


# ---------------------------------------------------------------------------
# Streaming chat: auto-title, persistence, history, failures
# ---------------------------------------------------------------------------


def test_stream_autotitles_from_first_question_and_persists_messages(env, monkeypatch):
    svc = _setup_offline_stream(monkeypatch)
    answer1 = "第一轮回答：关注量能、均线与止损纪律。"
    answer2 = "第二轮回答：以20日线为观察，不构成投资建议。"
    calls = _install_fake_llm(monkeypatch, answer1, answer2)
    settings = {"capital": 100000.0}

    created = svc.create_ai_conversation()
    cid = created["conversation"]["id"]
    assert created["conversation"]["title"].startswith("新对话")

    question1 = "盐田港今天怎么样？"
    events1 = list(svc.stream_ai_chat(question1, cid, settings))
    assert [e["type"] for e in events1] == ["meta", "delta", "delta", "done"]
    meta = events1[0]
    assert meta["conversation_id"] == cid
    assert isinstance(meta["user_message_id"], int)
    assert meta["market_fetched_at"] == "2026-12-26T18:08:01+08:00"
    assert "".join(e["text"] for e in events1 if e["type"] == "delta") == answer1
    done = events1[-1]
    assert done["conversation_id"] == cid
    assistant = done["assistant_message"]
    assert assistant["role"] == "assistant" and assistant["content"] == answer1 and assistant["kind"] == "followup"
    assert assistant["meta"]["provider"] == "dsh_account"
    assert assistant["meta"]["model"] == "stub-model"
    assert assistant["meta"]["elapsed_seconds"] == 0.25
    assert assistant["meta"]["usage"] == {"input_tokens": 10, "output_tokens": 5}
    assert calls[0]["messages"] == [{"role": "user", "content": question1}]

    loaded = svc.get_ai_conversation(cid)
    assert loaded["conversation"]["title"] == question1
    assert loaded["conversation"]["message_count"] == 2
    assert [(m["role"], m["content"], m["kind"]) for m in loaded["messages"]] == [
        ("user", question1, "followup"),
        ("assistant", answer1, "followup"),
    ]
    assert loaded["messages"][0]["id"] == meta["user_message_id"]
    assert loaded["messages"][1]["id"] == assistant["id"]
    assert loaded["messages"][1]["meta"]["provider"] == "dsh_account"
    listed = next(c for c in svc.list_ai_conversations() if c["id"] == cid)
    assert listed["title"] == question1
    assert listed["message_count"] == 2
    assert listed["preview"] == answer1

    # Second turn: title stays the first question, history carries both prior turns.
    question2 = "那止损位怎么看？"
    events2 = list(svc.stream_ai_chat(question2, cid, settings))
    assert [e["type"] for e in events2] == ["meta", "delta", "delta", "done"]
    assert calls[1]["messages"] == [
        {"role": "user", "content": question1},
        {"role": "assistant", "content": answer1},
        {"role": "user", "content": question2},
    ]
    loaded2 = svc.get_ai_conversation(cid)
    assert loaded2["conversation"]["title"] == question1
    assert loaded2["conversation"]["message_count"] == 4
    assert [m["role"] for m in loaded2["messages"]] == ["user", "assistant", "user", "assistant"]
    assert loaded2["messages"][-1]["content"] == answer2
    listed = next(c for c in svc.list_ai_conversations() if c["id"] == cid)
    assert listed["message_count"] == 4
    assert listed["preview"] == answer2


def test_stream_long_first_question_derives_title_but_keeps_full_message(env, monkeypatch):
    svc = _setup_offline_stream(monkeypatch)
    _install_fake_llm(monkeypatch, "长问题回答")
    question = "请逐条分析盐田港的超大单成本、筹码分布以及今天的量价配合情况，并给出观察位和失效条件。"
    assert len(question) > 32

    created = svc.create_ai_conversation()
    cid = created["conversation"]["id"]
    events = list(svc.stream_ai_chat(question, cid, {"capital": 100000.0}))
    assert events[-1]["type"] == "done"

    loaded = svc.get_ai_conversation(cid)
    title = loaded["conversation"]["title"]
    assert title != created["conversation"]["title"]
    # The current rule is a 32-char prefix plus an ellipsis; accept a full-title
    # policy too, but a shortened title must be an ellipsis-marked question prefix.
    assert title == question or (title.endswith("…") and question.startswith(title[:-1]))
    assert len(title) <= 60
    assert loaded["messages"][0]["content"] == question  # full question is stored, not truncated
    assert loaded["conversation"]["message_count"] == 2


def test_stream_keeps_custom_and_renamed_titles(env, monkeypatch):
    svc = _setup_offline_stream(monkeypatch)
    _install_fake_llm(monkeypatch, "回答一", "回答二")
    custom_title = "盐田港复盘（手动命名）"

    created = svc.create_ai_conversation(title=custom_title)
    cid = created["conversation"]["id"]
    assert created["conversation"]["title"] == custom_title

    events1 = list(svc.stream_ai_chat("第一个问题会改标题吗？", cid, {"capital": 100000.0}))
    assert events1[-1]["type"] == "done"
    loaded = svc.get_ai_conversation(cid)
    assert loaded["conversation"]["title"] == custom_title
    assert loaded["conversation"]["message_count"] == 2

    svc.update_ai_conversation(cid, title="改过的标题")
    events2 = list(svc.stream_ai_chat("第二个问题", cid, {"capital": 100000.0}))
    assert events2[-1]["type"] == "done"
    loaded2 = svc.get_ai_conversation(cid)
    assert loaded2["conversation"]["title"] == "改过的标题"
    assert loaded2["conversation"]["message_count"] == 4


def test_stream_empty_question_errors_without_touching_conversations(env, monkeypatch):
    svc = _setup_offline_stream(monkeypatch)
    called: list[dict] = []

    def forbidden_stream(**kwargs):
        called.append(kwargs)
        yield {"type": "done", "text": "绝不应被调用"}

    monkeypatch.setattr(service_module, "call_llm_stream", forbidden_stream)
    existing = svc.create_ai_conversation()["conversation"]["id"]
    settings = {"capital": 100000.0}

    events = list(svc.stream_ai_chat("   \n\t", existing, settings))
    assert len(events) == 1 and events[0]["type"] == "error" and events[0]["message"]
    assert called == []
    assert _count_rows("ai_conversations") == 1 and _count_rows("ai_messages") == 0
    loaded = svc.get_ai_conversation(existing)
    assert loaded["messages"] == [] and loaded["conversation"]["title"].startswith("新对话")

    events_none = list(svc.stream_ai_chat("", None, settings))
    assert len(events_none) == 1 and events_none[0]["type"] == "error"
    assert called == []
    assert _count_rows("ai_conversations") == 1 and _count_rows("ai_messages") == 0
    assert svc.get_ai_conversation(existing)["conversation"]["message_count"] == 0


def test_stream_error_keeps_user_message_and_partial_assistant_reply(env, monkeypatch):
    svc = _setup_offline_stream(monkeypatch)
    partial = "已收到的部分回复"
    error_text = "离线模拟：模型流中断"

    def broken_stream(**kwargs):
        yield {"type": "delta", "text": partial}
        raise RuntimeError(error_text)

    monkeypatch.setattr(service_module, "call_llm_stream", broken_stream)
    cid = svc.create_ai_conversation()["conversation"]["id"]
    question = "模型中断时也要保留记录吗？"
    events = list(svc.stream_ai_chat(question, cid, {"capital": 100000.0}))
    assert [e["type"] for e in events] == ["meta", "delta", "error"]
    meta, delta, error = events
    assert meta["conversation_id"] == cid
    assert delta["text"] == partial
    assert error["conversation_id"] == cid
    assert error["partial"] == partial
    assert error_text in error["message"]

    loaded = svc.get_ai_conversation(cid)
    assert loaded["conversation"]["title"] == question
    assert loaded["conversation"]["message_count"] == 2
    user_msg, assistant_msg = loaded["messages"]
    assert (user_msg["role"], user_msg["kind"], user_msg["content"]) == ("user", "followup", question)
    assert user_msg["id"] == meta["user_message_id"]
    assert (assistant_msg["role"], assistant_msg["kind"], assistant_msg["content"]) == ("assistant", "followup_error", partial)
    assert error_text in assistant_msg["meta"]["error"]
    assert assistant_msg["meta"]["model_display"] == "Stub Model"
    listed = svc.list_ai_conversations()[0]
    assert listed["message_count"] == 2
    assert listed["preview"] == partial


# ---------------------------------------------------------------------------
# Pin / rename / delete
# ---------------------------------------------------------------------------


def test_pin_orders_first_even_when_other_is_more_recent_and_unpin_restores_order(env):
    svc = _service()
    a = svc.create_ai_conversation()["conversation"]["id"]
    b = svc.create_ai_conversation()["conversation"]["id"]
    c = svc.create_ai_conversation()["conversation"]["id"]
    assert _list_ids(svc) == [c, b, a]

    pinned = svc.update_ai_conversation(a, pinned=True)
    assert pinned["conversation"]["id"] == a
    assert bool(pinned["conversation"]["pinned"]) is True
    with db.read_conn() as conn:
        assert conn.execute("SELECT pinned FROM ai_conversations WHERE id=?", (a,)).fetchone()["pinned"] == 1
    convs = svc.list_ai_conversations()
    assert [x["id"] for x in convs] == [a, c, b]
    by_id = {x["id"]: x for x in convs}
    assert by_id[a]["pinned"] is True
    assert by_id[b]["pinned"] is False and by_id[c]["pinned"] is False
    assert by_id[a]["message_count"] == 0 and by_id[a]["preview"] == ""

    # B becomes more recently updated than pinned A, yet A must stay first.
    svc.update_ai_conversation(b, title="比置顶对话更晚更新")
    convs = svc.list_ai_conversations()
    assert [x["id"] for x in convs] == [a, b, c]
    assert convs[0]["pinned"] is True and convs[0]["id"] == a

    # Cancel the pin: recency ordering resumes and no conversation is pinned.
    unpinned = svc.update_ai_conversation(a, pinned=False)
    assert bool(unpinned["conversation"]["pinned"]) is False
    svc.update_ai_conversation(c, title="取消保留后再更新C")
    convs = svc.list_ai_conversations()
    assert [x["id"] for x in convs] == [c, a, b]
    assert all(x["pinned"] is False for x in convs)
    with db.read_conn() as conn:
        assert conn.execute("SELECT pinned FROM ai_conversations WHERE id=?", (a,)).fetchone()["pinned"] == 0


def test_rename_persists_and_keeps_existing_pin(env):
    svc = _service()
    cid = svc.create_ai_conversation()["conversation"]["id"]
    other_id = svc.create_ai_conversation()["conversation"]["id"]
    new_title = "盐田港复盘记录"

    renamed = svc.update_ai_conversation(cid, title=new_title)
    assert renamed["conversation"]["title"] == new_title
    assert renamed["conversation"]["message_count"] == 0
    assert svc.get_ai_conversation(cid)["conversation"]["title"] == new_title
    listed = {c["id"]: c for c in svc.list_ai_conversations()}
    assert listed[cid]["title"] == new_title
    assert listed[other_id]["title"].startswith("新对话")
    assert all(c["pinned"] is False for c in listed.values())

    svc.update_ai_conversation(other_id, pinned=True)
    both = svc.update_ai_conversation(other_id, title="保留中的对话")
    assert both["conversation"]["title"] == "保留中的对话"
    assert bool(both["conversation"]["pinned"]) is True
    convs = svc.list_ai_conversations()
    assert convs[0]["id"] == other_id and convs[0]["pinned"] is True
    assert convs[1]["id"] == cid and convs[1]["title"] == new_title


def test_update_invalid_id_raises_keyerror_without_mutation(env):
    svc = _service()
    cid = svc.create_ai_conversation()["conversation"]["id"]
    _seed_message(cid, "user", "保持原样")
    before = svc.list_ai_conversations()
    before_loaded = svc.get_ai_conversation(cid)

    with pytest.raises(KeyError, match="conv_missing"):
        svc.update_ai_conversation("conv_missing", title="不存在")
    with pytest.raises(KeyError, match="conv_missing"):
        svc.update_ai_conversation("conv_missing", pinned=True)
    with pytest.raises(KeyError):
        svc.update_ai_conversation("", title="不存在")
    with pytest.raises(KeyError):
        svc.update_ai_conversation("", pinned=False)

    assert svc.list_ai_conversations() == before
    after_loaded = svc.get_ai_conversation(cid)
    assert after_loaded["messages"] == before_loaded["messages"]
    assert after_loaded["conversation"]["title"].startswith("新对话")
    assert bool(after_loaded["conversation"]["pinned"]) is False
    assert _count_rows("ai_conversations") == 1 and _count_rows("ai_messages") == 1
    assert all(c["id"] != "conv_missing" for c in svc.list_ai_conversations())


def test_delete_removes_conversation_and_its_messages_only(env):
    svc = _service()
    a = svc.create_ai_conversation()["conversation"]["id"]
    b = svc.create_ai_conversation()["conversation"]["id"]
    c = svc.create_ai_conversation()["conversation"]["id"]
    _seed_message(a, "user", "A的问题")
    _seed_message(a, "assistant", "A的回答")
    _seed_message(b, "user", "B的问题")
    _seed_message(b, "assistant", "B的回答")
    _seed_message(c, "assistant", "C的唯一消息")
    assert _count_rows("ai_conversations") == 3 and _count_rows("ai_messages") == 5

    result = svc.delete_ai_conversation(a)
    assert result["deleted"] == a
    assert [x["id"] for x in result["conversations"]] == [c, b]
    assert [(x["id"], x["message_count"], x["preview"]) for x in result["conversations"]] == [
        (c, 1, "C的唯一消息"),
        (b, 2, "B的回答"),
    ]
    assert _list_ids(svc) == [c, b]
    assert _count_rows("ai_conversations") == 2 and _count_rows("ai_messages") == 3

    with db.read_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM ai_conversations WHERE id=?", (a,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM ai_messages WHERE conversation_id=?", (a,)).fetchone()[0] == 0
        assert [r["content"] for r in conn.execute("SELECT content FROM ai_messages WHERE conversation_id=? ORDER BY id", (b,)).fetchall()] == ["B的问题", "B的回答"]
        assert [r["content"] for r in conn.execute("SELECT content FROM ai_messages WHERE conversation_id=? ORDER BY id", (c,)).fetchall()] == ["C的唯一消息"]
    with pytest.raises(KeyError):
        svc.get_ai_conversation(a)


def test_delete_nonexistent_raises_keyerror_and_preserves_state(env):
    svc = _service()
    cid = svc.create_ai_conversation()["conversation"]["id"]
    _seed_message(cid, "user", "唯一消息")
    before = svc.list_ai_conversations()
    before_messages = svc.get_ai_conversation(cid)["messages"]

    with pytest.raises(KeyError, match="conv_missing"):
        svc.delete_ai_conversation("conv_missing")
    with pytest.raises(KeyError):
        svc.delete_ai_conversation("")

    assert svc.list_ai_conversations() == before
    assert svc.get_ai_conversation(cid)["messages"] == before_messages
    assert _count_rows("ai_conversations") == 1 and _count_rows("ai_messages") == 1


# ---------------------------------------------------------------------------
# Latest lookup and isolation
# ---------------------------------------------------------------------------


def test_get_conversation_missing_id_raises_without_fallback_and_none_returns_latest(env):
    svc = _service()
    a = svc.create_ai_conversation()["conversation"]["id"]
    b = svc.create_ai_conversation()["conversation"]["id"]
    assert svc.get_ai_conversation(None)["conversation"]["id"] == b
    assert svc.get_ai_conversation(b)["conversation"]["id"] == b

    before_ids = _list_ids(svc)
    assert _count_rows("ai_conversations") == 2
    with pytest.raises(KeyError, match="conv_does_not_exist"):
        svc.get_ai_conversation("conv_does_not_exist")
    # No silent fallback and no auto-created replacement conversation.
    assert _list_ids(svc) == before_ids
    assert _count_rows("ai_conversations") == 2
    assert _count_rows("ai_messages") == 0

    # Pinning A makes it the most recently updated conversation.
    svc.update_ai_conversation(a, pinned=True)
    assert svc.get_ai_conversation(None)["conversation"]["id"] == a
    # None follows updated_at (not the pinned-first list head): a newer C wins.
    c = svc.create_ai_conversation()["conversation"]["id"]
    assert svc.get_ai_conversation(None)["conversation"]["id"] == c
    assert _list_ids(svc) == [a, c, b]


def test_messages_are_isolated_between_conversations(env):
    svc = _service()
    a = svc.create_ai_conversation()["conversation"]["id"]
    b = svc.create_ai_conversation()["conversation"]["id"]
    _seed_message(a, "user", "A-问题-1")
    _seed_message(b, "user", "B-问题-1")
    _seed_message(a, "assistant", "A-回答-1")
    _seed_message(b, "assistant", "B-回答-1")
    _seed_message(a, "user", "A-问题-2")
    _seed_message(b, "assistant", "B-回答-2（最后一条）")

    a_loaded = svc.get_ai_conversation(a)
    b_loaded = svc.get_ai_conversation(b)
    assert [(m["role"], m["content"]) for m in a_loaded["messages"]] == [
        ("user", "A-问题-1"),
        ("assistant", "A-回答-1"),
        ("user", "A-问题-2"),
    ]
    assert [(m["role"], m["content"]) for m in b_loaded["messages"]] == [
        ("user", "B-问题-1"),
        ("assistant", "B-回答-1"),
        ("assistant", "B-回答-2（最后一条）"),
    ]
    assert {m["conversation_id"] for m in a_loaded["messages"]} == {a}
    assert {m["conversation_id"] for m in b_loaded["messages"]} == {b}
    assert all("B-" not in m["content"] for m in a_loaded["messages"])
    assert all("A-" not in m["content"] for m in b_loaded["messages"])
    assert {m["id"] for m in a_loaded["messages"]}.isdisjoint({m["id"] for m in b_loaded["messages"]})
    assert a_loaded["conversation"]["message_count"] == 3 and b_loaded["conversation"]["message_count"] == 3

    listed = {c["id"]: c for c in svc.list_ai_conversations()}
    assert listed[a]["message_count"] == 3 and listed[a]["preview"] == "A-问题-2"
    assert listed[b]["message_count"] == 3 and listed[b]["preview"] == "B-回答-2（最后一条）"


def test_stream_history_is_isolated_per_conversation(env, monkeypatch):
    svc = _setup_offline_stream(monkeypatch)
    calls = _install_fake_llm(monkeypatch, "回答-甲", "回答-乙")
    a = svc.create_ai_conversation()["conversation"]["id"]
    b = svc.create_ai_conversation()["conversation"]["id"]
    _seed_message(a, "user", "只属于A的历史问题")
    _seed_message(a, "assistant", "只属于A的历史回答")
    _seed_message(b, "assistant", "只属于B的历史回答")
    settings = {"capital": 100000.0}

    events_b = list(svc.stream_ai_chat("B的新问题", b, settings))
    assert events_b[-1]["type"] == "done"
    sent_b = calls[0]["messages"]
    assert sent_b == [
        {"role": "assistant", "content": "只属于B的历史回答"},
        {"role": "user", "content": "B的新问题"},
    ]
    assert all("只属于A" not in m["content"] for m in sent_b)
    a_loaded = svc.get_ai_conversation(a)
    assert [m["content"] for m in a_loaded["messages"]] == ["只属于A的历史问题", "只属于A的历史回答"]
    assert a_loaded["conversation"]["title"].startswith("新对话")

    events_a = list(svc.stream_ai_chat("A的新问题", a, settings))
    assert events_a[-1]["type"] == "done"
    sent_a = calls[1]["messages"]
    assert sent_a == [
        {"role": "user", "content": "只属于A的历史问题"},
        {"role": "assistant", "content": "只属于A的历史回答"},
        {"role": "user", "content": "A的新问题"},
    ]
    assert all("只属于B" not in m["content"] for m in sent_a)
    assert all("B的新问题" not in m["content"] for m in sent_a)

    a_loaded = svc.get_ai_conversation(a)
    b_loaded = svc.get_ai_conversation(b)
    assert a_loaded["conversation"]["title"] == "A的新问题"
    assert [m["content"] for m in a_loaded["messages"]] == [
        "只属于A的历史问题",
        "只属于A的历史回答",
        "A的新问题",
        "回答-乙",
    ]
    assert b_loaded["conversation"]["title"] == "B的新问题"
    assert [m["content"] for m in b_loaded["messages"]] == [
        "只属于B的历史回答",
        "B的新问题",
        "回答-甲",
    ]


# ---------------------------------------------------------------------------
# _ensure_conversation fallback and report generation
# ---------------------------------------------------------------------------


def test_get_latest_without_conversations_creates_empty_working_conversation(env):
    svc = _service()
    assert svc.list_ai_conversations() == []

    first = svc.get_ai_conversation(None)
    conv = first["conversation"]
    assert conv["title"] == "今日作战会议"
    assert conv["message_count"] == 0 and first["messages"] == []
    assert bool(conv["pinned"]) is False
    assert first["latest_report"] is None
    assert _list_ids(svc) == [conv["id"]]

    again = svc.get_ai_conversation()
    assert again["conversation"]["id"] == conv["id"]
    assert _list_ids(svc) == [conv["id"]]
    assert _count_rows("ai_conversations") == 1 and _count_rows("ai_messages") == 0


def test_get_latest_without_conversations_seeds_from_cached_report(env):
    report = {
        "id": "ai_cached_report",
        "created_at": "2026-12-26T18:09:30+08:00",
        "market_fetched_at": "2026-12-26T18:08:01+08:00",
        "analysis": "缓存作战报告正文。",
        "provider": "dsh_account",
        "model": "stub-model",
        "model_display": "Stub Model",
        "elapsed_seconds": 1.25,
        "usage": {"input_tokens": 100, "output_tokens": 20},
    }
    env.ai_cache.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    svc = _service()

    data = svc.get_ai_conversation(None)
    conv = data["conversation"]
    assert conv["title"] == "今日作战会议"
    assert conv["base_report_id"] == "ai_cached_report"
    assert conv["model"] == "stub-model" and conv["model_display"] == "Stub Model"
    assert conv["market_fetched_at"] == "2026-12-26T18:08:01+08:00"
    assert conv["message_count"] == 1
    assert bool(conv["pinned"]) is False
    assert [(m["role"], m["kind"], m["content"]) for m in data["messages"]] == [("assistant", "briefing", "缓存作战报告正文。")]
    msg = data["messages"][0]
    assert msg["meta"]["report_id"] == "ai_cached_report"
    assert msg["meta"]["elapsed_seconds"] == 1.25
    assert msg["meta"]["usage"] == {"input_tokens": 100, "output_tokens": 20}
    assert msg["meta"]["provider"] == "dsh_account"
    assert msg["meta"]["model"] == "stub-model"
    assert data["latest_report"]["id"] == "ai_cached_report"

    listed = svc.list_ai_conversations()
    assert len(listed) == 1 and listed[0]["id"] == conv["id"]
    assert listed[0]["message_count"] == 1 and listed[0]["preview"] == "缓存作战报告正文。"
    again = svc.get_ai_conversation(None)
    assert again["conversation"]["id"] == conv["id"]
    assert _count_rows("ai_conversations") == 1 and _count_rows("ai_messages") == 1


def test_analyze_market_saves_each_report_as_new_conversation(env, monkeypatch):
    svc = _setup_offline_stream(monkeypatch)
    existing_id = svc.create_ai_conversation(title="已有追问对话")["conversation"]["id"]
    _seed_message(existing_id, "user", "已有问题")
    _seed_message(existing_id, "assistant", "已有回答")

    answers = iter(["第一份作战报告", "第二份作战报告"])
    llm_calls: list[dict] = []

    def fake_call_llm(**kwargs):
        llm_calls.append(kwargs)
        return {
            "text": next(answers),
            "provider": "dsh_account",
            "model": "stub-model",
            "model_display": "Stub Model",
            "elapsed_seconds": 0.5,
            "usage": {"input_tokens": 10, "output_tokens": 20},
        }

    monkeypatch.setattr(service_module, "call_llm", fake_call_llm)
    settings = {"capital": 100000.0}

    first = svc.analyze_market(settings)
    assert first["analysis"] == "第一份作战报告"
    first_report_id = first["id"]
    listings = svc.list_ai_conversations()
    assert len(listings) == 2
    report_row = next(c for c in listings if c.get("base_report_id") == first_report_id)
    first_conv_id = report_row["id"]
    assert report_row["title"] == "今日作战会议" and report_row["message_count"] == 1
    first_loaded = svc.get_ai_conversation(first_conv_id)
    assert [(m["role"], m["kind"], m["content"]) for m in first_loaded["messages"]] == [("assistant", "briefing", "第一份作战报告")]
    assert first_loaded["messages"][0]["meta"]["report_id"] == first_report_id
    existing_loaded = svc.get_ai_conversation(existing_id)
    assert existing_loaded["conversation"]["title"] == "已有追问对话"
    assert [m["content"] for m in existing_loaded["messages"]] == ["已有问题", "已有回答"]

    second = svc.analyze_market(settings)
    assert second["analysis"] == "第二份作战报告"
    second_report_id = second["id"]
    assert second_report_id != first_report_id
    listings = svc.list_ai_conversations()
    assert len(listings) == 3
    report_rows = {c["base_report_id"]: c for c in listings if c.get("base_report_id")}
    assert set(report_rows) == {first_report_id, second_report_id}
    assert report_rows[first_report_id]["message_count"] == 1
    assert report_rows[second_report_id]["message_count"] == 1
    assert listings[0]["base_report_id"] == second_report_id
    second_loaded = svc.get_ai_conversation(report_rows[second_report_id]["id"])
    assert [m["content"] for m in second_loaded["messages"]] == ["第二份作战报告"]
    assert second_loaded["messages"][0]["kind"] == "briefing"

    # The earlier report and the existing chat were not overwritten.
    assert [m["content"] for m in svc.get_ai_conversation(first_conv_id)["messages"]] == ["第一份作战报告"]
    existing_again = svc.get_ai_conversation(existing_id)
    assert existing_again["conversation"]["title"] == "已有追问对话"
    assert [m["content"] for m in existing_again["messages"]] == ["已有问题", "已有回答"]

    latest = svc.get_ai_conversation(None)
    assert latest["conversation"]["id"] == report_rows[second_report_id]["id"]
    assert latest["latest_report"]["id"] == second_report_id
    assert len(llm_calls) == 2
