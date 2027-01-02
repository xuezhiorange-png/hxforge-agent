"""Shared producer-boundary orchestration outside Task168 candidate enumeration."""

from .fixed_candidate import (
    ProducerChainOutcome,
    ProducerChainStageFailure,
    execute_producer_chain_for_validated_layout,
    execute_shell_tube_producer_chain_for_fixed_candidate,
    execution_bundle_public,
    import_tube_layout_for_fixed_rating,
)

__all__ = (
    "ProducerChainOutcome",
    "ProducerChainStageFailure",
    "execute_producer_chain_for_validated_layout",
    "execute_shell_tube_producer_chain_for_fixed_candidate",
    "import_tube_layout_for_fixed_rating",
    "execution_bundle_public",
)
