"""Apply Task021 placement envelope for single-shell P330 trials (211-tube legal packing)."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
from typing import Any, cast

from hexagent.exchangers.shell_tube.manufacturable_candidates.canonical import (
    evaluation_input_authority_hash,
)
from hexagent.exchangers.shell_tube.manufacturable_candidates.models import Task168Request
from hexagent.exchangers.shell_tube.manufacturable_candidates.variable_shell_r13 import (
    VARIABLE_SHELL_TASK021_PLACEMENT_ENVELOPE_OPT_IN_R13,
)


def apply_task021_placement_envelope_for_shell(
    request: Task168Request,
    shell_inside_diameter_m: Decimal,
) -> Task168Request:
    """Constrain Task021 bundle placement to 0.9×shell (V08 multi-shell semantics, one shell)."""
    evaluation = request.evaluation_input_authority
    task021_template = cast(dict[str, Any], deepcopy(evaluation.task021_request_template))
    envelope_m = (shell_inside_diameter_m * Decimal("0.9")).quantize(Decimal("0.0000000001"))
    task021_template.setdefault("placement_envelope", {})
    task021_template["placement_envelope"]["tube_center_envelope_diameter_m"] = str(envelope_m)
    task021_template["placement_envelope"]["evidence_refs"] = [
        "V09-02-P330-580MM-PLACEMENT-ENVELOPE-R1",
    ]
    evidence = tuple(evaluation.evidence_refs)
    if VARIABLE_SHELL_TASK021_PLACEMENT_ENVELOPE_OPT_IN_R13 not in evidence:
        evidence = (*evidence, VARIABLE_SHELL_TASK021_PLACEMENT_ENVELOPE_OPT_IN_R13)
    evaluation = replace(
        evaluation,
        task021_request_template=task021_template,
        evidence_refs=evidence,
        canonical_hash="",
    )
    evaluation = replace(evaluation, canonical_hash=evaluation_input_authority_hash(evaluation))
    return replace(request, evaluation_input_authority=evaluation)


__all__ = ("apply_task021_placement_envelope_for_shell",)
