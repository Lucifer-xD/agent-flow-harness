"""Known providers, static model lists and model-id heuristics.

``KNOWN`` is what the Models tab offers as one-click providers. ``STATIC_MODELS`` covers
providers whose ``/models`` endpoint is missing or too poor to drive the UI (no context sizes,
no reasoning flag). The heuristics here are only fallbacks for ids we have never seen.
"""

from __future__ import annotations

import os
import re

import httpx

from afh.engine.types import ModelInfo, Provider, ProviderConfig

# ---- one-click providers -------------------------------------------------------------------
# id, display name, wire protocol, base URL, env vars that may hold the key, docs link, adapter knobs.
# ``needs_key`` False = local servers that accept any/no key.

# Said wherever free hosted models are offered: nobody pays, so the companies behind them may keep what is sent.
FREE_NOTICE = ("Free models, no account and no key. The companies that run them may log what you send and train on it, "
               "so keep private things out. About 200 requests an hour, and the list changes as models come and go.")

KNOWN: dict[str, dict] = {
    "openai": {
        "name": "OpenAI", "kind": "openai", "base_url": "https://api.openai.com/v1",
        "env": ["OPENAI_API_KEY"], "docs": "https://platform.openai.com/docs/api-reference/chat",
        # New OpenAI models reject ``max_tokens``; effort values are OpenAI's own words.
        "extra": {"max_tokens_param": "max_completion_tokens", "effort_map": {"max": "high"}},
    },
    "anthropic": {
        "name": "Anthropic", "kind": "anthropic", "base_url": "https://api.anthropic.com",
        "env": ["ANTHROPIC_API_KEY"], "docs": "https://docs.anthropic.com/en/api/messages", "extra": {},
    },
    "gemini": {
        "name": "Google Gemini", "kind": "gemini", "base_url": "https://generativelanguage.googleapis.com",
        "env": ["GEMINI_API_KEY", "GOOGLE_API_KEY"], "docs": "https://ai.google.dev/api/generate-content", "extra": {},
    },
    "kimi": {
        "name": "Kimi (kimi.ai coding plan)", "kind": "openai", "base_url": "https://api.kimi.ai/coding/v1",
        "env": ["KIMI_API_KEY"], "docs": "https://platform.kimi.ai/docs",
        # Kimi thinking models want their reasoning echoed back on tool-call turns.
        "extra": {"echo_reasoning": True}, "fetch_models": False,
    },
    "moonshot": {
        "name": "Moonshot AI", "kind": "openai", "base_url": "https://api.moonshot.ai/v1",
        "env": ["MOONSHOT_API_KEY"], "docs": "https://platform.moonshot.ai/docs", "extra": {"echo_reasoning": True},
    },
    "zai": {
        "name": "Z.AI", "kind": "openai", "base_url": "https://api.z.ai/api/paas/v4",
        "env": ["ZAI_API_KEY", "ZHIPU_API_KEY"], "docs": "https://docs.z.ai/api-reference", "extra": {"thinking": "zai"},
    },
    "zai-coding": {
        "name": "Z.AI (coding plan)", "kind": "openai", "base_url": "https://api.z.ai/api/coding/paas/v4",
        "env": ["ZAI_API_KEY", "ZHIPU_API_KEY"], "docs": "https://docs.z.ai/devpack/overview",
        "extra": {"thinking": "zai"}, "fetch_models": False,
    },
    "deepseek": {
        "name": "DeepSeek", "kind": "openai", "base_url": "https://api.deepseek.com/v1",
        "env": ["DEEPSEEK_API_KEY"], "docs": "https://api-docs.deepseek.com", "extra": {},
    },
    # Qwen is served by Alibaba Cloud Model Studio (DashScope). models.dev lists it as "Alibaba"; people look
    # for "Qwen", so it is offered under that name (the Alibaba entries stay for anyone who already added one).
    "qwen": {
        "name": "Qwen", "kind": "openai", "base_url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        "env": ["DASHSCOPE_API_KEY"], "docs": "https://www.alibabacloud.com/help/en/model-studio/models", "extra": {},
        "hint": "Use an API key from Alibaba Cloud Model Studio, international region. A key made in the China region belongs to Qwen (China).",
    },
    "qwen-cn": {
        "name": "Qwen (China)", "kind": "openai", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "env": ["DASHSCOPE_API_KEY"], "docs": "https://help.aliyun.com/zh/model-studio/models", "extra": {},
        "hint": "Use an API key from Alibaba Cloud Model Studio (Bailian), China region.",
    },
    "qwen-coding": {
        "name": "Qwen Coding Plan", "kind": "openai", "base_url": "https://coding-intl.dashscope.aliyuncs.com/v1",
        "env": ["ALIBABA_CODING_PLAN_API_KEY"], "docs": "https://www.alibabacloud.com/help/en/model-studio/coding-plan", "extra": {},
        "hint": "Use the key of your Alibaba Cloud Coding Plan subscription.",
    },
    "groq": {
        "name": "Groq", "kind": "openai", "base_url": "https://api.groq.com/openai/v1",
        "env": ["GROQ_API_KEY"], "docs": "https://console.groq.com/docs/api-reference", "extra": {},
    },
    "openrouter": {
        "name": "OpenRouter", "kind": "openai", "base_url": "https://openrouter.ai/api/v1",
        "env": ["OPENROUTER_API_KEY"], "docs": "https://openrouter.ai/docs/api-reference/overview",
        "headers": {"X-Title": "Agent Flow Harness"},
        "extra": {"effort_style": "openrouter"},  # ``{"reasoning": {"effort": ...}}``
        "login": "openrouter",  # sign in with the browser, or paste a key
    },
    # Kilo's gateway answers for its free models without an account or a key (its docs: "unauthenticated access for
    # free models only", 200 requests an hour per address). AFH calls it as itself. Without a key only the models the
    # gateway marks free are listed; a Kilo key opens the rest.
    "kilo": {
        "name": "Kilo Gateway", "kind": "openai", "base_url": "https://ai-gateway.kilo.ai/api/v1",
        "env": ["KILO_API_KEY"], "docs": "https://kilo.ai/docs/gateway", "needs_key": False,
        "headers": {"user-agent": "AFH (+https://agentflowharness.com)", "X-Title": "Agent Flow Harness"},
        "extra": {"effort_style": "openrouter", "rows": "openrouter", "free_without_key": True},
        "free": True,
        "hint": "Free models work with no key. Paste a Kilo key only if you want its paid models too.",
        "notice": FREE_NOTICE,
    },
    # Sign-in only (engine/auth.py): a subscription pays, there is no API key to paste.
    # OpenAI's own way for open-source agents to use a ChatGPT plan ("Sign in with ChatGPT", token sharing): AFH
    # registers under its own name, the user approves it on OpenAI's page and can cap it per app.
    "chatgpt-plan": {
        "name": "ChatGPT plan (official sign-in)", "kind": "responses", "base_url": "https://api.openai.com/v1",
        "env": [], "docs": "https://help.openai.com/en/articles/20001542-using-your-chatgpt-plan-in-other-apps-and-sites",
        "extra": {}, "login": "chatgpt-plan", "login_only": True, "needs_key": False,
    },
    "chatgpt": {
        "name": "ChatGPT (Plus / Pro / Team)", "kind": "responses", "base_url": "https://chatgpt.com/backend-api/codex",
        "env": [], "docs": "https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan",
        "extra": {}, "login": "chatgpt", "login_only": True, "needs_key": False,
    },
    "chatgpt-chat": {
        "name": "ChatGPT (chat)", "kind": "chatgpt-web", "base_url": "https://chatgpt.com",
        "env": [], "docs": "https://help.openai.com/en/articles/11369540-using-codex-with-your-chatgpt-plan",
        "extra": {}, "login": "chatgpt-web", "login_only": True, "needs_key": False,
    },
    "gemini-chat": {
        "name": "Gemini (web)", "kind": "gemini-web", "base_url": "https://gemini.google.com",
        "env": [], "docs": "https://gemini.google.com",
        "extra": {}, "login": "gemini-web", "login_only": True, "needs_key": False,
    },
    "muse-chat": {
        "name": "Muse (web)", "kind": "muse-web", "base_url": "https://muse.ai",
        "env": [], "docs": "https://muse.ai",
        "extra": {}, "login": "muse-web", "login_only": True, "needs_key": False,
    },
    # Your Claude plan through the official Claude Code program on this computer (engine/claudecode.py): AFH runs
    # the user's own unmodified `claude`, signed in by the user in Claude Code's own window. No key, no token in AFH.
    "claude-code": {
        "name": "Claude subscription", "kind": "claude-code", "base_url": "",
        "env": [], "docs": "https://code.claude.com/docs/en/legal-and-compliance",
        "extra": {}, "login": "claude-code", "login_only": True, "needs_key": False, "fetch_models": True,
    },
    # Your Google AI plan through the official Antigravity app on this computer (engine/agapp.py): AFH talks to the
    # user's own Antigravity, signed in by the user in Antigravity's own window. No key, no token in AFH.
    "antigravity-app": {
        "name": "Antigravity app", "kind": "antigravity-app", "base_url": "",
        "env": [], "docs": "https://antigravity.google",
        "extra": {}, "login": "antigravity-app", "login_only": True, "needs_key": False, "fetch_models": True,
    },
    "github-copilot": {
        "name": "GitHub Copilot", "kind": "openai", "base_url": "https://api.githubcopilot.com",
        "env": [], "docs": "https://docs.github.com/en/copilot", "extra": {"max_tokens_param": "max_tokens"},
        "login": "copilot", "login_only": True, "needs_key": False,
    },
    "antigravity": {
        "name": "Google Antigravity", "kind": "antigravity", "base_url": "https://daily-cloudcode-pa.googleapis.com",
        "env": [], "docs": "https://antigravity.google", "extra": {"effort_ids": {"gemini-3.1-pro": ["low", "high"]}},
        "login": "antigravity", "login_only": True, "needs_key": False,
    },
    "mistral": {
        "name": "Mistral", "kind": "openai", "base_url": "https://api.mistral.ai/v1",
        "env": ["MISTRAL_API_KEY"], "docs": "https://docs.mistral.ai/api", "extra": {},
    },
    "xai": {
        "name": "xAI (Grok)", "kind": "openai", "base_url": "https://api.x.ai/v1",
        "env": ["XAI_API_KEY"], "docs": "https://docs.x.ai/docs/api-reference", "extra": {},
        "login": "xai",  # sign in with a SuperGrok / X Premium+ plan, or paste a key
    },
    "together": {
        "name": "Together AI", "kind": "openai", "base_url": "https://api.together.xyz/v1",
        "env": ["TOGETHER_API_KEY"], "docs": "https://docs.together.ai/reference/chat-completions-1", "extra": {},
    },
    "fireworks": {
        "name": "Fireworks AI", "kind": "openai", "base_url": "https://api.fireworks.ai/inference/v1",
        "env": ["FIREWORKS_API_KEY"], "docs": "https://docs.fireworks.ai/api-reference/post-chatcompletions", "extra": {},
    },
    "cerebras": {
        "name": "Cerebras", "kind": "openai", "base_url": "https://api.cerebras.ai/v1",
        "env": ["CEREBRAS_API_KEY"], "docs": "https://inference-docs.cerebras.ai/api-reference/chat-completions", "extra": {},
    },
    "perplexity": {
        "name": "Perplexity", "kind": "openai", "base_url": "https://api.perplexity.ai",
        "env": ["PERPLEXITY_API_KEY"], "docs": "https://docs.perplexity.ai/api-reference/chat-completions", "extra": {},
    },
    "ollama": {
        "name": "Ollama (local)", "kind": "openai", "base_url": "http://localhost:11434/v1",
        "env": [], "docs": "https://github.com/ollama/ollama/blob/main/docs/openai.md", "extra": {}, "needs_key": False,
    },
    "lmstudio": {
        "name": "LM Studio (local)", "kind": "openai", "base_url": "http://localhost:1234/v1",
        "env": [], "docs": "https://lmstudio.ai/docs/app/api/endpoints/openai", "extra": {}, "needs_key": False,
    },
    "vllm": {
        "name": "vLLM (local)", "kind": "openai", "base_url": "http://localhost:8000/v1",
        "env": [], "docs": "https://docs.vllm.ai/en/latest/serving/openai_compatible_server.html", "extra": {},
        "needs_key": False, "custom_url": True,
    },
}

# ---- every other provider, generated from models.dev ---------------------------------------
# models.dev lists ~230 providers with their endpoint and models. Those that speak a protocol AFH
# has an adapter for become catalog entries too; KNOWN's hand-tuned entries win on a clash.

# models.dev ids that are the same service as a KNOWN entry.
DEV_ALIASES: dict[str, str] = {
    "google": "gemini", "togetherai": "together", "fireworks-ai": "fireworks", "moonshotai": "moonshot",
    "zai-coding-plan": "zai-coding", "kimi-code-plan-global": "kimi", "lmstudio": "lmstudio", "ollama": "ollama",
}

# models.dev entries that a KNOWN entry now presents under a better-known name. They stay in the catalog, so a
# provider someone already added from them keeps working, but the list of providers to add leaves them out.
DEV_SHADOWED: dict[str, str] = {"alibaba": "qwen", "alibaba-cn": "qwen-cn", "alibaba-coding-plan": "qwen-coding"}

# Endpoints for providers models.dev lists by SDK package only (no "api" URL).
DEV_URLS: dict[str, str] = {
    "cohere": "https://api.cohere.ai/compatibility/v1", "deepinfra": "https://api.deepinfra.com/v1/openai",
    "venice": "https://api.venice.ai/api/v1", "aihubmix": "https://aihubmix.com/v1", "vercel": "https://ai-gateway.vercel.sh/v1",
}

# Endpoints that need account details: each ${VAR} becomes a field in the setup form.
DEV_TEMPLATES: dict[str, dict] = {
    "azure": {"url": "https://${AZURE_RESOURCE_NAME}.openai.azure.com/openai/v1", "key_env": ["AZURE_API_KEY"],
              "extra": {"auth_header": "api-key", "auth_prefix": ""}, "hint": "Model ids are your deployment names."},
    "azure-cognitive-services": {"url": "https://${AZURE_COGNITIVE_SERVICES_RESOURCE_NAME}.cognitiveservices.azure.com/openai/v1",
                                 "key_env": ["AZURE_COGNITIVE_SERVICES_API_KEY"], "extra": {"auth_header": "api-key", "auth_prefix": ""}},
    "amazon-bedrock": {"url": "https://bedrock-runtime.${AWS_REGION}.amazonaws.com/openai/v1", "key_env": ["AWS_BEARER_TOKEN_BEDROCK"],
                       "defaults": {"AWS_REGION": "us-east-1"}, "hint": "Use a Bedrock API key (bearer token)."},
    "cloudflare-ai-gateway": {"url": "https://gateway.ai.cloudflare.com/v1/${CLOUDFLARE_ACCOUNT_ID}/${CLOUDFLARE_GATEWAY_ID}/compat",
                              "key_env": ["CLOUDFLARE_API_TOKEN"], "extra": {"auth_header": "cf-aig-authorization"}},
}

# models.dev providers with a sign-in (engine/auth.py) on top of the API key.
DEV_LOGINS: dict[str, str] = {
    "poe": "poe", "digitalocean": "digitalocean", "minimax-coding-plan": "minimax", "minimax-cn-coding-plan": "minimax-cn",
}

# Providers that need an SDK, a cloud credential file or a protocol AFH does not speak.
DEV_UNSUPPORTED = {"qvac", "salad-cloud", "gitlab", "watsonx", "sap-ai-core", "google-vertex", "google-vertex-anthropic", "merge-gateway", "github-copilot"}

_KIND_BY_NPM = {"@ai-sdk/anthropic": "anthropic", "@ai-sdk/google": "gemini"}
_VAR = re.compile(r"\$\{([A-Z0-9_]+)\}")
_PARAM_LABELS = {"ID": "ID", "URL": "URL", "AWS": "AWS", "AI": "AI", "PAT": "PAT"}
_entries_cache: tuple[int, dict[str, dict]] | None = None


def param_label(var: str, provider_id: str) -> str:
    """``CLOUDFLARE_ACCOUNT_ID`` for cloudflare-workers-ai → ``Account ID``."""
    drop = set(provider_id.upper().split("-"))
    words = var.split("_")
    while len(words) > 1 and words[0] in drop:
        words = words[1:]
    return " ".join(_PARAM_LABELS.get(w, w.capitalize()) for w in words)


def _generated(dev_id: str, p: dict) -> dict | None:
    if dev_id in DEV_UNSUPPORTED or dev_id in KNOWN or dev_id in DEV_ALIASES:
        return None
    tpl = DEV_TEMPLATES.get(dev_id, {})
    url = tpl.get("url") or p.get("api") or DEV_URLS.get(dev_id)
    if not url:
        return None
    npm = p.get("npm") or ""
    kind = _KIND_BY_NPM.get(npm, "openai")
    if dev_id == "perplexity-agent":
        kind = "responses"
    env = list(p.get("env") or [])
    params = [{"name": v, "label": param_label(v, dev_id), "default": (tpl.get("defaults") or {}).get(v, "")} for v in dict.fromkeys(_VAR.findall(url))]
    pnames = {x["name"] for x in params}
    key_env = tpl.get("key_env") or [e for e in env if e not in pnames]
    out = {"name": p.get("name") or dev_id, "kind": kind, "base_url": url, "env": key_env, "docs": p.get("doc"), "extra": dict(tpl.get("extra") or {}),
           "params": params, "hint": tpl.get("hint"), "source": "models.dev", "models_count": len(p.get("models") or {})}
    if dev_id in DEV_LOGINS:
        out["login"] = DEV_LOGINS[dev_id]
    return out


def entries() -> dict[str, dict]:
    """Every provider the Models tab can add: KNOWN first, then models.dev's (rebuilt when it refreshes)."""
    global _entries_cache
    from afh.engine import modelsdev

    data = modelsdev.load()
    if _entries_cache and _entries_cache[0] == id(data):
        return with_plugins(_entries_cache[1])
    out = {pid: {**k, "params": k.get("params", []), "source": "afh"} for pid, k in KNOWN.items()}
    for dev_id, p in data.items():
        e = _generated(dev_id, p) if isinstance(p, dict) else None
        if e:
            out[dev_id] = e
    for dev_id, known_id in DEV_SHADOWED.items():
        if dev_id in out and known_id in out:
            out[dev_id]["shadow"] = known_id
            out[known_id].setdefault("models_count", out[dev_id].get("models_count"))
    _entries_cache = (id(data), out)
    return with_plugins(out)


def with_plugins(out: dict[str, dict]) -> dict[str, dict]:
    """Providers a plugin that is on lists under Connect a provider (never in the cache: plugins come and go).
    A plugin's entry wins over a models.dev entry of the same id (the user installed it), never over AFH's own."""
    from afh.engine.plugins import HOST as plugins

    extra = plugins.catalog_entries()
    if not extra:
        return out
    return {**out, **{k: v for k, v in extra.items() if k not in KNOWN}}


def render_url(template: str, params: dict | None) -> str:
    """Fill ``${VAR}`` from the saved fields, then the environment; unknown ones stay visible."""
    params = params or {}
    return _VAR.sub(lambda m: str(params.get(m.group(1)) or os.environ.get(m.group(1)) or m.group(0)), template).rstrip("/")


def env_key(catalog_id: str | None) -> str:
    """An API key from the provider's usual environment variable, when the user set one."""
    e = entries().get(catalog_id or "")
    for var in (e or {}).get("env") or []:
        if os.environ.get(var):
            return os.environ[var]
    return ""


# OpenCode provider ids → AFH catalog ids (None = no equivalent, the migration skips it).
OPENCODE_TO_AFH: dict[str, str | None] = {
    "openai": "openai",
    "anthropic": "anthropic",
    "google": "gemini",
    "kimi-code-plan-global": "kimi",
    "kimi-code-plan": "moonshot",
    "moonshotai": "moonshot",
    "moonshot": "moonshot",
    "zai-coding-plan": "zai-coding",
    "zai": "zai",
    "zhipuai": "zai",
    "deepseek": "deepseek",
    "groq": "groq",
    "openrouter": "openrouter",
    "mistral": "mistral",
    "xai": "xai",
    "togetherai": "together",
    "fireworks-ai": "fireworks",
    "cerebras": "cerebras",
    "perplexity": "perplexity",
    "ollama": "ollama",
    "lmstudio": "lmstudio",
    "vllm": "vllm",
    # OAuth/cloud integrations the engine cannot drive with an API key.
    "github-copilot": None,
    "opencode": None,
    "amazon-bedrock": None,
    "google-vertex": None,
    "google-vertex-anthropic": None,
    "azure": None,
}


# ---- static model lists --------------------------------------------------------------------


def _m(id: str, name: str, context: int, output: int = 16_384, reasoning: bool = False,
       variants: list[str] | None = None, image: bool = True, hidden: bool = False) -> ModelInfo:
    return ModelInfo(id=id, name=name, context=context, output=output, tools=True, reasoning=reasoning,
                     variants=list(variants or []), input=["text", "image"] if image else ["text"], hidden=hidden)


_LHM = ["low", "high", "max"]
_LMH = ["low", "medium", "high"]

STATIC_MODELS: dict[str, list[ModelInfo]] = {
    # Before the gateway's own list arrives (or when it can't be reached): its free router, which is always there.
    "kilo": [_m("kilo-auto/free", "Auto Free", 256_000, 32_768, reasoning=True, image=False)],
    # Claude Code's own model names: it runs the newest model of each family the user's plan has.
    "claude-code": [
        _m("haiku", "Claude Haiku", 200_000, 64_000, reasoning=True),
        _m("sonnet", "Claude Sonnet", 200_000, 64_000, reasoning=True, variants=["low", "medium", "high", "xhigh", "max"]),
        _m("opus", "Claude Opus", 200_000, 64_000, reasoning=True, variants=["low", "medium", "high", "xhigh", "max"]),
        _m("fable", "Claude Fable", 200_000, 64_000, reasoning=True, variants=["low", "medium", "high", "xhigh", "max"]),
    ],
    # Until the account's own list arrives (fetchAvailableModels replaces these).
    "antigravity": [
        _m("gemini-3.1-pro", "Gemini 3.1 Pro", 1_048_576, 65_535, reasoning=True, variants=["low", "high"]),  # sent as -low / -high
        _m("gemini-3-flash", "Gemini 3 Flash", 1_048_576, 65_536, reasoning=True),
        _m("claude-sonnet-4-6", "Claude Sonnet 4.6", 200_000, 64_000),
        _m("claude-opus-4-6-thinking", "Claude Opus 4.6 (Thinking)", 200_000, 64_000, reasoning=True, variants=["low", "high", "max"]),
    ],
    "kimi": [
        _m("k3.1-pro", "Kimi K3.1 Pro", 1_000_000, 65_536, reasoning=True, variants=_LHM),
        _m("k3.1-pro-highspeed", "Kimi K3.1 Pro (high speed)", 1_000_000, 65_536, reasoning=True, variants=_LHM),
        _m("k3", "Kimi K3", 128_000, 32_768, reasoning=True, variants=_LHM),
        _m("k3-256k", "Kimi K3 (256k)", 256_000, 32_768, reasoning=True, variants=_LHM),
    ],
    "moonshot": [
        _m("kimi-k3.1-pro", "Kimi K3.1 Pro", 1_000_000, 65_536, reasoning=True, variants=_LHM),
        _m("kimi-k3", "Kimi K3", 128_000, 32_768, reasoning=True, variants=_LHM),
        _m("kimi-k2.5", "Kimi K2.5", 256_000, 32_768, reasoning=True, variants=_LHM),
    ],
    "zai-coding": [
        _m("glm-5.3", "GLM-5.3", 200_000, 65_536, reasoning=True, variants=["high"], image=False),
        _m("glm-5.3-flash", "GLM-5.3 Flash", 200_000, 32_768, reasoning=True, variants=["high"], image=False),
        _m("glm-5.3-highspeed", "GLM-5.3 (high speed)", 200_000, 65_536, reasoning=True, variants=["high"], image=False),
        _m("glm-5.3v", "GLM-5.3V", 128_000, 32_768, reasoning=True, variants=["high"]),
    ],
    "zai": [
        _m("glm-5.3", "GLM-5.3", 200_000, 65_536, reasoning=True, variants=["high"], image=False),
        _m("glm-5.3-flash", "GLM-5.3 Flash", 200_000, 32_768, reasoning=True, variants=["high"], image=False),
        _m("glm-5.3v", "GLM-5.3V", 128_000, 32_768, reasoning=True, variants=["high"]),
    ],
    "anthropic": [
        _m("claude-opus-5-5", "Claude Opus 5.5", 200_000, 64_000, reasoning=True, variants=_LHM),
        _m("claude-sonnet-5-5", "Claude Sonnet 5.5", 200_000, 64_000, reasoning=True, variants=_LHM),
        _m("claude-haiku-5-5", "Claude Haiku 5.5", 200_000, 32_000, reasoning=True, variants=_LHM),
    ],
    "openai": [
        _m("gpt-6.1", "GPT-6.1", 1_000_000, 128_000, reasoning=True, variants=_LMH),
        _m("gpt-6.1-mini", "GPT-6.1 mini", 1_000_000, 128_000, reasoning=True, variants=_LMH),
        _m("gpt-6.1-nano", "GPT-6.1 nano", 400_000, 64_000, reasoning=True, variants=_LMH),
        _m("gpt-6.1-codex", "GPT-6.1 Codex", 1_000_000, 128_000, reasoning=True, variants=_LMH),
    ],
    "gemini": [
        _m("gemini-3-pro", "Gemini 3 Pro", 1_000_000, 65_536, reasoning=True, variants=["low", "high"]),
        _m("gemini-3-flash", "Gemini 3 Flash", 1_000_000, 65_536, reasoning=True, variants=_LMH),
        _m("gemini-3-flash-lite", "Gemini 3 Flash Lite", 1_000_000, 65_536, reasoning=True, variants=_LMH),
        _m("gemini-2.5-pro", "Gemini 2.5 Pro", 1_048_576, 65_536, reasoning=True, variants=_LHM),
        _m("gemini-2.5-flash", "Gemini 2.5 Flash", 1_048_576, 65_536, reasoning=True, variants=_LHM),
    ],
    "deepseek": [
        _m("deepseek-chat", "DeepSeek Chat", 128_000, 8_192, image=False),
        _m("deepseek-reasoner", "DeepSeek Reasoner", 128_000, 65_536, reasoning=True, image=False),
    ],
}


# ---- heuristics for ids we only know by name ----------------------------------------------

# Longest/most specific substring wins; everything else falls back to 128k.
_CONTEXT_TABLE: list[tuple[str, int]] = [
    ("k3.1", 1_000_000), ("k3-256k", 256_000), ("k3", 128_000), ("kimi-k2.5", 256_000), ("kimi-k2", 256_000),
    ("glm-5", 200_000), ("glm-4.6", 200_000), ("glm-4.5", 128_000),
    ("claude", 200_000),
    ("gpt-6", 1_000_000), ("gpt-5", 400_000), ("gpt-4.1", 1_000_000), ("gpt-4o", 128_000),
    ("o4-", 200_000), ("o3", 200_000), ("o1", 200_000),
    ("gemini", 1_000_000),
    ("deepseek", 128_000),
    ("grok-4", 256_000), ("grok-3", 131_072),
    ("llama-4", 1_000_000), ("llama-3.3", 128_000), ("llama-3.1", 128_000),
    ("qwen3", 128_000), ("qwen2.5", 128_000),
    ("mistral-large", 128_000), ("codestral", 256_000), ("devstral", 256_000), ("magistral", 128_000),
    ("sonar", 128_000),
]

_REASONING_HINTS = ("k3", "k2.5", "thinking", "reason", "glm-5", "glm-4.5", "glm-4.6", "claude", "gpt-5", "gpt-6",
                    "o1", "o3", "o4-", "gemini-2.5", "gemini-3", "grok-4", "magistral", "qwq", "r1", "-think")
_NON_REASONING_HINTS = ("gpt-4o", "gpt-4.1", "deepseek-chat", "instruct", "embed", "whisper", "tts", "dall-e", "moderation")
_IMAGE_HINTS = ("gpt-4o", "gpt-4.1", "gpt-5", "gpt-6", "o3", "o4-", "claude", "gemini", "k3", "k2.5", "kimi-vl", "-vl", "vision",
                "pixtral", "llava", "glm-4.5v", "glm-4.6v", "glm-5.3v", "grok-4", "llama-4", "qwen3-vl", "qwen2.5-vl")
_NO_TOOLS_HINTS = ("sonar", "embed", "whisper", "tts", "dall-e", "moderation", "rerank")


def context_for(model_id: str) -> int:
    key = model_id.lower()
    best = 0
    size = 128_000
    for needle, ctx in _CONTEXT_TABLE:
        if needle in key and len(needle) > best:
            best, size = len(needle), ctx
    return size


def is_reasoning(model_id: str) -> bool:
    key = model_id.lower()
    if any(h in key for h in _NON_REASONING_HINTS):
        return False
    return any(h in key for h in _REASONING_HINTS)


def supports_images(model_id: str) -> bool:
    key = model_id.lower()
    return any(h in key for h in _IMAGE_HINTS)


def supports_tools(model_id: str) -> bool:
    key = model_id.lower()
    return not any(h in key for h in _NO_TOOLS_HINTS)


def default_variants(model_id: str, kind: str) -> list[str]:
    if not is_reasoning(model_id):
        return []
    key = model_id.lower()
    if kind in ("anthropic", "gemini", "antigravity") or "k3" in key or "kimi" in key:
        return list(_LHM)
    if "glm" in key:
        return ["high"]
    return list(_LMH)


def pretty_name(model_id: str) -> str:
    """``gpt-6.1-mini`` → ``GPT-6.1 Mini``, ``moonshotai/kimi-k3`` → ``Kimi K3``."""
    tail = model_id.rsplit("/", 1)[-1]
    words = []
    for part in tail.replace("_", "-").split("-"):
        low = part.lower()
        if low in ("gpt", "glm", "llm", "vl", "ai"):
            words.append(low.upper())
        elif low.startswith("gpt"):
            words.append("GPT" + part[3:])
        elif low.startswith("glm"):
            words.append("GLM" + part[3:])
        elif low in ("k2", "k3", "k2.5", "k3.1", "o1", "o3", "o4", "r1", "v3", "v3.1", "v3.2"):
            words.append(part.upper())
        elif part[:1].isdigit():
            if words and words[-1].isupper() and words[-1].isalpha():  # "GPT" + "6.1" → "GPT-6.1"
                words[-1] += "-" + part
            else:
                words.append(part)
        else:
            words.append(part[:1].upper() + part[1:])
    return " ".join(w for w in words if w) or model_id


def guess_model(model_id: str, kind: str, name: str = "", context: int | None = None, output: int | None = None) -> ModelInfo:
    reasoning = is_reasoning(model_id)
    return ModelInfo(
        id=model_id, name=name or pretty_name(model_id), context=context or context_for(model_id),
        output=output or 16_384, tools=supports_tools(model_id), reasoning=reasoning,
        variants=default_variants(model_id, kind) if reasoning else [],
        input=["text", "image"] if supports_images(model_id) else ["text"],
    )


def keyless_free(config: ProviderConfig) -> bool:
    """A gateway that serves its free models without a key, used without one: only those models are listed."""
    return bool(config.extra.get("free_without_key")) and not config.api_key and not config.auth


def _zero(value) -> bool:
    try:
        return float(value) == 0.0
    except (TypeError, ValueError):
        return False


def row_is_free(item: dict) -> bool:
    """What the gateway says itself (``isFree``); a list without that flag: both prices are zero."""
    if "isFree" in item:
        return item["isFree"] is True
    pricing = item.get("pricing") if isinstance(item.get("pricing"), dict) else {}
    return _zero(pricing.get("prompt")) and _zero(pricing.get("completion"))


def from_row(model: ModelInfo, item: dict) -> ModelInfo:
    """An OpenRouter-shaped row says what the model takes and whether it calls tools and reasons: no guessing."""
    params = item.get("supported_parameters")
    if isinstance(params, list):
        model.tools = "tools" in params
        model.reasoning = "reasoning" in params or "include_reasoning" in params
        model.variants = list(_LMH) if "reasoning_effort" in params else []
    inputs = (item.get("architecture") or {}).get("input_modalities") if isinstance(item.get("architecture"), dict) else None
    if isinstance(inputs, list):
        model.input = ["text", "image"] if "image" in inputs else ["text"]
    return model


def static_models(config: ProviderConfig) -> dict[str, ModelInfo]:
    """Static metadata by id: the config's own list first, then the catalog's."""
    out = {m.id: m for m in STATIC_MODELS.get(config.id, [])}
    out.update({m.id: m for m in config.models})
    return out


def merge_static(config: ProviderConfig, fetched: list[ModelInfo]) -> list[ModelInfo]:
    """The server's own list with hand-written metadata where we have it. Static ids the server did
    not list are left out — they are guesses and fail when picked; only an empty answer falls back to them."""
    known = static_models(config)
    if not fetched:
        return list(known.values())
    return [known.get(m.id, m) for m in fetched]


def config_from_catalog(provider_id: str, api_key: str = "", base_url: str | None = None, params: dict | None = None) -> ProviderConfig:
    entry = entries()[provider_id]
    return ProviderConfig(
        id=provider_id, name=entry["name"], kind=entry["kind"], base_url=base_url or render_url(entry["base_url"], params), api_key=api_key or env_key(provider_id),
        headers=dict(entry.get("headers", {})), models=list(STATIC_MODELS.get(provider_id, [])),
        fetch_models=entry.get("fetch_models", True), extra=dict(entry.get("extra", {})),
    )


def make_provider(config: ProviderConfig, transport: httpx.AsyncBaseTransport | None = None) -> Provider:
    from afh.engine.providers.anthropic import AnthropicProvider
    from afh.engine.providers.antigravity import AntigravityProvider
    from afh.engine.providers.gemini import GeminiProvider
    from afh.engine.providers.openai_compat import OpenAICompatProvider
    from afh.engine.providers.openai_responses import OpenAIResponsesProvider

    from afh.engine.plugins import HOST as plugins

    factory = plugins.provider_factory(config.kind)  # a wire protocol a plugin brings
    if factory is not None:
        return factory(config)
    if config.kind == "responses":
        return OpenAIResponsesProvider(config, transport=transport)
    if config.kind == "chatgpt-web":
        from afh.engine.providers.chatgpt_web import ChatGPTWebProvider

        return ChatGPTWebProvider(config, transport=transport)
    if config.kind == "gemini-web":
        from afh.engine.providers.gemini_web import GeminiWebProvider

        return GeminiWebProvider(config, transport=transport)
    if config.kind == "muse-web":
        from afh.engine.providers.muse_web import MuseWebProvider

        return MuseWebProvider(config, transport=transport)
    if config.kind == "claude-code":
        from afh.engine.claudecode import ClaudeCodeProvider

        return ClaudeCodeProvider(config)
    if config.kind == "antigravity-app":
        from afh.engine.agapp import AntigravityAppProvider

        return AntigravityAppProvider(config)
    if config.kind == "anthropic":
        return AnthropicProvider(config, transport=transport)
    if config.kind == "gemini":
        return GeminiProvider(config, transport=transport)
    if config.kind == "antigravity":
        return AntigravityProvider(config, transport=transport)
    if config.kind == "openai":
        return OpenAICompatProvider(config, transport=transport)
    raise ValueError(f"Unknown provider kind: {config.kind!r}")
