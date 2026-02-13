"""
Channel Adapters for Sync Module.

Each adapter handles sync to a specific e-commerce platform.
"""

from .horoshop import HoroshopAdapter

__all__ = ["HoroshopAdapter"]
