"""Shared producer-boundary orchestration outside Task168 candidate enumeration."""

from .fixed_candidate import (
    ProducerChainOutcome,
    ProducerChainStageFailure,
    execute_shell_tube_producer_chain_for_fixed_candidate,
    execution_bundle_public,
)

__all__ = (
    "ProducerChainOutcome",
    "ProducerChainStageFailure",
    "execute_shell_tube_producer_chain_for_fixed_candidate",
    "execution_bundle_public",
)