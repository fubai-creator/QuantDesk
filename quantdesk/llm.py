"""Built-in LLM bridge: local DSH DeepSeek account or any OpenAI-compatible API."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import requests
import yaml

from .config import LLM_CONFIG_PATH
from .market import iso_now

DSH_CREDENTIALS = Path.home() / ".dsh" / ".credentials.yaml"
DSH_ACCOUNT_RECORD = "deepseek-account-platform/default"
DSH_MESSAGES_URL = "https://api.deepseek.com/anthropic/v1/messages"
DSH_MODELS = ["deepseek-flash", "deepseek-v4-pro"]
DEFAULT_CONFIG: dict[str, Any] = {
    "provider": "dsh_account",
    "model": "deepseek-flash",
    "base_url": "",
    "api_key": "",
}


class LLMError(RuntimeError):
    pass


def _read_config() -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if LLM_CONFIG_PATH.exists():
        try:
            cfg.update(json.loads(LLM_CONFIG_PATH.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return cfg


def _write_config(cfg: dict[str, Any]) -> None:
    LLM_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = LLM_CONFIG_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(LLM_CONFIG_PATH)


def _dsh_token() -> str | None:
    path = Path(os.environ.get("QUANTDESK_DSH_CREDENTIALS") or DSH_CREDENTIALS)
    if not path.exists():
        return None
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        record = (data.get("records") or {}).get(DSH_ACCOUNT_RECORD) or {}
        token = (record.get("payload") or {}).get("token")
        return str(token) if token else None
    except Exception:  # noqa: BLE001
        return None


def llm_status() -> dict[str, Any]:
    cfg = _read_config()
    provider = cfg.get("provider", "dsh_account")
    if provider == "dsh_account":
        connected = bool(_dsh_token())
        label = "DeepSeek 账号 · 本机 DSH 登录" if connected else "DeepSeek 账号未登录"
        model = cfg.get("model") or "deepseek-flash"
        if model not in DSH_MODELS:
            model = "deepseek-flash"
        return {
            "provider": provider,
            "provider_label": label,
            "model": model,
            "model_display": {"deepseek-flash": "DeepSeek-V4.1-Flash", "deepseek-v4-pro": "DeepSeek-V4-Pro"}.get(model, model),
            "connected": connected,
            "has_api_key": False,
            "base_url": "",
            "dsh_models": DSH_MODELS,
            "mode": "local_dsh_account",
            "note": "后端读取本机 DSH 已登录的 DeepSeek 账号令牌，仅在本机服务内使用，不发送到浏览器；也可在模型设置改为 OpenAI 兼容 API。",
        }
    # openai_compatible
    key = str(cfg.get("api_key") or "")
    env_key = os.environ.get("OPENAI_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""
    key_present = bool(key or env_key)
    return {
        "provider": "openai_compatible",
        "provider_label": "OpenAI 兼容 API",
        "model": cfg.get("model") or "",
        "model_display": cfg.get("model") or "",
        "connected": bool(cfg.get("base_url") and (cfg.get("model") or "") and key_present),
        "has_api_key": key_present,
        "base_url": cfg.get("base_url") or "",
        "dsh_models": DSH_MODELS,
        "mode": "openai_compatible",
        "note": "在设置中填写 Base URL、API Key 和模型名，即可使用 OpenAI、DeepSeek API、Moonshot、通义或本地 Ollama 的 OpenAI 兼容接口。密钥只保存在本机 data/quant/llm_config.json，不会回传浏览器。",
    }


def update_llm_config(payload: dict[str, Any]) -> dict[str, Any]:
    current = _read_config()
    provider = payload.get("provider", current.get("provider", "dsh_account"))
    if provider not in {"dsh_account", "openai_compatible"}:
        raise ValueError("不支持的模型提供方")
    cfg = {"provider": provider}
    if provider == "dsh_account":
        model = str(payload.get("model") or "deepseek-flash").strip()
        if model not in DSH_MODELS:
            raise ValueError("DeepSeek 账号仅支持当前本机可用的模型：" + "、".join(DSH_MODELS))
        cfg.update({"model": model, "base_url": "", "api_key": ""})
    else:
        base_url = str(payload.get("base_url") or "").strip().rstrip("/")
        model = str(payload.get("model") or "").strip()
        if not base_url.startswith(("http://", "https://")):
            raise ValueError("Base URL 必须以 http:// 或 https:// 开头")
        if not model:
            raise ValueError("请填写 API 模型名，例如 gpt-5、deepseek-flash 或 qwen3:8b")
        if "api_key" in payload:
            api_key = str(payload.get("api_key") or "").strip()
        else:
            api_key = str(current.get("api_key") or "") if current.get("provider") == "openai_compatible" else ""
        cfg.update({"model": model, "base_url": base_url, "api_key": api_key})
    _write_config(cfg)
    return llm_status()


def _extract_openai_text(payload: dict[str, Any]) -> str:
    choices = payload.get("choices") or []
    if not choices:
        return ""
    content = (choices[0].get("message") or {}).get("content", "")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return "\n".join(str(x.get("text") or "") for x in content if isinstance(x, dict)).strip()
    return ""


def call_llm(
    *,
    system: str,
    user: str,
    max_tokens: int = 2800,
    temperature: float = 0.25,
    timeout: int = 120,
) -> dict[str, Any]:
    """Call the configured model. Only final answer text is returned to callers."""

    cfg = _read_config()
    provider = cfg.get("provider", "dsh_account")
    started = time.time()
    if provider == "dsh_account":
        token = _dsh_token()
        if not token:
            raise LLMError("本机 DSH DeepSeek 账号未登录或令牌不存在。可在模型设置改用 OpenAI 兼容 API，或重新登录 DSH。")
        model = cfg.get("model") or "deepseek-flash"
        if model not in DSH_MODELS:
            model = "deepseek-flash"
        headers = {
            "x-dsh-auth-token": token,
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
            "x-client-platform": "dsh-desktop",
            "x-client-version": "0.3.0-rc.5",
            "User-Agent": "QuantDesk/2.0 local research terminal",
        }
        body: dict[str, Any] = {
            "model": model,
            "max_tokens": int(max_tokens),
            "system": system,
            "messages": [{"role": "user", "content": user}],
            # The account model defaults to a long hidden thinking budget. For a
            # terminal briefing we want the complete structured final answer,
            # not an answer cut off at max_tokens while still thinking.
            "thinking": {"type": "disabled"},
        }
        try:
            resp = requests.post(DSH_MESSAGES_URL, headers=headers, json=body, timeout=timeout)
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"模型网络调用失败：{type(exc).__name__}: {str(exc)[:180]}") from exc
        if resp.status_code != 200:
            raise LLMError(f"DeepSeek 账号模型返回 HTTP {resp.status_code}：{resp.text[:220]}")
        try:
            payload = resp.json()
        except ValueError as exc:
            raise LLMError("DeepSeek 账号模型返回了非 JSON 响应") from exc
        blocks = payload.get("content") or []
        text = "\n".join(str(x.get("text") or "") for x in blocks if isinstance(x, dict) and x.get("type") == "text").strip()
        if not text:
            raise LLMError("模型没有返回最终文本（可能达到输出上限或被安全策略拦截）")
        usage = payload.get("usage") or {}
        return {
            "text": text,
            "provider": "dsh_account",
            "model": model,
            "model_display": {"deepseek-flash": "DeepSeek-V4.1-Flash", "deepseek-v4-pro": "DeepSeek-V4-Pro"}.get(model, model),
            "elapsed_seconds": round(time.time() - started, 2),
            "usage": {
                "input_tokens": usage.get("input_tokens"),
                "output_tokens": usage.get("output_tokens"),
            },
            "source_note": "DeepSeek account via DSH login",
        }

    if provider == "openai_compatible":
        base_url = str(cfg.get("base_url") or "").rstrip("/")
        model = str(cfg.get("model") or "")
        key = str(cfg.get("api_key") or os.environ.get("OPENAI_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or "")
        if not base_url or not model or not key:
            raise LLMError("OpenAI 兼容 API 尚未配置完整：请填写 Base URL、模型名和 API Key。")
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": temperature,
        }
        if model.lower().startswith(("gpt-5", "o1", "o3", "o4")):
            body["max_completion_tokens"] = int(max_tokens)
        else:
            body["max_tokens"] = int(max_tokens)
        try:
            resp = requests.post(
                base_url + "/chat/completions",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json=body,
                timeout=timeout,
            )
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"API 网络调用失败：{type(exc).__name__}: {str(exc)[:180]}") from exc
        if resp.status_code != 200:
            detail = resp.text[:240].replace(key, "***") if key else resp.text[:240]
            raise LLMError(f"OpenAI 兼容 API 返回 HTTP {resp.status_code}：{detail}")
        try:
            payload = resp.json()
        except ValueError as exc:
            raise LLMError("OpenAI 兼容 API 返回了非 JSON 响应") from exc
        text = _extract_openai_text(payload)
        if not text:
            raise LLMError("API 没有返回可用的最终文本")
        usage = payload.get("usage") or {}
        return {
            "text": text,
            "provider": provider,
            "model": model,
            "model_display": model,
            "elapsed_seconds": round(time.time() - started, 2),
            "usage": {"input_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens")},
            "source_note": "OpenAI-compatible API",
        }
    raise LLMError("未知模型提供方")


def call_llm_stream(
    *,
    system: str,
    messages: list[dict[str, str]],
    max_tokens: int = 1600,
    temperature: float = 0.3,
    timeout: int = 120,
):
    """Yield incremental text deltas and a final usage object for real-time AI chat.

    Supports the local DSH DeepSeek account (Anthropic-style SSE) and any
    OpenAI-compatible endpoint with stream=True. Thinking is disabled for the
    account path so every text delta is user-visible final answer.
    """

    cfg = _read_config()
    provider = cfg.get("provider", "dsh_account")
    started = time.time()
    full = ""
    if provider == "dsh_account":
        token = _dsh_token()
        if not token:
            raise LLMError("本机 DSH DeepSeek 账号未登录或令牌不存在。可在模型设置改用 OpenAI 兼容 API，或重新登录 DSH。")
        model = cfg.get("model") or "deepseek-flash"
        if model not in DSH_MODELS:
            model = "deepseek-flash"
        headers = {
            "x-dsh-auth-token": token, "Content-Type": "application/json", "anthropic-version": "2023-06-01",
            "x-client-platform": "dsh-desktop", "x-client-version": "0.3.0-rc.5", "User-Agent": "QuantDesk/3.0 local research terminal", "Accept": "text/event-stream",
        }
        body = {"model": model, "max_tokens": int(max_tokens), "system": system, "messages": messages, "stream": True, "thinking": {"type": "disabled"}, "temperature": temperature}
        try:
            resp = requests.post(DSH_MESSAGES_URL, headers=headers, json=body, timeout=timeout, stream=True)
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"模型网络调用失败：{type(exc).__name__}: {str(exc)[:180]}") from exc
        if resp.status_code != 200:
            detail = resp.text[:240]
            raise LLMError(f"DeepSeek 账号模型返回 HTTP {resp.status_code}：{detail}")
        usage: dict[str, Any] = {"input_tokens": None, "output_tokens": None}
        try:
            for raw in resp.iter_lines(decode_unicode=True):
                if not raw:
                    continue
                line = raw.strip()
                if not line.startswith("data:"):
                    continue
                try:
                    event = json.loads(line[5:].strip())
                except ValueError:
                    continue
                et = event.get("type")
                if et == "message_start":
                    usage["input_tokens"] = ((event.get("message") or {}).get("usage") or {}).get("input_tokens", usage["input_tokens"])
                elif et == "content_block_delta":
                    delta = event.get("delta") or {}
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        full += str(delta["text"])
                        yield {"type": "delta", "text": str(delta["text"])}
                elif et == "message_delta":
                    u = event.get("usage") or {}
                    if u.get("output_tokens") is not None:
                        usage["output_tokens"] = u.get("output_tokens")
                elif et == "error":
                    raise LLMError("DeepSeek 流式输出错误：" + str((event.get("error") or {}).get("message") or event)[:200])
        finally:
            resp.close()
        if not full.strip():
            raise LLMError("模型没有返回最终文本（可能达到输出上限或被安全策略拦截）")
        yield {"type": "done", "text": full.strip(), "provider": provider, "model": model, "model_display": {"deepseek-flash": "DeepSeek-V4.1-Flash", "deepseek-v4-pro": "DeepSeek-V4-Pro"}.get(model, model), "elapsed_seconds": round(time.time() - started, 2), "usage": usage}
        return

    if provider == "openai_compatible":
        base_url = str(cfg.get("base_url") or "").rstrip("/")
        model = str(cfg.get("model") or "")
        key = str(cfg.get("api_key") or os.environ.get("OPENAI_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or "")
        if not base_url or not model or not key:
            raise LLMError("OpenAI 兼容 API 尚未配置完整：请填写 Base URL、模型名和 API Key。")
        body = {"model": model, "messages": [{"role": "system", "content": system}, *messages], "temperature": temperature, "stream": True}
        if model.lower().startswith(("gpt-5", "o1", "o3", "o4")):
            body["max_completion_tokens"] = int(max_tokens)
        else:
            body["max_tokens"] = int(max_tokens)
        try:
            resp = requests.post(base_url + "/chat/completions", headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "Accept": "text/event-stream"}, json=body, timeout=timeout, stream=True)
        except Exception as exc:  # noqa: BLE001
            raise LLMError(f"API 网络调用失败：{type(exc).__name__}: {str(exc)[:180]}") from exc
        if resp.status_code != 200:
            detail = resp.text[:240].replace(key, "***") if key else resp.text[:240]
            raise LLMError(f"OpenAI 兼容 API 返回 HTTP {resp.status_code}：{detail}")
        usage = {"input_tokens": None, "output_tokens": None}
        try:
            for raw in resp.iter_lines(decode_unicode=True):
                if not raw:
                    continue
                line = raw.strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    event = json.loads(data)
                except ValueError:
                    continue
                if event.get("usage"):
                    usage = {"input_tokens": event["usage"].get("prompt_tokens"), "output_tokens": event["usage"].get("completion_tokens")}
                choices = event.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                text = delta.get("content")
                if isinstance(text, str) and text:
                    full += text
                    yield {"type": "delta", "text": text}
        finally:
            resp.close()
        if not full.strip():
            raise LLMError("API 没有返回可用的最终文本")
        yield {"type": "done", "text": full.strip(), "provider": provider, "model": model, "model_display": model, "elapsed_seconds": round(time.time() - started, 2), "usage": usage}
        return
    raise LLMError("未知模型提供方")
