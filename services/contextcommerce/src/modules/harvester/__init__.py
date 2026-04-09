"""
Harvester Module — vendor data import.

Pipeline (via gRPC):
1. Fetch from external source (HTTP, FTP, email)
2. Transform using supplier-specific logic
3. Save to catalog
"""

from .activities import (
    fetch_vendor_data,
    save_to_catalog,
    transform_raw_data,
)
from .workflow import run_harvest

__all__ = [
    "run_harvest",
    "fetch_vendor_data",
    "transform_raw_data",
    "save_to_catalog",
]
