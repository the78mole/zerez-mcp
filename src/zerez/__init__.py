"""Python-Client für das ZEREZ-Register (Zentrales Register für Einheiten- und Komponentenzertifikate)."""

from .client import DEFAULT_BASE_URL, Page, ZerezClient, ZerezError

__all__ = ["DEFAULT_BASE_URL", "Page", "ZerezClient", "ZerezError"]
__version__ = "0.1.0"
