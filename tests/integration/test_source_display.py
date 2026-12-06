"""The screens and the export, on a pipeline result with real source lines: comparisons show no model text."""
from __future__ import annotations

import numpy as np

STORY = "n-libya"
NPR = ("The agency listed what happened:\n- The storm killed 12 people in the town.\n- Roads stayed shut.\n"
       "Damage at the port reached $3 million. Crews saw 29 boats and 290 cars.")
PBS = "The paper counted the dead. At least 12 people died in the town. Damage at the port reached $5 million."
BANNED = ("only in one outlet", "only one outlet", "exclusive", "only covered by", "reported by several",
          "reported by two or more outlets")
NOTE = "Each line is from one outlet. Others may report the same thing."


def vec(i):
    v = np.zeros(4, dtype=np.float32)
    v[i] = 1
    return v


def lines_of(shaped):
    return [x for r in shaped["shared"] for x in r["lines"]]

