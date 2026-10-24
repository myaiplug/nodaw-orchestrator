"""Runtime compatibility patch for PyFLP 2.2.1 on Python 3.11+.

PyFLP builds event IDs with ``EventEnum(int)`` on a member-less base enum and relies on
``_missing_`` to resolve the concrete subclass. On Python 3.11+ ``EnumMeta.__call__``
raises ``TypeError: <enum 'EventEnum'> has no members`` before ``_missing_`` runs
(PyFLP only falls back to ``fastenum`` on older interpreters). This shim restores the
pre-3.11 behaviour for member-less enums only and leaves every other enum untouched.

Importing this module is idempotent.
"""

from __future__ import annotations

from typing import Any

import pyflp  # noqa: F401  (ensures pyflp._events is importable)
from pyflp._events import EventEnum

_meta = type(EventEnum)

if not getattr(_meta, "_nodaw_patched", False):
    _original_call = _meta.__call__

    def _call(cls: Any, value: Any, *args: Any, **kwargs: Any) -> Any:
        if not args and not kwargs and not cls._member_map_:
            resolved = cls._missing_(value)
            if resolved is not None:
                return resolved
        return _original_call(cls, value, *args, **kwargs)

    _meta.__call__ = _call  # type: ignore[method-assign]
    _meta._nodaw_patched = True  # type: ignore[attr-defined]
