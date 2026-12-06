"""Hexagonal Ports (Protocol interfaces) at every external integration boundary.

Architecture rule:
- ``shared.ports`` may import ONLY Python stdlib and ``shared.contracts``.
- Concrete implementations live under ``shared.adapters``.
"""

from shared.ports.ai_provider import (
    AIProviderPort,
    ArticleScriptGeneratorPort,
    VideoScriptGeneratorPort,
)
from shared.ports.asset_repository import AssetStoragePort, ProductionJobRepositoryPort
from shared.ports.image_search import ImageSearchPort, StockMediaPort
from shared.ports.metrics_provider import MetricsProviderPort, PerformanceStorePort
from shared.ports.notifier import NotifierPort
from shared.ports.publisher import DriveUploadPort, SheetPublisherPort, SocialPublisherPort
from shared.ports.renderer import PreviewRendererPort, VideoRendererPort
from shared.ports.voice_provider import TranscriptionPort, VoiceSynthesisPort

__all__ = [
    "AIProviderPort",
    "ArticleScriptGeneratorPort",
    "AssetStoragePort",
    "DriveUploadPort",
    "ImageSearchPort",
    "MetricsProviderPort",
    "NotifierPort",
    "PerformanceStorePort",
    "PreviewRendererPort",
    "ProductionJobRepositoryPort",
    "SheetPublisherPort",
    "SocialPublisherPort",
    "StockMediaPort",
    "TranscriptionPort",
    "VideoRendererPort",
    "VideoScriptGeneratorPort",
    "VoiceSynthesisPort",
]
