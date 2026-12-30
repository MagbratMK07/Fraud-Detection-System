"""Domain plugin registry exporting all built-in FraudShield domains."""

from ml.domains.account_takeover import AccountTakeoverFraudPlugin
from ml.domains.bank_transfer import BankTransferFraudPlugin
from ml.domains.base import (
    DomainFieldSpec,
    DomainMetadata,
    DomainRegistry,
    FraudDomainPlugin,
    NormalizedEvent,
    PriorEventRecord,
    ReasonItem,
    RuleCheckResult,
    ScoringOutput,
    domain_registry,
)
from ml.domains.card import CardFraudPlugin
from ml.domains.custom import CustomFraudPlugin
from ml.domains.ecommerce import EcommerceFraudPlugin


def register_builtin_domains(registry: DomainRegistry = domain_registry) -> None:
    """Register all five core FraudShield fraud domains idempotently."""
    for plugin in (
        CardFraudPlugin(),
        BankTransferFraudPlugin(),
        EcommerceFraudPlugin(),
        AccountTakeoverFraudPlugin(),
        CustomFraudPlugin(),
    ):
        registry.register(plugin)


register_builtin_domains()

__all__ = [
    "AccountTakeoverFraudPlugin",
    "BankTransferFraudPlugin",
    "CardFraudPlugin",
    "CustomFraudPlugin",
    "DomainFieldSpec",
    "DomainMetadata",
    "DomainRegistry",
    "EcommerceFraudPlugin",
    "FraudDomainPlugin",
    "NormalizedEvent",
    "PriorEventRecord",
    "ReasonItem",
    "RuleCheckResult",
    "ScoringOutput",
    "domain_registry",
    "register_builtin_domains",
]
