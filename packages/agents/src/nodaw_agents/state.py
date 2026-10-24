"""The Do Your Thing state machine. Pure data, no I/O, so it is easy to test exhaustively."""

from __future__ import annotations

from enum import Enum


class S(str, Enum):
    IDLE = "idle"
    ANALYZING = "analyzing_reference"
    BRIEFING = "briefing"
    GENERATING = "generating"
    ARRANGING = "arranging"
    DESIGNING = "designing"
    MIXING = "mixing"
    MASTERING = "mastering"
    REVIEWING = "reviewing"
    AWAITING_APPROVAL = "awaiting_approval"
    CATALOGING = "cataloging"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"
    CANCELLED = "cancelled"


# Production stages in order, with the role that owns each.
PIPELINE: list[tuple[S, str]] = [
    (S.ANALYZING, "reference"),
    (S.BRIEFING, "producer"),
    (S.GENERATING, "composer"),
    (S.ARRANGING, "arranger"),
    (S.DESIGNING, "sound_designer"),
    (S.MIXING, "mix_engineer"),
    (S.MASTERING, "mastering"),
    (S.REVIEWING, "qa"),
]
STAGES = [s for s, _ in PIPELINE]
TERMINAL = {S.APPROVED, S.REJECTED, S.FAILED, S.CANCELLED}

TRANSITIONS: dict[S, set[S]] = {
    S.IDLE: {S.ANALYZING, S.BRIEFING},
    S.ANALYZING: {S.BRIEFING},
    S.BRIEFING: {S.GENERATING},
    S.GENERATING: {S.ARRANGING},
    S.ARRANGING: {S.DESIGNING},
    S.DESIGNING: {S.MIXING},
    S.MIXING: {S.MASTERING},
    S.MASTERING: {S.REVIEWING},
    S.REVIEWING: {S.AWAITING_APPROVAL},
    # From approval: approve, reject, or resume production at an undone stage.
    S.AWAITING_APPROVAL: {S.CATALOGING, S.REJECTED, *STAGES},
    S.CATALOGING: {S.APPROVED},
}
for _s in S:
    if _s not in TERMINAL:
        TRANSITIONS.setdefault(_s, set()).update({S.FAILED, S.CANCELLED})


class IllegalTransition(RuntimeError):
    def __init__(self, src: S, dst: S):
        super().__init__(f"illegal transition {src.value} -> {dst.value}")
        self.src, self.dst = src, dst


def check(src: S, dst: S) -> None:
    if dst not in TRANSITIONS.get(src, set()):
        raise IllegalTransition(src, dst)
