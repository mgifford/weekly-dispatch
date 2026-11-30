"""Command-line interface (`dispatch`).

Every command is useful without MCP, without a browser and without credentials.
Commands that cost money or download models refuse by default.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path

from . import __version__
from .config import (
    AUDITIONS_DIR,
    EPISODES_DIR,
    ROOT,
    Runtime,
    SETTINGS,
    ensure_dirs,
    load_dotenv,
)
from .util import DispatchError, human_duration, iso, read_json, write_json


# --------------------------------------------------------------------------
# Output helpers
# --------------------------------------------------------------------------
def emit(payload, text: str, runtime: Runtime) -> None:
    if runtime.json_output:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(text)


def _runtime_from(args) -> Runtime:
    return Runtime(
        json_output=getattr(args, "json", False),
        dry_run=getattr(args, "dry_run", False),
        offline=getattr(args, "offline", False),
        allow_download=getattr(args, "allow_download", False),
        allow_cost=getattr(args, "allow_cost", False),
        verbose=getattr(args, "verbose", False),
    )


def _confirm(question: str, runtime: Runtime) -> bool:
    if runtime.dry_run:
        return False
    if not sys.stdin.isatty():
        raise DispatchError(
            f"{question} Refusing in a non-interactive session; pass the explicit flag instead."
        )
    return input(f"{question} [y/N] ").strip().lower() in {"y", "yes"}


# --------------------------------------------------------------------------
# doctor
# --------------------------------------------------------------------------
def cmd_doctor(args, runtime: Runtime) -> int:
    from .doctor import render_doctor, run_doctor

    report = run_doctor(offline=runtime.offline, check_network=not args.no_network)
    if runtime.json_output:
        print(json.dumps(report.as_dict(), indent=2))
    else:
        print(render_doctor(report))
    if args.strict and not report.ok:
        return 1
    return 0


# --------------------------------------------------------------------------
# providers / voices
# --------------------------------------------------------------------------
def cmd_providers_list(args, runtime: Runtime) -> int:
    from .providers import all_infos, load_provider

    rows = []
    for info in all_infos():
        status = None
        if not args.no_status:
            try:
                status = load_provider(info.id, runtime=runtime).status()
            except Exception as exc:  # pragma: no cover - defensive
                status = None
                info = info  # keep info
                status_reason = str(exc)
            else:
                status_reason = status.reason
        else:
            status_reason = ""
        rows.append(
            {
                **info.as_dict(),
                "available": bool(status.available) if status else None,
                "status": status_reason,
            }
        )
    if runtime.json_output:
        print(json.dumps(rows, indent=2))
        return 0
    print(f"{'id':<12} {'kind':<7} {'impl':<5} {'ready':<6} name")
    for row in rows:
        ready = "yes" if row["available"] else ("no" if row["available"] is False else "?")
        print(
            f"{row['id']:<12} {row['kind']:<7} {str(row['implemented']):<5} {ready:<6} {row['name']}"
        )
        if row["status"] and not row["available"]:
            print(f"{'':<12} └ {row['status']}")
    return 0


def cmd_providers_inspect(args, runtime: Runtime) -> int:
    from .providers import find_info, load_provider

    info = find_info(args.provider)
    provider = load_provider(args.provider, runtime=runtime)
    status = provider.status()
    voices = provider.voices() if args.voices else []
    payload = {
        "info": info.as_dict(),
        "status": status.as_dict(),
        "voices": [v.as_dict() for v in voices],
    }
    if runtime.json_output:
        print(json.dumps(payload, indent=2))
        return 0
    print(f"{info.name} ({info.id})")
    print(f"  kind:        {info.kind.value}")
    print(f"  implemented: {info.implemented}")
    print(f"  model:       {info.model or '—'}")
    print(f"  size:        {f'{info.model_size_mb:.0f} MB' if info.model_size_mb else '—'}")
    print(f"  code:        {info.code_license}")
    print(f"  weights:     {info.weights_license or '—'}")
    print(f"  voices:      {info.voice_license or '—'}")
    print(f"  docs:        {info.docs_url or '—'}")
    print(f"  status:      {'READY' if status.available else 'UNAVAILABLE'} — {status.reason}")
    if info.env_vars:
        print(f"  env:         {', '.join(info.env_vars)}")
    print("  capabilities:")
    for cap in sorted(c.value for c in info.capabilities):
        print(f"    ✓ {cap}")
    print("  not supported (declared):")
    for cap, reason in sorted(info.unsupported.items()):
        print(f"    ✗ {cap}: {reason}")
    if voices:
        print(f"  voice catalog ({len(voices)}):")
        for voice in voices[:40]:
            grade = f" [{voice.grade}]" if voice.grade else ""
            print(f"    {voice.id:<22} {voice.locale:<6} {voice.gender or '':<7}{grade}")
        if len(voices) > 40:
            print(f"    … {len(voices) - 40} more")
    return 0


def cmd_providers_install(args, runtime: Runtime) -> int:
    from .providers.kokoro_mlx import MODEL_FILE, MODEL_ID, MODEL_SIZE_MB, _model_cache_dir

    if args.provider != "kokoro":
        raise DispatchError(
            f"Automatic installation is implemented only for kokoro (requested {args.provider})."
        )
    existing = list(_model_cache_dir().glob(f"snapshots/*/{MODEL_FILE}"))
    if existing:
        print(f"Kokoro is already cached: {existing[0]}")
        return 0
    if not runtime.allow_download and not SETTINGS.allow_model_download:
        raise DispatchError(
            f"Kokoro needs about {MODEL_SIZE_MB:.0f} MB of weights. "
            "Review the size, then re-run with --allow-download (or set DISPATCH_ALLOW_MODEL_DOWNLOAD=1)."
        )
    if runtime.dry_run:
        print(f"Would download {MODEL_ID} (~{MODEL_SIZE_MB:.0f} MB) to {_model_cache_dir()}.")
        return 0
    from huggingface_hub import snapshot_download

    print(f"Downloading {MODEL_ID} (~{MODEL_SIZE_MB:.0f} MB)…")
    started = time.perf_counter()
    path = snapshot_download(
        repo_id=MODEL_ID,
        allow_patterns=["*.json", "*.safetensors", "voices/*", "*.md"],
    )
    elapsed = time.perf_counter() - started
    size = sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file())
    print(f"Done in {human_duration(elapsed)}: {path} ({size / 1e6:.0f} MB)")
    return 0


def cmd_voices_list(args, runtime: Runtime) -> int:
    from .providers import load_provider, provider_ids

    wanted = [args.provider] if args.provider else provider_ids()
    rows = []
    for provider_id in wanted:
        try:
            provider = load_provider(provider_id, runtime=runtime)
            if not provider.status().available and not args.provider:
                continue
            for voice in provider.voices():
                if args.locale and not voice.locale.lower().startswith(args.locale.lower()):
                    continue
                rows.append(voice.as_dict())
        except Exception as exc:
            if args.provider:
                raise
            continue
    if runtime.json_output:
        print(json.dumps(rows, indent=2))
        return 0
    print(f"{'provider':<12} {'voice':<30} {'locale':<7} {'gender':<7} grade")
    for row in rows:
        print(
            f"{row['provider']:<12} {row['id']:<30} {row['locale'] or '':<7} "
            f"{row['gender'] or '':<7} {row['grade'] or ''}"
        )
    return 0


# --------------------------------------------------------------------------
# Auditions
# --------------------------------------------------------------------------
def _parse_voice_args(values: list[str] | None) -> dict[str, str]:
    mapping = {}
    for item in values or []:
        if "=" not in item:
            raise DispatchError(f"--voice expects speaker=voice_id (got '{item}')")
        speaker, _, voice = item.partition("=")
        mapping[speaker.strip()] = voice.strip()
    return mapping


def cmd_audition_generate(args, runtime: Runtime) -> int:
    from .audition import default_voices, generate_audition, load_hosts, load_pronunciations, load_script

    script = load_script(args.script)
    hosts = load_hosts()
    voices = default_voices(args.provider, hosts)
    voices.update(_parse_voice_args(args.voice))
    pron = load_pronunciations(args.pronunciations)
    if runtime.dry_run:
        print(
            f"Would generate '{script['title']}' with {args.provider} "
            f"voices {voices} at {args.speed}× into {AUDITIONS_DIR}"
        )
        return 0
    manifest = generate_audition(
        script_id=args.script,
        provider_id=args.provider,
        voices=voices,
        speed=args.speed,
        blind=args.blind,
        pronunciations=pron,
        runtime=runtime,
        use_cache=not args.no_cache,
        do_master=not args.no_master,
    )
    text = [
        f"Audition {manifest['id']}",
        f"  provider: {manifest['provider_name']} ({manifest['model']})",
        f"  voices:   {', '.join(f'{k}={v}' for k, v in manifest['voices'].items())}",
        f"  duration: {manifest['duration_s']:.1f}s  target {manifest.get('target_duration_s') or '—'}s",
        f"  timing:   {manifest['timing_source']}",
        f"  cache:    {manifest['cache']['hits']} hit(s), {manifest['cache']['misses']} miss(es)",
        f"  audio:    {manifest['audio']['mp3']}",
        f"  master:   {manifest['audio']['master_wav']}",
        f"  loudness: {manifest.get('loudness')}",
    ]
    if manifest.get("warnings"):
        text.append("  warnings: " + "; ".join(manifest["warnings"]))
    if not manifest["publishable"]:
        text.append("  NOT PUBLISHABLE (mock/experimental or unconsented recording).")
    emit(manifest, "\n".join(text), runtime)
    return 0


def cmd_audition_list(args, runtime: Runtime) -> int:
    from .audition import list_auditions

    rows = list_auditions()
    if runtime.json_output:
        print(json.dumps(rows, indent=2))
        return 0
    if not rows:
        print("No auditions yet. Run `dispatch audition generate --script short --provider kokoro`.")
        return 0
    for row in rows:
        who = row["provider_name"] if not (row["blind"] and not row["revealed"]) else "BLIND"
        voices = ", ".join(f"{k}:{v}" for k, v in (row.get("voices") or {}).items())
        print(f"{row['id']}  {row['duration_s']:5.1f}s  {who}  {voices}")
    return 0


def cmd_audition_compare(args, runtime: Runtime) -> int:
    from .audition import default_voices, generate_audition, list_auditions, list_scripts, load_hosts

    if args.audition:
        rows = [r for r in list_auditions() if r["id"] in set(args.audition)]
        if not rows:
            raise DispatchError("No matching auditions.")
        if runtime.json_output:
            print(json.dumps(rows, indent=2))
            return 0
        print(f"{'id':<44} {'provider':<12} {'dur':>6} {'gen':>7} {'rtf':>6} {'timing':<10}")
        for row in rows:
            resources = row.get("resources") or {}
            print(
                f"{row['id']:<44} {row['provider']:<12} {row['duration_s']:>5.1f}s "
                f"{row.get('generation_s') or 0:>6.1f}s {resources.get('rtf') or 0:>6.2f} "
                f"{row['timing_source']:<10}"
            )
        return 0

    hosts = load_hosts()
    scripts = list_scripts()
    script_ids = [s["id"] for s in scripts]
    if args.script not in script_ids:
        raise DispatchError(f"Unknown script '{args.script}'.")
    results = []
    for provider_id in [p.strip() for p in args.providers.split(",") if p.strip()]:
        voices = default_voices(provider_id, hosts)
        if not voices:
            print(f"skip {provider_id}: no default voices for both hosts", file=sys.stderr)
            continue
        if runtime.dry_run:
            print(f"Would generate {args.script} with {provider_id} {voices}")
            continue
        manifest = generate_audition(
            script_id=args.script,
            provider_id=provider_id,
            voices=voices,
            blind=True,
            runtime=runtime,
            use_cache=not args.no_cache,
            do_master=not args.no_master,
        )
        results.append(manifest)
        print(f"generated {manifest['id']} ({manifest['duration_s']:.1f}s)")
    if runtime.json_output:
        print(json.dumps(results, indent=2))
    elif results:
        print("\nOpen the blind comparison UI:")
        print("  dispatch audition serve")
    return 0


def cmd_audition_rate(args, runtime: Runtime) -> int:
    from .audition import RATING_KEYS, rate_audition

    scores = {key: getattr(args, key) for key in RATING_KEYS}
    if runtime.dry_run:
        print(f"Would rate {args.audition}: {scores}")
        return 0
    record = rate_audition(
        audition_id=args.audition,
        scores=scores,
        reviewer=args.reviewer,
        notes=args.notes or "",
        blind=args.blind,
    )
    print(f"Recorded rating for {args.audition} (mean {record['mean']}).")
    return 0


def cmd_audition_approve(args, runtime: Runtime) -> int:
    from .audition import approve

    checks = {
        "listened": args.confirm_listened,
        "pronunciation": args.confirm_pronunciation,
        "captions": args.confirm_captions,
    }
    if runtime.dry_run:
        print(f"Would approve {args.kind} for {args.audition}")
        return 0
    record = approve(
        audition_id=args.audition,
        kind=args.kind,
        reviewer=args.reviewer,
        notes=args.notes or "",
        checks=checks,
    )
    print(f"Approved {record['kind']} for {record['audition_id']} by {record['reviewer']}.")
    return 0


def cmd_audition_export(args, runtime: Runtime) -> int:
    from .audition import export_ratings

    body, _, filename = export_ratings(args.format)
    if args.out:
        Path(args.out).write_text(body, encoding="utf-8")
        print(f"Wrote {args.out}")
    else:
        if args.format == "csv":
            print(body, end="")
        else:
            print(body, end="")
    return 0


def cmd_audition_serve(args, runtime: Runtime) -> int:
    from .server import serve

    return serve(port=args.port, open_browser=not args.no_open, host=args.host)


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------
def cmd_data_fetch(args, runtime: Runtime) -> int:
    from .data.dailydap import DailyDAPAdapter

    adapter = DailyDAPAdapter(runtime=runtime)
    if args.date:
        report = adapter.get_report(args.date)
        print(f"{report['run_date']}: {report['url_counts']} status={report.get('report_status')}")
        return 0
    windows = adapter.get_available_reporting_windows(
        start=args.start, end=args.end, days=args.days
    )
    for window in windows:
        print(f"{window['date']}  {window.get('run_id', '')}  {window.get('report_path', '')}")
    return 0


def cmd_data_validate(args, runtime: Runtime) -> int:
    from .data.dailydap import DailyDAPAdapter

    adapter = DailyDAPAdapter(runtime=runtime)
    result = adapter.validate_cached()
    emit(result, json.dumps(result, indent=2), runtime)
    return 0 if result.get("ok") else 1


# --------------------------------------------------------------------------
# Stories / episodes
# --------------------------------------------------------------------------
def cmd_stories_generate(args, runtime: Runtime) -> int:
    from .data.aggregate import build_weekly_evidence
    from .data.stories import generate_story_candidates

    evidence = build_weekly_evidence(runtime=runtime, end=args.end, days=args.days, start=args.start)
    candidates = generate_story_candidates(evidence)
    if args.out:
        write_json(Path(args.out), {"evidence": evidence, "stories": candidates})
        print(f"Wrote {args.out}")
    if runtime.json_output:
        print(json.dumps(candidates, indent=2))
        return 0
    print(f"Weekly evidence: {evidence['coverage']}")
    for story in candidates:
        print(
            f"{story['rank']:>2}. [{story['confidence']}] {story['title']} "
            f"({story['id']}) — score {story['score']}"
        )
    return 0


def cmd_episode_draft(args, runtime: Runtime) -> int:
    from .editorial.episode import draft_episode

    episode = draft_episode(
        end=args.end,
        days=args.days,
        start=args.start,
        theme=args.theme,
        runtime=runtime,
        writer=args.writer,
        out_dir=Path(args.out) if args.out else None,
    )
    if runtime.json_output:
        print(json.dumps(episode, indent=2, default=str))
    else:
        print(f"Episode {episode['id']} drafted at {episode.get('_path', '(not written)')}")
        print(f"  theme: {episode['editorial']['theme']}")
        print(f"  turns: {len(episode['dialogue']['turns'])}  words: {episode['dialogue']['word_count']}")
        print(f"  claims: {episode['claims']['count']} ({episode['claims']['verified']} verified)")
        print(f"  lint: {episode['lint']['counts']}")
        print(f"  review: {episode['review']['status']}")
    return 0


def cmd_episode_review(args, runtime: Runtime) -> int:
    from .editorial.episode import review_episode

    overrides = []
    for spec in args.override or []:
        parts = spec.split("|", 2)
        if len(parts) != 3:
            raise DispatchError("--override expects CODE|TURN_ID|REASON")
        overrides.append(
            {"code": parts[0], "turn_id": parts[1] or None, "reason": parts[2],
             "reviewer": args.reviewer, "at": iso()}
        )
    if runtime.dry_run:
        print(f"Would set {args.episode} review status to {args.status}")
        return 0
    result = review_episode(
        Path(args.episode),
        status=args.status,
        reviewer=args.reviewer,
        note=args.note or "",
        overrides=overrides,
        confirm_audio=args.confirm_audio,
        confirm_visuals=args.confirm_visuals,
        confirm_publication=args.confirm_publication,
    )
    emit(result, json.dumps(result, indent=2), runtime)
    return 0


def cmd_episode_claim(args, runtime: Runtime) -> int:
    from .editorial.episode import review_claim

    if runtime.dry_run:
        print(f"Would set claim {args.claim} in {args.episode} to {args.decision}")
        return 0
    result = review_claim(
        Path(args.episode),
        claim_id=args.claim,
        decision=args.decision,
        reviewer=args.reviewer,
        note=args.note or "",
    )
    emit(result, json.dumps(result, indent=2), runtime)
    return 0


def cmd_episode_validate(args, runtime: Runtime) -> int:
    from .editorial.episode import validate_episode_path

    result = validate_episode_path(Path(args.episode))
    emit(result, json.dumps(result, indent=2), runtime)
    return 0 if result["ok"] else 1


# --------------------------------------------------------------------------
# Audio
# --------------------------------------------------------------------------
def cmd_audio_generate(args, runtime: Runtime) -> int:
    from .editorial.episode import generate_episode_audio

    result = generate_episode_audio(
        Path(args.episode),
        runtime=runtime,
        provider_id=args.provider,
        use_cache=not args.no_cache,
        regenerate=args.regenerate or [],
    )
    emit(result, json.dumps(result, indent=2), runtime)
    return 0


def cmd_audio_master(args, runtime: Runtime) -> int:
    from .audio.master import master

    music = Path(args.music) if args.music else None
    provenance = (
        {"license": args.music_license, "source": args.music_source}
        if args.music_license
        else None
    )
    result = master(
        Path(args.input),
        Path(args.out) if args.out else Path(args.input).parent,
        music=music,
        music_provenance=provenance,
    )
    emit(result.as_dict(), json.dumps(result.as_dict(), indent=2), runtime)
    return 0


def cmd_audio_review(args, runtime: Runtime) -> int:
    from .audio.master import analyze_clipping, measure_loudness
    from .util import probe_audio

    path = Path(args.audio)
    loudness = measure_loudness(path)
    clipping = analyze_clipping(path)
    info = probe_audio(path)
    result = {
        "path": str(path),
        "duration_s": info.duration_s,
        "loudness": loudness.as_dict(),
        "clipping": clipping,
    }
    text = [
        f"{path.name}: {human_duration(info.duration_s)}",
        f"  integrated: {loudness.integrated_lufs} LUFS (target {SETTINGS.target_lufs})",
        f"  true peak:  {loudness.true_peak_dbtp} dBTP (target < -1)",
        f"  LRA:        {loudness.lra_lu} LU",
        f"  clipping:   {clipping['clipped_samples']} samples",
    ]
    emit(result, "\n".join(text), runtime)
    return 0


def cmd_captions_generate(args, runtime: Runtime) -> int:
    from .audio.captions import build_cues, write_captions
    from .util import read_json

    timings_path = Path(args.timings)
    timings = read_json(timings_path)
    if not timings:
        raise DispatchError(f"No timings at {timings_path}")
    cues = build_cues(timings["turns"])
    config = read_json(Path(args.episode) / "episode.json", {}) if args.episode else {}
    out = Path(args.out) if args.out else timings_path.parent.parent / "captions"
    result = write_captions(
        cues,
        out,
        title=config.get("publication", {}).get("title", "The Weekly Dispatch"),
        timing_source=timings.get("timing_source", "estimated"),
        warnings=timings.get("warnings", []),
    )
    emit(result, json.dumps(result, indent=2), runtime)
    return 0


# --------------------------------------------------------------------------
# Storyboard / render / resources / clean / mcp
# --------------------------------------------------------------------------
def cmd_storyboard_generate(args, runtime: Runtime) -> int:
    from .render.storyboard import generate_storyboard

    result = generate_storyboard(Path(args.episode))
    emit(result, json.dumps(result, indent=2, default=str), runtime)
    return 0


def cmd_render_preview(args, runtime: Runtime) -> int:
    from .render.video import render_episode

    result = render_episode(Path(args.episode), preview=True, runtime=runtime)
    emit(result, json.dumps(result, indent=2, default=str), runtime)
    return 0


def cmd_render_final(args, runtime: Runtime) -> int:
    from .render.video import render_episode

    result = render_episode(
        Path(args.episode),
        preview=False,
        captions=not args.clean,
        runtime=runtime,
    )
    emit(result, json.dumps(result, indent=2, default=str), runtime)
    return 0


def cmd_resources_report(args, runtime: Runtime) -> int:
    from .resources import resource_report

    result = resource_report()
    if runtime.json_output:
        print(json.dumps(result, indent=2))
        return 0
    print(f"Resource measurements ({result['entries']} entries)")
    for key, value in result["totals"].items():
        print(f"  {key:<28} {value}")
    print("\nBy stage:")
    for stage, stats in result["by_stage"].items():
        print(f"  {stage:<22} n={stats['count']:<3} wall={stats['wall_s']:.1f}s audio={stats['audio_s']:.1f}s")
    if result.get("notes"):
        print("\n" + "\n".join(f"- {note}" for note in result["notes"]))
    return 0


def cmd_clean(args, runtime: Runtime) -> int:
    from .audition import clean

    result = clean(dry_run=runtime.dry_run)
    emit(result, json.dumps(result, indent=2), runtime)
    return 0


def cmd_mcp_serve(args, runtime: Runtime) -> int:
    from .mcp_server import serve_stdio

    return serve_stdio(read_only=not args.allow_mutations)


# --------------------------------------------------------------------------
# Parser
# --------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dispatch",
        description="The Weekly Dispatch — audio-first, evidence-backed animated news production.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--json", action="store_true", help="machine-readable JSON output")
    parser.add_argument("--dry-run", action="store_true", help="describe without doing")
    parser.add_argument("--offline", action="store_true", help="use only cached data/models")
    parser.add_argument("--allow-download", action="store_true", help="allow model downloads")
    parser.add_argument("--allow-cost", action="store_true", help="allow paid provider calls above the guard")
    parser.add_argument("--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="check hardware, dependencies, models and configuration")
    doctor.add_argument("--strict", action="store_true")
    doctor.add_argument("--no-network", action="store_true")
    doctor.set_defaults(func=cmd_doctor)

    providers = sub.add_parser("providers", help="inspect speech providers")
    providers_sub = providers.add_subparsers(dest="providers_command", required=True)
    p_list = providers_sub.add_parser("list")
    p_list.add_argument("--no-status", action="store_true")
    p_list.set_defaults(func=cmd_providers_list)
    p_inspect = providers_sub.add_parser("inspect")
    p_inspect.add_argument("provider")
    p_inspect.add_argument("--voices", action="store_true")
    p_inspect.set_defaults(func=cmd_providers_inspect)
    p_install = providers_sub.add_parser("install")
    p_install.add_argument("provider")
    # Also accept the documented form `dispatch providers install kokoro
    # --allow-download`, not only the global flag before the subcommand.
    p_install.add_argument("--allow-download", action="store_true", default=argparse.SUPPRESS)
    p_install.set_defaults(func=cmd_providers_install)

    voices = sub.add_parser("voices", help="list voices")
    voices_sub = voices.add_subparsers(dest="voices_command", required=True)
    v_list = voices_sub.add_parser("list")
    v_list.add_argument("--provider")
    v_list.add_argument("--locale")
    v_list.set_defaults(func=cmd_voices_list)

    audition = sub.add_parser("audition", help="generate, compare and approve auditions")
    audition_sub = audition.add_subparsers(dest="audition_command", required=True)

    a_gen = audition_sub.add_parser("generate")
    a_gen.add_argument("--script", required=True)
    a_gen.add_argument("--provider", default="kokoro")
    a_gen.add_argument("--voice", action="append", help="speaker=voice_id, repeatable")
    a_gen.add_argument("--speed", type=float, default=1.0)
    a_gen.add_argument("--blind", action="store_true")
    a_gen.add_argument("--no-master", action="store_true")
    a_gen.add_argument("--no-cache", action="store_true")
    a_gen.add_argument("--pronunciations")
    a_gen.set_defaults(func=cmd_audition_generate)

    a_list = audition_sub.add_parser("list")
    a_list.set_defaults(func=cmd_audition_list)

    a_compare = audition_sub.add_parser("compare")
    a_compare.add_argument("--script", default="short")
    a_compare.add_argument("--providers", default="kokoro,edge")
    a_compare.add_argument("--audition", action="append")
    a_compare.add_argument("--no-master", action="store_true")
    a_compare.add_argument("--no-cache", action="store_true")
    a_compare.set_defaults(func=cmd_audition_compare)

    a_rate = audition_sub.add_parser("rate")
    a_rate.add_argument("--audition", required=True)
    a_rate.add_argument("--reviewer", default="local")
    a_rate.add_argument("--notes")
    a_rate.add_argument("--blind", action="store_true")
    from .audition import RATING_KEYS

    for key in RATING_KEYS:
        a_rate.add_argument(f"--{key.replace('_', '-')}", dest=key, type=int, required=True,
                            metavar="1-5")
    a_rate.set_defaults(func=cmd_audition_rate)

    a_approve = audition_sub.add_parser("approve")
    a_approve.add_argument("--audition", required=True)
    a_approve.add_argument("--kind", choices=["voice_pairing", "recording"], required=True)
    a_approve.add_argument("--reviewer", default="local")
    a_approve.add_argument("--notes")
    a_approve.add_argument("--confirm-listened", action="store_true")
    a_approve.add_argument("--confirm-pronunciation", action="store_true")
    a_approve.add_argument("--confirm-captions", action="store_true")
    a_approve.set_defaults(func=cmd_audition_approve)

    a_export = audition_sub.add_parser("export")
    a_export.add_argument("--format", choices=["json", "csv"], default="json")
    a_export.add_argument("--out")
    a_export.set_defaults(func=cmd_audition_export)

    a_serve = audition_sub.add_parser("serve")
    a_serve.add_argument("--port", type=int, default=8765)
    a_serve.add_argument("--host", default="127.0.0.1")
    a_serve.add_argument("--no-open", action="store_true")
    a_serve.set_defaults(func=cmd_audition_serve)

    data = sub.add_parser("data", help="Daily DAP read-only data adapter")
    data_sub = data.add_subparsers(dest="data_command", required=True)
    d_fetch = data_sub.add_parser("fetch")
    d_fetch.add_argument("--date")
    d_fetch.add_argument("--start")
    d_fetch.add_argument("--end")
    d_fetch.add_argument("--days", type=int, default=7)
    d_fetch.set_defaults(func=cmd_data_fetch)
    d_validate = data_sub.add_parser("validate")
    d_validate.set_defaults(func=cmd_data_validate)

    stories = sub.add_parser("stories", help="candidate stories from weekly evidence")
    stories_sub = stories.add_subparsers(dest="stories_command", required=True)
    s_gen = stories_sub.add_parser("generate")
    s_gen.add_argument("--start")
    s_gen.add_argument("--end")
    s_gen.add_argument("--days", type=int, default=7)
    s_gen.add_argument("--out")
    s_gen.set_defaults(func=cmd_stories_generate)

    episode = sub.add_parser("episode", help="draft and validate episodes")
    episode_sub = episode.add_subparsers(dest="episode_command", required=True)
    e_draft = episode_sub.add_parser("draft")
    e_draft.add_argument("--start")
    e_draft.add_argument("--end")
    e_draft.add_argument("--days", type=int, default=7)
    e_draft.add_argument("--theme")
    e_draft.add_argument("--writer", choices=["deterministic", "llm"], default="deterministic")
    e_draft.add_argument("--out")
    e_draft.set_defaults(func=cmd_episode_draft)
    e_claim = episode_sub.add_parser("claim")
    e_claim.add_argument("episode")
    e_claim.add_argument("--claim", required=True)
    e_claim.add_argument("--decision", required=True, choices=["approved", "rejected", "pending"])
    e_claim.add_argument("--reviewer", default="local")
    e_claim.add_argument("--note")
    e_claim.set_defaults(func=cmd_episode_claim)
    e_validate = episode_sub.add_parser("validate")
    e_validate.add_argument("episode")
    e_validate.set_defaults(func=cmd_episode_validate)
    e_review = episode_sub.add_parser("review")
    e_review.add_argument("episode")
    e_review.add_argument("--status", required=True,
        choices=["draft", "audio_ready", "audio_approved", "preview_ready", "visual_ready", "published", "blocked"])
    e_review.add_argument("--reviewer", default="local")
    e_review.add_argument("--note")
    e_review.add_argument("--override", action="append", metavar="CODE|TURN|REASON")
    e_review.add_argument("--confirm-audio", action="store_true")
    e_review.add_argument("--confirm-visuals", action="store_true")
    e_review.add_argument("--confirm-publication", action="store_true")
    e_review.set_defaults(func=cmd_episode_review)

    audio = sub.add_parser("audio", help="generate and master episode audio")
    audio_sub = audio.add_subparsers(dest="audio_command", required=True)
    au_gen = audio_sub.add_parser("generate")
    au_gen.add_argument("episode")
    au_gen.add_argument("--provider")
    au_gen.add_argument("--no-cache", action="store_true")
    au_gen.add_argument("--regenerate", action="append")
    au_gen.set_defaults(func=cmd_audio_generate)
    au_master = audio_sub.add_parser("master")
    au_master.add_argument("input")
    au_master.add_argument("--out")
    au_master.add_argument("--music")
    au_master.add_argument("--music-license")
    au_master.add_argument("--music-source")
    au_master.set_defaults(func=cmd_audio_master)
    au_review = audio_sub.add_parser("review")
    au_review.add_argument("audio")
    au_review.set_defaults(func=cmd_audio_review)

    captions = sub.add_parser("captions", help="generate VTT/SRT captions")
    captions_sub = captions.add_subparsers(dest="captions_command", required=True)
    c_gen = captions_sub.add_parser("generate")
    c_gen.add_argument("--timings", required=True)
    c_gen.add_argument("--episode")
    c_gen.add_argument("--out")
    c_gen.set_defaults(func=cmd_captions_generate)

    storyboard = sub.add_parser("storyboard", help="plan scenes")
    storyboard_sub = storyboard.add_subparsers(dest="storyboard_command", required=True)
    sb_gen = storyboard_sub.add_parser("generate")
    sb_gen.add_argument("episode")
    sb_gen.set_defaults(func=cmd_storyboard_generate)

    render = sub.add_parser("render", help="render video")
    render_sub = render.add_subparsers(dest="render_command", required=True)
    r_prev = render_sub.add_parser("preview")
    r_prev.add_argument("episode")
    r_prev.set_defaults(func=cmd_render_preview)
    r_final = render_sub.add_parser("final")
    r_final.add_argument("episode")
    r_final.add_argument("--clean", action="store_true")
    r_final.set_defaults(func=cmd_render_final)

    resources = sub.add_parser("resources", help="resource accounting")
    resources_sub = resources.add_subparsers(dest="resources_command", required=True)
    r_report = resources_sub.add_parser("report")
    r_report.set_defaults(func=cmd_resources_report)

    clean = sub.add_parser("clean", help="remove caches (never evidence or masters)")
    clean.add_argument("--all", action="store_true")
    clean.set_defaults(func=cmd_clean)

    mcp = sub.add_parser("mcp", help="optional read-only MCP server")
    mcp_sub = mcp.add_subparsers(dest="mcp_command", required=True)
    m_serve = mcp_sub.add_parser("serve")
    m_serve.add_argument("--allow-mutations", action="store_true")
    m_serve.set_defaults(func=cmd_mcp_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    ensure_dirs()
    parser = build_parser()
    args = parser.parse_args(argv)
    runtime = _runtime_from(args)
    try:
        return args.func(args, runtime) or 0
    except DispatchError as exc:
        if runtime.json_output:
            print(json.dumps({"error": str(exc), "type": type(exc).__name__}, indent=2))
        else:
            print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    except Exception as exc:  # pragma: no cover - unexpected
        if runtime.verbose:
            traceback.print_exc()
        else:
            print(f"unexpected error: {exc}\n(run with --verbose for a traceback)", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
