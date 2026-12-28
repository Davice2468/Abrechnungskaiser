"""Erweiterbares Namespace-Paket für gemeinsam genutzte Module."""
from pkgutil import extend_path

__path__ = extend_path(__path__, __name__)
