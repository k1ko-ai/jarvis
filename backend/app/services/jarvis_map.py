"""«Карта JARVIS» (D-51, stage 2): the live part of the map — services, their state and limits.

The map's parts and data flows are drawn by the front end; this adds what only the laptop knows:
which AI providers exist and what they are used for, whether a key is set (yes/no only), and each
limit with this month's spending. Never: keys, base URLs, IPs, the tailnet name, folders, texts.
Read-only: nothing is written to the database.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ModelRole, Provider
from app.runtime import Runtime
from app.services import backups as backups_svc
from app.services import usage as usage_svc
from app.voice import service as voice_svc
from app.voice import talk as talk_svc


def _limit(scope: str, limit_usd: float | None, spent_usd: float) -> dict[str, Any]:
    return usage_svc.Budget(scope, limit_usd, spent_usd).as_dict()


async def build(db: AsyncSession, runtime: Runtime) -> dict[str, Any]:
    providers = (await db.scalars(select(Provider).order_by(Provider.created_at))).all()
    roles = (await db.scalars(select(ModelRole).order_by(ModelRole.role))).all()
    global_budget = (await usage_svc.budgets(db, None))[0]

    voice_settings = await voice_svc.read_settings(db)
    voice_usage = (await voice_svc.read_usage(db)).out(voice_settings)
    voice_limit = _limit("voice", voice_usage["limit_usd"], voice_usage["cost_usd"])
    engines_ready = await voice_svc.engines_ready(db, runtime.secrets)

    talk_settings = await talk_svc.read_settings(db)
    talk_usage = (await talk_svc.read_usage(db)).out(float(talk_settings["monthly_limit_usd"]))
    talk_limit = _limit("talk", talk_usage["limit_usd"], talk_usage["cost_usd"])
    openai = await voice_svc.openai_provider(db)

    chosen = {engine for order in voice_settings["engines"].values() for engine in order}
    services: list[dict[str, Any]] = []
    for provider in providers:
        budget = (await usage_svc.budgets(db, provider))[-1]
        used_for = [r.role for r in roles if r.provider_id == provider.id]
        used_for += [f"fallback:{r.role}" for r in roles if r.fallback_provider_id == provider.id]
        limits = [budget.as_dict(), global_budget.as_dict()]
        if openai is not None and provider.id == openai.id:
            used_for += ["talk", "stt"]
            limits += [talk_limit, voice_limit]
        services.append(
            {
                "id": f"provider:{provider.id}",
                "kind": provider.kind,
                "name": provider.display_name,
                "enabled": bool(provider.enabled),
                "key_set": runtime.llm.has_key(provider),
                "status": provider.status,
                "used_for": used_for,
                "limits": limits,
            }
        )
    for engine in ("azure", "elevenlabs"):
        services.append(
            {
                "id": engine,
                "kind": engine,
                "name": "Azure Speech" if engine == "azure" else "ElevenLabs",
                "enabled": engine in chosen,
                "key_set": engines_ready.get(engine, False),
                "status": None,
                "used_for": ["stt", "tts"] if engine == "azure" else ["stt"],
                "limits": [voice_limit],
            }
        )

    memory = runtime.memory.status()
    backups = backups_svc.status(runtime)
    return {
        "parts": {
            "remote_access": "tailnet" if runtime.settings.tailnet_host else "off",
            "kill_switch": runtime.kill_switch_active,
            "memory": {
                "available": bool(memory.get("available")),
                "encrypted": bool(memory.get("encrypted")),
                "embedder": memory.get("embedder"),
            },
            "backups": {
                "password_set": backups["password_set"],
                "count": len(backups["items"]),
                "last_success_at": backups["last_success_at"],
                "stale": backups["stale"],
            },
        },
        "services": services,
        "limits": {"global_ai": global_budget.as_dict(), "voice": voice_limit, "talk": talk_limit},
        "voice": {"correct": bool(voice_settings.get("correct")), "engines": voice_settings["engines"]},
        "talk": {"model": talk_settings["model"], "memory": bool(talk_settings["memory"])},
    }
