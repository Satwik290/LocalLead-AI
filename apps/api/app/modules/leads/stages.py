"""Where a person has got to with a lead. Only people move leads."""

STAGES = (
    "NEW",
    "RESEARCHED",
    "QUALIFIED",
    "DRAFTED",
    "APPROVED",
    "CONTACTED",
    "REPLIED",
    "MEETING",
    "WON",
    "LOST",
)


def later(a: str, b: str) -> str:
    """The stage a merged lead keeps: the further one, and lost only if both were."""
    if "LOST" in (a, b):
        return b if a == "LOST" else a
    return max(a, b, key=STAGES.index)
