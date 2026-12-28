from __future__ import annotations

import re

LEGAL = r"\b(private|pvt|limited|ltd|llp|inc|incorporated|corp|corporation|company|co|plc|gmbh|ag|ab|sa|the)\b"


def normalise_name(name: str) -> str:
    plain = re.sub(r"[^a-z0-9 ]+", " ", name.lower().replace("&", " and "))
    return re.sub(r"\s+", " ", re.sub(LEGAL, " ", plain)).strip()
