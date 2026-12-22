"""Static repository scanner.

Repository code is never cloned, extracted, imported or executed. The scanner reads the file listing and a
limited set of manifests through the GitHub API (GET only) and parses them as plain data.
"""
from .analyzer import analyze
from .fetcher import Snapshot, SkippedFile, TreeFile, fetch_snapshot

__all__ = ["Snapshot", "SkippedFile", "TreeFile", "analyze", "fetch_snapshot"]
