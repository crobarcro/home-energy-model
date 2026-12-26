"""Regenerate the small public synthetic monthly DC output fixture."""

from pathlib import Path

import numpy as np
import yaml

from home_energy_model.solar import FIXTURE, reference

c = yaml.safe_load(Path("config/site.example.yaml").read_text())
days = reference(c)
print(
    "Reference annual AC kWh",
    np.dot(days.sum(axis=1), [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
    * 2.73
    * 0.90
    * 0.96
    * 0.5,
)
np.savetxt(FIXTURE, days, delimiter=",", fmt="%.7f")
