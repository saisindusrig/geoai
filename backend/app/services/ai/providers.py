"""Bounded structured planning with explicit cloud selection and no implicit data transfer."""
import asyncio
import logging
import httpx
from app.core.config import settings
from . import billing, gemini
from .provider import AssistantProviderError
from .ollama_client import OllamaError, chat_completion as ollama_chat, parse_json_from_text
from .strict_json import object_json

logger = logging.getLogger(__name__)
PLANNER_TIMEOUT_SECONDS = 120


def normalize_ai_provider():
    raw = (settings.AI_PROVIDER or "mock").strip().lower()
    return raw if raw in ("gemini", "ollama", "openai", "anthropic", "mock", "auto") else "mock"


def model_for(provider):
    return {"openai":settings.OPENAI_PLANNER_MODEL, "anthropic":settings.ANTHROPIC_PLANNER_MODEL,
            "gemini":settings.GEMINI_CHAT_MODEL, "ollama":settings.OLLAMA_MODEL}.get(provider)


def _has_cloud_key(provider: str) -> bool:
    if provider == "gemini":
        return bool(settings.effective_gemini_api_key)
    return bool(getattr(settings, provider.upper() + "_API_KEY").strip())


def _provider_chain() -> list[str]:
    primary = normalize_ai_provider()
    if primary == "mock":
        return []
    configured = [p for p in ("gemini", "openai", "anthropic") if _has_cloud_key(p)]
    if primary == "auto":
        primary = configured[0] if configured else "ollama"
    # Gemini-only plans must not substitute another service.
    if primary == "gemini" or not settings.AI_ALLOW_CLOUD_FALLBACK:
        return [primary]
    return [primary] + [p for p in configured if p != primary]


def active_provider(ollama):
    for provider in _provider_chain():
        if provider == "ollama":
            if ollama.get("available") and ollama.get("configured_model_ready"):
                return provider
        elif (billing.approved() and billing.prices(provider, model_for(provider))
              and _has_cloud_key(provider)):
            return provider
    return "mock" if normalize_ai_provider() == "mock" else "unavailable"


async def _cloud_json(provider, system, user):
    model = model_for(provider)
    key = getattr(settings,provider.upper()+"_API_KEY").strip()
    if not key or not model:
        raise AssistantProviderError("MISSING_CONFIGURATION")
    body = dict(model=model, temperature=0.2, max_tokens=3500,
                messages=[{"role":"user", "content":user}])
    if provider == "anthropic":
        url = "https://api.anthropic.com/v1/messages"
        headers = {"x-api-key":key, "anthropic-version":"2023-06-01"}
        body["system"] = system
    else:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization":f"Bearer {key}"}
        body["response_format"] = {"type":"json_object"}
        body["messages"].insert(0, {"role":"system", "content":system})
    with billing.reserve(provider, body) as outcome:
        async with httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
            async with client.stream("POST", url, headers=headers, json=body) as response:
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 250000:
                        raise AssistantProviderError("INVALID_RESPONSE")
        result = object_json(data)
        usage = result.get("usage") or {}
        if provider == "anthropic":
            if result.get("stop_reason") != "end_turn":
                raise AssistantProviderError("INVALID_RESPONSE")
            outcome["usage"] = dict(prompt_tokens=usage.get("input_tokens"), completion_tokens=usage.get("output_tokens"))
            return object_json(result["content"][0]["text"], fenced=True)
        outcome["usage"] = usage
        choice = result["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise AssistantProviderError("INVALID_RESPONSE")
        return object_json(choice["message"]["content"])


async def _openai_generate(system, user):
    return await _cloud_json("openai", system, user)


async def _anthropic_generate(system, user):
    return await _cloud_json("anthropic", system, user)


async def _ollama_generate_json(system, user):
    return parse_json_from_text(await ollama_chat(system, user, json_mode=True))


async def generate_plan_json(system: str, user: str, *, timeout: float = PLANNER_TIMEOUT_SECONDS):
    chain = _provider_chain()
    functions = {"gemini": gemini.generate_json, "openai": _openai_generate,
                 "anthropic": _anthropic_generate, "ollama": _ollama_generate_json}
    async with asyncio.timeout(timeout):
        for name in chain:
            attempts = 1 if name == "gemini" else min(2, max(1, settings.AI_PLANNER_ATTEMPTS))
            for attempt in range(attempts):
                try:
                    return await functions[name](system, user), name, model_for(name)
                except (AssistantProviderError, gemini.GeminiError):
                    raise
                except (OllamaError, RuntimeError, httpx.ConnectError, httpx.ConnectTimeout):
                    logger.warning("Planner unavailable provider=%s attempt=%s", name, attempt + 1)
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code not in (502, 503, 504):
                        raise AssistantProviderError("PROVIDER_ERROR") from None
                    break
    raise AssistantProviderError("UNAVAILABLE")


async def generate_design_json(system: str, user: str, project_type: str, params: dict):
    """Compatibility API for structured designs. The active orchestrator uses plan_design."""
    try:
        data, name, _ = await generate_plan_json(system, user)
        return data, name
    except AssistantProviderError as exc:
        if exc.code != "UNAVAILABLE":
            raise
        return _mock_generate(project_type, params), "mock"


def _mock_generate(project_type: str, params: dict) -> dict:
    """Deterministic schema-valid design used when template defaults or no AI keys are used."""
    provider_note = "Preliminary parametric template baseline used (review structural assumptions)"
    base = {
        "project_type": project_type,
        "assumptions": [
            "No verified geotechnical borehole data provided",
            "Traffic/usage load is preliminary",
            "Utility data unavailable",
            provider_note,
        ],
        "risks": ["soil bearing capacity unknown", "existing utilities unknown"],
        "required_engineer_review": True,
        "required_permissions": [],
    }
    if project_type in ("flyover", "bridge"):
        length = float(params.get("length_m", 500))
        spacing = float(params.get("pier_spacing_m", 30))
        return {
            **base,
            "summary": f"Preliminary {params.get('lanes', 4)}-lane {project_type} concept, {length:.0f}m long",
            "geometry": {
                "length_m": length,
                "deck_width_m": float(params.get("deck_width_m", 16)),
                "clearance_m": float(params.get("clearance_m", 5.5)),
                "pier_spacing_m": spacing,
                "pier_count": max(2, int(length / spacing) + 1),
                "foundation_depth_m_assumed": float(params.get("foundation_depth_m_assumed", 8)),
            },
            "materials": {
                "concrete_grade": params.get("concrete_grade", "M35") + " assumed",
                "steel_grade": params.get("steel_grade", "Fe500") + " assumed",
                "asphalt_thickness_mm": params.get("asphalt_thickness_mm", 80),
            },
            "layers": [
                {"name": "foundation", "description": "Assumed pile/open foundation placeholder"},
                {"name": "piers", "description": "Vertical supports"},
                {"name": "pier_caps", "description": "Cap beams"},
                {"name": "deck_slab", "description": "Main slab"},
                {"name": "road_surface", "description": "Wearing coat/asphalt"},
                {"name": "barriers", "description": "Crash barriers/parapet"},
            ],
            "construction_sequence": [
                "survey and utility detection", "traffic diversion planning",
                "foundation construction", "pier construction", "girder placement",
                "deck slab casting", "road surfacing",
                "safety barriers and drainage", "testing and handover",
            ],
        }
    if project_type == "building":
        floors = int(params.get("floors", 4))
        return {
            **base,
            "summary": f"Preliminary G+{floors - 1} building massing concept",
            "geometry": {
                "builtup_area_sqm": float(params.get("builtup_area_sqm", 400)),
                "floors": floors,
                "floor_height_m": float(params.get("floor_height_m", 3.2)),
            },
            "materials": {
                "concrete_grade": params.get("concrete_grade", "M25") + " assumed",
                "steel_grade": params.get("steel_grade", "Fe500") + " assumed",
            },
            "layers": [
                {"name": "foundation", "description": "Foundation placeholder"},
                {"name": "columns", "description": "Column grid placeholder"},
                {"name": "slabs", "description": "Floor slabs"},
                {"name": "core", "description": "Stair/lift core placeholder"},
                {"name": "facade", "description": "Facade placeholder"},
            ],
            "construction_sequence": [
                "site survey and soil test", "excavation and foundation",
                "structural frame floor by floor", "masonry and services",
                "finishes", "testing and handover",
            ],
        }
    if project_type == "pipeline":
        return {
            **base,
            "summary": f"Preliminary {params.get('pipe_diameter_mm', 600)}mm pipeline/drainage concept",
            "geometry": {
                "length_m": float(params.get("length_m", 300)),
                "pipe_diameter_mm": float(params.get("pipe_diameter_mm", 600)),
            },
            "materials": {"pipe_material": params.get("pipe_material", "RCC") + " assumed"},
            "layers": [
                {"name": "trench", "description": "Excavated trench"},
                {"name": "bedding", "description": "Sand bedding"},
                {"name": "pipe", "description": "Pipe along alignment"},
                {"name": "backfill", "description": "Compacted backfill"},
                {"name": "manholes", "description": "Inspection chambers"},
            ],
            "construction_sequence": [
                "alignment survey and utility detection", "trench excavation",
                "bedding placement", "pipe laying and jointing",
                "manhole construction", "backfilling and compaction",
                "testing and road restoration",
            ],
        }
    # road
    return {
        **base,
        "summary": f"Preliminary {params.get('lanes', 2)}-lane road segment concept",
        "geometry": {
            "length_m": float(params.get("length_m", 1000)),
            "road_width_m": float(params.get("road_width_m", 7.5)),
        },
        "materials": {"asphalt_thickness_mm": params.get("asphalt_thickness_mm", 80)},
        "layers": [
            {"name": "formation", "description": "Prepared subgrade"},
            {"name": "base_course", "description": "Granular base/WMM"},
            {"name": "pavement", "description": "Bituminous surfacing"},
            {"name": "shoulders", "description": "Side shoulders"},
            {"name": "drains", "description": "Side drainage"},
        ],
        "construction_sequence": [
            "survey and setting out", "formation preparation",
            "base course laying", "asphalt paving",
            "markings and signage", "drainage works and handover",
        ],
    }
