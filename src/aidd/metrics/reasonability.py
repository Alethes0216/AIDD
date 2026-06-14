"""Reasonability and molecule metric wrappers."""

from __future__ import annotations

from typing import Any, Dict

from aidd.adapters.openbiomed import OpenBioMedUnavailableError, load_openbiomed


def calc_vina_molecule_metrics(molecule: Any, protein: Any) -> Dict[str, float]:
    """Call OpenBioMed's public metric helper through a compatibility check."""

    apis = load_openbiomed(require_metrics=True)
    if apis.calc_vina_molecule_metrics is None:
        raise OpenBioMedUnavailableError("OpenBioMed metric function is unavailable.")
    return dict(apis.calc_vina_molecule_metrics(molecule, protein))
