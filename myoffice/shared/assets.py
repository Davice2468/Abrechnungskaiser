"""Resolve common UI from one development source and from either release."""
from pathlib import Path

UI = Path(__file__).resolve().parent / 'ui'


def desktop_asset(directory, name):
    # Existing app-specific URLs remain valid while their source is centralized.
    return (UI, name) if (UI / name).is_file() and '/' not in name and '\\' not in name else (directory, name)
