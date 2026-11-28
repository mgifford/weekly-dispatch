"""Local review server for auditions and (later) the episode dashboard.

Bind to 127.0.0.1 by default. No authentication is appropriate for a
single-user local tool, so it must not be exposed to a network. It never runs
shell commands, and it refuses media paths outside the auditions directory.
"""

from __future__ import annotations

import json
import mimetypes
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .audition import (
    APPROVALS_PATH,
    RATING_DIMENSIONS,
    RATING_KEYS,
    approvals,
    approve,
    default_voices,
    find_audition,
    generate_audition,
    list_auditions,
    load_hosts,
    list_scripts,
    rate_audition,
    ratings,
    redacted_audition,
    reveal,
    export_ratings,
)
from .config import AUDITIONS_DIR, EPISODES_DIR, SETTINGS, WEB_DIR
from .data.dailydap import DailyDAPAdapter
from .editorial.episode import load_episode, review_claim, review_episode
from .providers import all_infos, load_provider
from .resources import resource_report
from .util import DispatchError, iso, read_json

MAX_BODY = 1_000_000
_RATING_WRITE_LOCK = threading.Lock()


def _provider_state() -> list[dict]:
    rows = []
    for info in all_infos():
        status = None
        voices = []
        try:
            provider = load_provider(info.id)
            status = provider.status()
            if status.available and info.implemented:
                voices = [v.as_dict() for v in provider.voices()][:80]
        except Exception as exc:  # defensive: a broken optional adapter must not break the UI
            status = None
            error = str(exc)
        row = info.as_dict()
        row.update(
            {
                "available": bool(status.available) if status else False,
                "status": status.reason if status else error if "error" in dir() else "unavailable",
                "voices": voices,
            }
        )
        rows.append(row)
        error = None
    return rows


def _episode_summaries() -> list[dict]:
    rows = []
    if not EPISODES_DIR.exists():
        return rows
    for directory in sorted([p for p in EPISODES_DIR.iterdir() if p.is_dir()], reverse=True):
        episode = read_json(directory / "episode.json")
        if not episode:
            continue
        claims = read_json(directory / "claims.json", {}) or {}
        videos = []
        for path in sorted((directory / "video").glob("*.mp4")):
            videos.append(
                {
                    "name": path.name,
                    "url": f"/episode-media/{directory.name}/video/{path.name}",
                    "bytes": path.stat().st_size,
                }
            )
        rows.append(
            {
                "id": episode.get("id"),
                "directory": directory.name,
                "title": episode.get("publication", {}).get("title"),
                "start": episode.get("reporting_period", {}).get("start"),
                "end": episode.get("reporting_period", {}).get("end"),
                "theme": episode.get("editorial", {}).get("theme"),
                "focus_title": episode.get("editorial", {}).get("focus_title"),
                "confidence": episode.get("editorial", {}).get("confidence"),
                "review_status": episode.get("review", {}).get("status"),
                "audio": {
                    "status": episode.get("audio", {}).get("status"),
                    "duration_s": episode.get("audio", {}).get("duration_s"),
                    "provider": episode.get("audio", {}).get("provider"),
                    "model": episode.get("audio", {}).get("model"),
                    "loudness": episode.get("audio", {}).get("loudness"),
                    "mp3": f"/episode-media/{directory.name}/audio/dialogue.mp3",
                    "wav": f"/episode-media/{directory.name}/audio/master.wav",
                },
                "claims": episode.get("claims", {}),
                "lint": episode.get("lint", {}).get("counts", {}),
                "videos": videos,
                "captions": episode.get("captions", {}),
                "artifacts": {
                    "episode_json": f"/episode-media/{directory.name}/episode.json",
                    "claims_json": f"/episode-media/{directory.name}/claims.json",
                    "evidence_json": f"/episode-media/{directory.name}/evidence.json",
                    "script_md": f"/episode-media/{directory.name}/script.md",
                    "transcript": f"/episode-media/{directory.name}/transcript/index.html",
                    "vtt": f"/episode-media/{directory.name}/captions/episode.vtt",
                    "srt": f"/episode-media/{directory.name}/captions/episode.srt",
                    "storyboard": f"/episode-media/{directory.name}/scenes/storyboard.json",
                },
                "claim_count": len(claims.get("claims", [])),
            }
        )
    return rows


def _windows(limit: int = 14) -> list[dict]:
    try:
        adapter = DailyDAPAdapter()
        return adapter.get_available_reporting_windows(days=limit)[:limit]
    except Exception:
        return []


def _dashboard_state() -> dict:
    episodes = _episode_summaries()
    resources = resource_report()
    latest = episodes[0] if episodes else None
    detail = None
    if latest:
        base = EPISODES_DIR / latest["directory"]
        detail = {
            "episode": load_episode(base),
            "claims": read_json(base / "claims.json", {}),
            "evidence": read_json(base / "evidence.json", {}),
            "storyboard": read_json(base / "scenes" / "storyboard.json", {}),
            "resources": read_json(base / "resources.json", {}),
            "has_preview": any(v["name"] == "preview.mp4" for v in latest["videos"]),
        }
    return {
        "generated_at": iso(),
        "windows": _windows(),
        "episodes": episodes,
        "latest": detail,
        "resources": resources,
        "providers": _provider_state(),
        "settings": {"target_lufs": SETTINGS.target_lufs, "true_peak_dbtp": SETTINGS.true_peak_dbtp},
    }


def _state() -> dict:
    return {
        "generated_at": iso(),
        "scripts": list_scripts(),
        "hosts": list(load_hosts().values()),
        "providers": _provider_state(),
        "auditions": list_auditions(blind_shuffle=True),
        "ratings": ratings(),
        "approvals": approvals(),
        "rating_dimensions": [
            {"key": key, "label": label, "scale": scale} for key, label, scale in RATING_DIMENSIONS
        ],
        "rating_keys": RATING_KEYS,
        "settings": {
            "target_lufs": SETTINGS.target_lufs,
            "true_peak_dbtp": SETTINGS.true_peak_dbtp,
            "sample_rate": SETTINGS.sample_rate,
        },
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "WeeklyDispatch/0.1"
    sys_version = ""

    # -- helpers -------------------------------------------------------
    def log_message(self, fmt: str, *args) -> None:  # quieter, structured-ish
        print(f"[serve] {self.address_string()} {fmt % args}")

    def _send(self, status: int, body: bytes, content_type: str, extra: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; media-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'",
        )
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload, status: int = 200) -> None:
        self._send(
            status,
            (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"),
            "application/json; charset=utf-8",
        )

    def _error(self, message: str, status: int = 400) -> None:
        self._json({"error": message}, status)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > MAX_BODY:
            raise DispatchError("Request body too large.")
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise DispatchError(f"Invalid JSON body: {exc}") from exc

    def _serve_file(self, path: Path, *, ctype: str | None = None) -> None:
        if not path.exists() or not path.is_file():
            self._error("Not found", 404)
            return
        ctype = ctype or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        size = path.stat().st_size
        range_header = self.headers.get("Range")
        if range_header and range_header.startswith("bytes=") and ctype.startswith(("audio/", "video/")):
            try:
                start_raw, _, end_raw = range_header[6:].partition("-")
                start = int(start_raw) if start_raw else 0
                end = int(end_raw) if end_raw else size - 1
                start = max(0, min(start, size - 1))
                end = max(start, min(end, size - 1))
            except ValueError:
                return self._error("Invalid Range header", 416)
            with path.open("rb") as handle:
                handle.seek(start)
                chunk = handle.read(end - start + 1)
            self.send_response(206)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(chunk)))
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(chunk)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if ctype.startswith("text/html"):
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; media-src 'self'; img-src 'self' data:; "
                "style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'",
            )
        self.end_headers()
        self.wfile.write(path.read_bytes())

    # -- GET -----------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        query = parse_qs(parsed.query)
        try:
            if path == "/":
                return self._serve_file(WEB_DIR / "audition.html")
            if path == "/dashboard":
                return self._serve_file(WEB_DIR / "dashboard.html")
            if path.startswith("/static/"):
                rel = path[len("/static/") :]
                target = (WEB_DIR / "static" / rel).resolve()
                if WEB_DIR.resolve() not in target.parents and target != WEB_DIR.resolve():
                    return self._error("Forbidden", 403)
                return self._serve_file(target)
            if path == "/api/state":
                return self._json(_state())
            if path == "/api/dashboard":
                return self._json(_dashboard_state())
            if path == "/api/auditions":
                return self._json(list_auditions(blind_shuffle=True))
            if path == "/api/audition":
                audition_id = (query.get("id") or [""])[0]
                return self._json(redacted_audition(find_audition(audition_id)))
            if path == "/api/export":
                fmt = (query.get("format") or ["csv"])[0]
                body, ctype, filename = export_ratings(fmt)
                return self._send(
                    200,
                    body.encode("utf-8"),
                    ctype,
                    {"Content-Disposition": f'attachment; filename="{filename}"'},
                )
            if path.startswith("/media/"):
                return self._serve_media(path)
            if path.startswith("/episode-media/"):
                return self._serve_episode_media(path)
            return self._error("Not found", 404)
        except DispatchError as exc:
            return self._error(str(exc), 404)
        except BrokenPipeError:
            return

    def _serve_episode_media(self, path: str) -> None:
        parts = path[len("/episode-media/") :].split("/")
        if len(parts) < 2:
            return self._error("Not found", 404)
        episode_id, rest = parts[0], Path(*parts[1:])
        base = (EPISODES_DIR / episode_id).resolve()
        if EPISODES_DIR.resolve() not in base.parents:
            return self._error("Forbidden", 403)
        target = (base / rest).resolve()
        if base not in target.parents and target != base:
            return self._error("Forbidden", 403)
        return self._serve_file(target)

    def _serve_media(self, path: str) -> None:
        parts = path[len("/media/") :].split("/")
        if len(parts) < 2:
            return self._error("Not found", 404)
        audition_id, rest = parts[0], Path(*parts[1:])
        base = (AUDITIONS_DIR / audition_id).resolve()
        if AUDITIONS_DIR.resolve() not in base.parents:
            return self._error("Forbidden", 403)
        target = (base / rest).resolve()
        if base not in target.parents and target != base:
            return self._error("Forbidden", 403)
        return self._serve_file(target)

    # -- POST ----------------------------------------------------------
    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        try:
            body = self._body()
            if parsed.path == "/api/audition":
                return self._generate(body)
            if parsed.path == "/api/rating":
                return self._rate(body)
            if parsed.path == "/api/approve":
                return self._approve(body)
            if parsed.path == "/api/reveal":
                return self._reveal(body)
            if parsed.path == "/api/episode/review":
                return self._review_episode(body)
            if parsed.path == "/api/episode/claim":
                return self._review_claim(body)
            return self._error("Not found", 404)
        except DispatchError as exc:
            return self._error(str(exc), 400)
        except Exception as exc:  # pragma: no cover - surfaced to UI
            return self._error(f"Unexpected error: {exc}", 500)

    def _generate(self, body: dict) -> None:
        script = body.get("script") or "short"
        provider_id = body.get("provider") or "kokoro"
        voices = body.get("voices") or {}
        blind = bool(body.get("blind"))
        speed = float(body.get("speed") or 1.0)
        hosts = load_hosts()
        defaults = default_voices(provider_id, hosts)
        for speaker in ("maya", "devon"):
            if not voices.get(speaker):
                if defaults.get(speaker):
                    voices[speaker] = defaults[speaker]
        label = None
        if blind:
            existing = [a for a in list_auditions() if a["blind"] and not a["revealed"]]
            label = chr(ord("A") + min(len(existing), 25))
        manifest = generate_audition(
            script_id=script,
            provider_id=provider_id,
            voices=voices,
            speed=speed,
            blind=blind,
            label=label,
        )
        self._json({"ok": True, "audition": redacted_audition(manifest), "label": label})

    def _rate(self, body: dict) -> None:
        audition_id = body.get("audition_id") or ""
        manifest = find_audition(audition_id)
        scores = body.get("scores") or {}
        with _RATING_WRITE_LOCK:
            record = rate_audition(
                audition_id=audition_id,
                scores=scores,
                reviewer=str(body.get("reviewer") or "local"),
                notes=str(body.get("notes") or ""),
                blind=bool(manifest.get("blind")),
                label=manifest.get("label"),
            )
        self._json({"ok": True, "rating": record})

    def _approve(self, body: dict) -> None:
        with _RATING_WRITE_LOCK:
            record = approve(
                audition_id=body.get("audition_id") or "",
                kind=body.get("kind") or "recording",
                reviewer=str(body.get("reviewer") or "local"),
                notes=str(body.get("notes") or ""),
                checks=body.get("checks") or {},
            )
        self._json({"ok": True, "approval": record})

    def _reveal(self, body: dict) -> None:
        self._json({"ok": True, **reveal(body.get("audition_id") or "")})

    def _review_claim(self, body: dict) -> None:
        directory = (EPISODES_DIR / str(body.get("episode_id") or "")).resolve()
        if EPISODES_DIR.resolve() not in directory.parents:
            return self._error("Forbidden", 403)
        result = review_claim(
            directory,
            claim_id=str(body.get("claim_id") or ""),
            decision=str(body.get("decision") or ""),
            reviewer=str(body.get("reviewer") or "local"),
            note=str(body.get("note") or ""),
        )
        self._json(result)

    def _review_episode(self, body: dict) -> None:
        episode_id = str(body.get("episode_id") or "")
        directory = (EPISODES_DIR / episode_id).resolve()
        if EPISODES_DIR.resolve() not in directory.parents:
            return self._error("Forbidden", 403)
        result = review_episode(
            directory,
            status=str(body.get("status") or ""),
            reviewer=str(body.get("reviewer") or "local"),
            note=str(body.get("note") or ""),
            confirm_audio=bool(body.get("confirm_audio")),
            confirm_visuals=bool(body.get("confirm_visuals")),
            confirm_publication=bool(body.get("confirm_publication")),
        )
        self._json(result)


def serve(*, port: int = 8765, host: str = "127.0.0.1", open_browser: bool = True) -> int:
    if host not in {"127.0.0.1", "localhost", "::1"}:
        print(
            "Refusing to bind outside localhost: this server has no authentication "
            "and exposes review actions.",
        )
        return 2
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}/"
    print(f"The Weekly Dispatch review server: {url}")
    print("Press Ctrl-C to stop. Data never leaves this machine.")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        httpd.server_close()
    return 0
