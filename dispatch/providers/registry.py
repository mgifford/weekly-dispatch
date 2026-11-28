"""Provider registry with lazy imports.

Modules are imported only when a provider is actually inspected or used, so
`dispatch --help` never pays the cost of loading MLX or Torch.
"""

from __future__ import annotations

import importlib
from typing import Iterable

from ..config import Runtime
from ..util import DispatchError, ProviderUnavailable
from .base import ProviderInfo, SpeechProvider

# id -> (module, class). Adding a provider should be a one-line change here.
REGISTRY: dict[str, tuple[str, str]] = {
    "kokoro": ("dispatch.providers.kokoro_mlx", "KokoroProvider"),
    "edge": ("dispatch.providers.edge_tts", "EdgeTTSProvider"),
    "openai": ("dispatch.providers.cloud", "OpenAIProvider"),
    "elevenlabs": ("dispatch.providers.cloud", "ElevenLabsProvider"),
    "azure": ("dispatch.providers.cloud", "AzureProvider"),
    "recorded": ("dispatch.providers.recorded", "RecordedProvider"),
    "mock": ("dispatch.providers.mock", "MockProvider"),
    "pocket": ("dispatch.providers.experimental", "PocketTTSProvider"),
    "chatterbox": ("dispatch.providers.experimental", "ChatterboxProvider"),
    "dia": ("dispatch.providers.experimental", "DiaProvider"),
    "sesame": ("dispatch.providers.experimental", "SesameProvider"),
    "mlx": ("dispatch.providers.experimental", "GenericMLXProvider"),
}

# Presentation order: implemented local, implemented optional, human, mock, planned.
ORDER = [
    "kokoro", "edge", "openai", "elevenlabs", "azure",
    "recorded", "mock", "pocket", "chatterbox", "dia", "sesame", "mlx",
]


def provider_ids() -> list[str]:
    return [pid for pid in ORDER if pid in REGISTRY] + sorted(set(REGISTRY) - set(ORDER))


def _load_class(provider_id: str) -> type[SpeechProvider]:
    if provider_id not in REGISTRY:
        raise DispatchError(
            f"Unknown provider '{provider_id}'. Known providers: {', '.join(provider_ids())}"
        )
    module_name, class_name = REGISTRY[provider_id]
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise ProviderUnavailable(
            f"Provider '{provider_id}' could not be imported: {exc}. "
            f"Install its optional dependencies (see `dispatch doctor`)."
        ) from exc
    return getattr(module, class_name)


def load_provider(provider_id: str, runtime: Runtime | None = None) -> SpeechProvider:
    cls = _load_class(provider_id)
    return cls(runtime=runtime)


def all_infos(runtime: Runtime | None = None) -> list[ProviderInfo]:
    infos: list[ProviderInfo] = []
    for provider_id in provider_ids():
        try:
            infos.append(_load_class(provider_id).INFO)
        except Exception as exc:  # pragma: no cover - defensive
            infos.append(
                ProviderInfo(
                    id=provider_id,
                    name=provider_id,
                    kind=__import__("dispatch.providers.base", fromlist=["ProviderKind"]).ProviderKind.REMOTE,
                    description=f"Unavailable: {exc}",
                    code_license="unknown",
                    implemented=False,
                )
            )
    return infos


def find_info(provider_id: str) -> ProviderInfo:
    for info in all_infos():
        if info.id == provider_id:
            return info
    raise DispatchError(f"Unknown provider '{provider_id}'")


def capability_matrix(provider_ids_subset: Iterable[str] | None = None) -> dict:
    infos = all_infos()
    if provider_ids_subset:
        wanted = set(provider_ids_subset)
        infos = [i for i in infos if i.id in wanted]
    return {info.id: info.as_dict() for info in infos}
