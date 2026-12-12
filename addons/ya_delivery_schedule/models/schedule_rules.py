"""Pure resolver. Never infer a delivery date from an execution timestamp."""
SLOTS = ("S1", "S2", "S3")


def resolve_schedule(sources):
    """No sources: unrelated; incomplete/disagreeing sources: review."""
    if not sources:
        return False, False, "unlinked"
    if any(not day or slot not in SLOTS for day, slot in sources):
        return False, False, "review"
    unique = set(sources)
    if len(unique) != 1:
        return False, False, "review"
    day, slot = unique.pop()
    return day, slot, "ok"
