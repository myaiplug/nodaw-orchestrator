"""NoDAW translator: FL Studio projects and presets to a neutral, engine-agnostic DSP recipe."""

from nodaw_translator import compat as _compat  # noqa: F401  (patches PyFLP before first use)
from nodaw_translator.model import Recipe

__all__ = ["Recipe", "__version__"]
__version__ = "0.1.0"
