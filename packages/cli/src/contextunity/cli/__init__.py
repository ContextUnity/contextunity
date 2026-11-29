"""ContextUnity CLI — unified local development interface."""

import importlib.metadata

try:
    __version__ = importlib.metadata.version("contextunity-cli")
except importlib.metadata.PackageNotFoundError:
    __version__ = "0.6.0"
