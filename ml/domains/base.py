"""Plugin contract and registry for multi-domain fraud detection.

Every fraud domain (card, bank_transfer, ecommerce, account_takeover, custom)
implements FraudDomainPlugin so training, rule checks, validation, and live
scoring share one deterministic feature and explanation pipeline.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

FieldType = Literal["string", "number", "integer", "boolean", "datetime", "select"]
DomainMaturity = Literal["production", "experimental", "rules_only", "hidden"]
ScoringMode = Literal["ml_plus_rules", "rules_only"]


@dataclass(frozen=True)
class DomainFieldSpec:
    """Declarative field metadata used for validation and dynamic UI forms."""

    name: str
    label: str
    field_type: FieldType
    required: bool = True
    sensitive: bool = False
    description: str = ""
    options: tuple[str, ...] = ()
    default: Any = None
    example: Any = None


@dataclass(frozen=True)
class DomainMetadata:
    """Descriptor exposed by /api/v1/domains for dynamic UI rendering."""

    domain_id: str
    display_name: str
    description: str
    entity_label: str
    supports_amount: bool = True
    default_currency: str = "USD"
    default_review_threshold: float = 0.35
    default_block_threshold: float = 0.75
    fields: tuple[DomainFieldSpec, ...] = ()
    recommended_dataset: str = ""
    maturity: DomainMaturity = "production"
    scoring_mode: ScoringMode = "ml_plus_rules"
    visible_in_ui: bool = True


@dataclass(frozen=True)
class PriorEventRecord:
    """Minimal strictly-earlier event snapshot for leak-free history features."""

    event_time: datetime
    amount: float | None = None
    channel: str | None = None
    location: str | None = None
    raw_attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class NormalizedEvent:
    """Domain-agnostic normalized payload passed to feature extraction and rules."""

    fraud_domain: str
    raw_entity_id: str
    event_time: datetime
    amount: float | None
    currency: str | None
    channel: str | None
    location: str | None
    external_event_id: str | None = None
    ground_truth_is_fraud: int | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RuleCheckResult:
    """Output of a single deterministic domain rule check."""

    rule_id: str
    label: str
    risk_boost: float
    detail: str


@dataclass(frozen=True)
class ReasonItem:
    """Human-readable explanation factor returned to analysts."""

    source: Literal["model", "rule"]
    feature: str
    label: str
    impact: float
    direction: Literal["increases_risk", "decreases_risk"]
    detail: str


@dataclass
class ScoringOutput:
    """Combined output of ML scoring + rule engine for a single event."""

    fraud_domain: str
    ml_probability: float
    rule_score: float
    fraud_probability: float
    risk_level: Literal["Legitimate", "Review", "Block"]
    engineered_features: dict[str, float | int | str | None]
    triggered_rules: list[RuleCheckResult]
    top_reasons: list[ReasonItem]
    model_version: str


class FraudDomainPlugin(ABC):
    """Base plugin interface implemented by every fraud detection domain."""

    @property
    @abstractmethod
    def metadata(self) -> DomainMetadata:
        """Return static domain descriptor and dynamic UI field schema."""

    @abstractmethod
    def validate_and_normalize(self, payload: dict[str, Any]) -> NormalizedEvent:
        """Validate raw manual/CSV/feed input and return a NormalizedEvent."""

    @abstractmethod
    def extract_features(
        self,
        event: NormalizedEvent,
        prior_events: list[PriorEventRecord],
        fallback_avg_amount: float | None = None,
    ) -> dict[str, float | int | str]:
        """Compute deterministic model features using ONLY prior_events (< event_time)."""

    @abstractmethod
    def evaluate_rules(
        self,
        event: NormalizedEvent,
        features: dict[str, float | int | str],
    ) -> list[RuleCheckResult]:
        """Run domain-specific deterministic fraud heuristics."""

    def sanitize_raw_attributes(self, event: NormalizedEvent) -> dict[str, Any]:
        """Return non-sensitive domain attributes safe for DB storage and UI display."""
        sensitive_names = {
            f.name for f in self.metadata.fields if f.sensitive
        }
        return {
            key: value
            for key, value in event.attributes.items()
            if key not in sensitive_names
        }


class DomainRegistry:
    """Thread-safe in-memory registry mapping domain_id -> FraudDomainPlugin."""

    def __init__(self) -> None:
        self._plugins: dict[str, FraudDomainPlugin] = {}

    def register(self, plugin: FraudDomainPlugin) -> None:
        domain_id = plugin.metadata.domain_id
        self._plugins[domain_id] = plugin

    def unregister(self, domain_id: str) -> None:
        self._plugins.pop(domain_id, None)

    def get(self, domain_id: str) -> FraudDomainPlugin:
        if domain_id not in self._plugins:
            available = ", ".join(sorted(self._plugins)) or "none"
            raise KeyError(
                f"Unknown fraud domain '{domain_id}'. Registered domains: {available}."
            )
        return self._plugins[domain_id]

    def has(self, domain_id: str) -> bool:
        return domain_id in self._plugins

    def list_metadata(self, include_hidden: bool = False) -> list[DomainMetadata]:
        return [
            plugin.metadata
            for plugin in self._plugins.values()
            if include_hidden or plugin.metadata.visible_in_ui
        ]

    def list_ids(self, include_hidden: bool = False) -> list[str]:
        return [
            domain_id
            for domain_id, plugin in self._plugins.items()
            if include_hidden or plugin.metadata.visible_in_ui
        ]


domain_registry = DomainRegistry()
