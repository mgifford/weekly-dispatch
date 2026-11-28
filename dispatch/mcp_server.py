"""Optional MCP server (stdio, JSON-RPC 2.0), read-only by default.

Deliberately narrow:
* no shell execution
* no arbitrary file reads
* no publishing
* mutations (draft/audition/render) only with --allow-mutations, and still
  subject to the same cost/download guards as the CLI

Core functionality remains available through `dispatch` without MCP.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .audition import RATING_KEYS, list_auditions, ratings, redacted_audition
from .config import EPISODES_DIR, Runtime, load_dotenv
from .data.aggregate import build_weekly_evidence
from .data.dailydap import DailyDAPAdapter
from .data.stories import bright_spots, generate_story_candidates
from .editorial.episode import draft_episode, load_episode
from .providers import all_infos, load_provider
from .resources import resource_report
from .util import DispatchError, iso, read_json
from . import __version__

PROTOCOL_VERSION = "2024-11-05"


def _tool(name: str, description: str, properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties or {},
            "required": required or [],
            "additionalProperties": False,
        },
    }


READ_TOOLS = [
    _tool("get_available_reporting_windows", "List Daily DAP reporting dates and gaps.",
          {"days": {"type": "integer", "minimum": 1, "maximum": 60, "default": 14}}),
    _tool("get_weekly_summary", "Deterministic weekly evidence package for a reporting window.",
          {"end": {"type": "string"}, "days": {"type": "integer", "default": 7}, "start": {"type": "string"}}),
    _tool("get_story_candidates", "Ranked, evidence-linked story candidates.",
          {"end": {"type": "string"}, "days": {"type": "integer", "default": 7}}),
    _tool("get_evidence", "Evidence records for the latest (or named) episode.",
          {"episode_id": {"type": "string"}, "evidence_id": {"type": "string"}}),
    _tool("get_page_history", "Observed history for one URL across cached reports.",
          {"url": {"type": "string"}, "days": {"type": "integer", "default": 14}}, ["url"]),
    _tool("get_episode", "Canonical episode JSON.",
          {"episode_id": {"type": "string"}}),
    _tool("get_episode_claims", "Claim registry and verification status.",
          {"episode_id": {"type": "string"}}),
    _tool("get_audio_provider_capabilities", "Provider capability matrix and availability."),
    _tool("get_voice_profiles", "Maya and Devon host profiles and voice mappings."),
    _tool("get_audition_results", "Local auditions, ratings and approvals (no audio bytes)."),
    _tool("get_production_status", "Episodes, review states, artifacts and audit summary."),
    _tool("get_resource_usage", "Measured resource usage by stage."),
]

MUTATION_TOOLS = [
    _tool("create_draft_episode", "Draft an episode from a reporting window. Does not generate audio or publish.",
          {"end": {"type": "string"}, "days": {"type": "integer", "default": 7}, "theme": {"type": "string"}}),
    _tool("render_preview", "Render a 720p preview. Costs CPU time; requires an episode with audio.",
          {"episode_id": {"type": "string"}}, ["episode_id"]),
]


def _latest_episode_dir() -> Path:
    dirs = sorted(
        [p for p in EPISODES_DIR.iterdir() if p.is_dir() and (p / "episode.json").exists()],
        reverse=True,
    ) if EPISODES_DIR.exists() else []
    if not dirs:
        raise DispatchError("No episodes exist yet.")
    return dirs[0]


def _episode_dir(episode_id: str | None) -> Path:
    if episode_id:
        path = (EPISODES_DIR / episode_id).resolve()
        if EPISODES_DIR.resolve() not in path.parents or not (path / "episode.json").exists():
            raise DispatchError(f"Unknown episode '{episode_id}'.")
        return path
    return _latest_episode_dir()


def call_tool(name: str, arguments: dict, *, allow_mutations: bool) -> dict:
    load_dotenv()
    runtime = Runtime(offline=False)
    if name == "get_available_reporting_windows":
        adapter = DailyDAPAdapter(runtime=runtime)
        return {"windows": adapter.get_available_reporting_windows(days=int(arguments.get("days") or 14))}
    if name == "get_weekly_summary":
        return build_weekly_evidence(
            runtime=runtime, end=arguments.get("end"), days=int(arguments.get("days") or 7),
            start=arguments.get("start"),
        )
    if name == "get_story_candidates":
        evidence = build_weekly_evidence(
            runtime=runtime, end=arguments.get("end"), days=int(arguments.get("days") or 7)
        )
        return {
            "period": evidence["period"],
            "stories": generate_story_candidates(evidence),
            "bright_spots": bright_spots(evidence),
        }
    if name == "get_evidence":
        directory = _episode_dir(arguments.get("episode_id"))
        evidence = read_json(directory / "evidence.json", {}) or {}
        wanted = arguments.get("evidence_id")
        if wanted:
            match = next((r for r in evidence.get("evidence_index", []) if r["evidence_id"] == wanted), None)
            if not match:
                raise DispatchError(f"No evidence record '{wanted}'.")
            return match
        return evidence
    if name == "get_page_history":
        adapter = DailyDAPAdapter(runtime=runtime)
        dates = adapter.available_dates()[: int(arguments.get("days") or 14)]
        return {"url": arguments["url"], "history": adapter.page_history(arguments["url"], dates)}
    if name == "get_episode":
        directory = _episode_dir(arguments.get("episode_id"))
        return load_episode(directory)
    if name == "get_episode_claims":
        directory = _episode_dir(arguments.get("episode_id"))
        return read_json(directory / "claims.json", {})
    if name == "get_audio_provider_capabilities":
        rows = []
        for info in all_infos():
            status = load_provider(info.id, runtime=runtime).status()
            rows.append({**info.as_dict(), "available": status.available, "status_reason": status.reason})
        return {"providers": rows}
    if name == "get_voice_profiles":
        directory = _episode_dir(None)
        episode = load_episode(directory)
        return {"hosts": episode.get("hosts", []), "audio_voices": episode.get("audio", {}).get("voices", {})}
    if name == "get_audition_results":
        return {
            "auditions": list_auditions(),
            "ratings": ratings(),
            "rating_dimensions": RATING_KEYS,
            "note": "Blind auditions remain redacted until revealed.",
        }
    if name == "get_production_status":
        episodes = []
        if EPISODES_DIR.exists():
            for directory in sorted([p for p in EPISODES_DIR.iterdir() if p.is_dir()], reverse=True):
                episode = read_json(directory / "episode.json")
                if not episode:
                    continue
                episodes.append(
                    {
                        "episode_id": episode.get("id"),
                        "directory": directory.name,
                        "reporting_period": episode.get("reporting_period"),
                        "review_status": episode.get("review", {}).get("status"),
                        "claims": episode.get("claims"),
                        "lint": (episode.get("lint") or {}).get("counts"),
                        "audio_status": episode.get("audio", {}).get("status"),
                        "videos": sorted(p.name for p in (directory / "video").glob("*.mp4")),
                    }
                )
        return {"generated_at": iso(), "episodes": episodes}
    if name == "get_resource_usage":
        return resource_report()

    if name == "create_draft_episode":
        if not allow_mutations:
            raise DispatchError("Mutation tools require `dispatch mcp serve --allow-mutations`.")
        episode = draft_episode(
            end=arguments.get("end"), days=int(arguments.get("days") or 7),
            theme=arguments.get("theme"), runtime=runtime,
        )
        return {"episode_id": episode["id"], "path": episode.get("_path"), "review_status": episode["review"]["status"]}
    if name == "render_preview":
        if not allow_mutations:
            raise DispatchError("Mutation tools require `dispatch mcp serve --allow-mutations`.")
        from .render.video import render_episode

        directory = _episode_dir(arguments.get("episode_id"))
        return render_episode(directory, preview=True, runtime=runtime)
    raise DispatchError(f"Unknown tool '{name}'.")


def _send(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def serve_stdio(*, read_only: bool = True) -> int:
    allow_mutations = not read_only
    tools = READ_TOOLS + (MUTATION_TOOLS if allow_mutations else [])
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            _send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            continue
        method = message.get("method")
        request_id = message.get("id")
        if method == "initialize":
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "protocolVersion": PROTOCOL_VERSION,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": "weekly-dispatch", "version": __version__},
                    },
                }
            )
        elif method in {"notifications/initialized", "initialized"}:
            continue
        elif method == "ping":
            _send({"jsonrpc": "2.0", "id": request_id, "result": {}})
        elif method == "tools/list":
            _send({"jsonrpc": "2.0", "id": request_id, "result": {"tools": tools}})
        elif method == "tools/call":
            params = message.get("params") or {}
            name = params.get("name")
            arguments = params.get("arguments") or {}
            if name not in {tool["name"] for tool in tools}:
                _send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": f"Unknown tool: {name}"}})
                continue
            try:
                result = call_tool(name, arguments, allow_mutations=allow_mutations)
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                            "isError": False,
                        },
                    }
                )
            except DispatchError as exc:
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {"content": [{"type": "text", "text": str(exc)}], "isError": True},
                    }
                )
            except Exception as exc:  # pragma: no cover - surfaced to the client
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {"content": [{"type": "text", "text": f"Internal error: {exc}"}], "isError": True},
                    }
                )
        else:
            _send({"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": "Method not found"}})
    return 0
