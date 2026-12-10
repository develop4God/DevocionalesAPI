from datetime import date

# Content dated before this day already shipped (the Aug 2026 - Jul 2027 series
# and earlier). Its ids are user-state keys in the app (read-state, notes,
# favorites) and must never change, so only the series starting here gets the
# language suffix.
LANGUAGE_ID_FROM_DATE = date(2027, 8, 1)


def id_has_language(entry_date: str) -> bool:
    """True when ids for this date carry the language suffix.

    An unparseable date is held to the strict (newer) rule.
    """
    try:
        return date.fromisoformat(str(entry_date)) >= LANGUAGE_ID_FROM_DATE
    except ValueError:
        return True


def check_id_integrity(entry: dict, seen_ids: dict) -> list:
    """Id must end with <YYYYMMDD>[<language>] and be unique within the file.

    From LANGUAGE_ID_FROM_DATE on, ids carry the language so files sharing a
    version code and book spelling (es/NVI and pt/NVI) cannot collide. Older
    ids keep their shipped format. `seen_ids` maps id -> date and is updated
    in place.
    """
    eid = entry.get("id")
    if not eid:
        return []
    issues = []
    entry_date = str(entry.get("date", ""))
    suffix = entry_date.replace("-", "")
    if id_has_language(entry_date):
        suffix += str(entry.get("language", ""))
    if not eid.endswith(suffix):
        issues.append(f"[{eid}] id must end with date+language '{suffix}'")
    if eid in seen_ids:
        issues.append(f"[{eid}] duplicate id (first seen on {seen_ids[eid]})")
    else:
        seen_ids[eid] = entry.get("date", "")
    return issues
