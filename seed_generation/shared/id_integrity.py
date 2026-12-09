def check_id_integrity(entry: dict, seen_ids: dict) -> list:
    """Id must end with <YYYYMMDD><language> and be unique within the file.

    Ids carry the language so files sharing a version code and book spelling
    (es/NVI and pt/NVI) cannot collide. `seen_ids` maps id -> date and is
    updated in place.
    """
    eid = entry.get("id")
    if not eid:
        return []
    issues = []
    suffix = str(entry.get("date", "")).replace("-", "") + str(
        entry.get("language", "")
    )
    if not eid.endswith(suffix):
        issues.append(f"[{eid}] id must end with date+language '{suffix}'")
    if eid in seen_ids:
        issues.append(f"[{eid}] duplicate id (first seen on {seen_ids[eid]})")
    else:
        seen_ids[eid] = entry.get("date", "")
    return issues
