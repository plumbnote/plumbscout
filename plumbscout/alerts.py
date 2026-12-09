"""Configurable diff alert threshold rules and evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .config import ConfigValidationError


@dataclass(frozen=True)
class AlertRules:
    """Threshold rules evaluated against a detailed price diff result."""

    enabled: bool = True
    max_price_increase_pct: Optional[float] = 10.0
    max_price_decrease_pct: Optional[float] = 20.0
    max_removed_count: Optional[int] = 1
    max_added_count: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "max_price_increase_pct": self.max_price_increase_pct,
            "max_price_decrease_pct": self.max_price_decrease_pct,
            "max_removed_count": self.max_removed_count,
            "max_added_count": self.max_added_count,
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "AlertRules":
        """Build rules from a config ``alerts`` block. ``null`` or ``0`` switches a rule off.

        Invalid values raise ``ConfigValidationError`` instead of silently weakening a rule.
        """
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise ConfigValidationError("alerts must be an object")

        def _number(key: str, default: Optional[float], kind: type) -> Optional[float]:
            val = data.get(key, default)
            if val is None:
                return None
            if isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0 or val != val:
                raise ConfigValidationError(f"alerts.{key} must be a non-negative number or null")
            if kind is int and val != int(val):
                raise ConfigValidationError(f"alerts.{key} must be a whole number or null")
            return kind(val)

        enabled = data.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ConfigValidationError("alerts.enabled must be true or false")
        return cls(
            enabled=enabled,
            max_price_increase_pct=_number("max_price_increase_pct", 10.0, float),
            max_price_decrease_pct=_number("max_price_decrease_pct", 20.0, float),
            max_removed_count=_number("max_removed_count", 1, int),
            max_added_count=_number("max_added_count", None, int),
        )


@dataclass(frozen=True)
class AlertViolation:
    """One threshold alert triggered by a diff evaluation."""

    severity: str  # "warning" | "critical"
    rule: str
    message: str
    unique_key: Optional[str] = None


def _money(value: Any) -> str:
    from .diff_service import _money as money  # late import: diff_service is the heavier module
    return money(value)


def _names(keys: Any, limit: int = 5) -> str:
    """': A, B, C (+2 more)' so an alert says which products, not just how many."""
    if not isinstance(keys, list) or not keys:
        return ""
    more = f" (+{len(keys) - limit} more)" if len(keys) > limit else ""
    return ": " + ", ".join(str(k) for k in keys[:limit]) + more


def evaluate_diff_alerts(
    diff_result: Optional[Dict[str, Any]],
    rules: AlertRules,
) -> List[AlertViolation]:
    """Evaluate threshold alert rules against a diff_service result.

    Never raises on empty or partially populated diff dicts.
    """
    if not rules.enabled or not isinstance(diff_result, dict):
        return []

    violations: List[AlertViolation] = []
    counts = diff_result.get("counts") or {}

    removed_count = int(counts.get("removed", 0) or 0)
    if rules.max_removed_count is not None and removed_count >= rules.max_removed_count and rules.max_removed_count > 0:
        violations.append(
            AlertViolation(
                severity="critical",
                rule="max_removed_count",
                message=(
                    f"{removed_count} item(s) removed (threshold: >= {rules.max_removed_count})"
                    + _names(diff_result.get("removed"))
                ),
            )
        )

    skipped = diff_result.get("extraction_warnings") or []
    if removed_count and skipped:  # always on: this is about trusting the scan, not a price threshold
        violations.append(
            AlertViolation(
                severity="critical",
                rule="rows_skipped",
                message=(
                    f"{len(skipped)} row(s) could not be read ({skipped[0]}); the {removed_count} "
                    f"removal(s) may be those rows, not real delistings. Check the page"
                ),
            )
        )

    mass = diff_result.get("mass_price_change")
    if isinstance(mass, dict):  # always on: a shifted column mapping looks exactly like this
        violations.append(AlertViolation(
            severity="critical",
            rule="mass_price_change",
            message=(
                f"{mass.get('changed')} of {mass.get('known')} products changed price in one scan; "
                f"if this was not a supplier-wide price change, check the column mapping"
            ),
        ))

    added_count = int(counts.get("added", 0) or 0)
    if rules.max_added_count is not None and added_count >= rules.max_added_count and rules.max_added_count > 0:
        violations.append(
            AlertViolation(
                severity="warning",
                rule="max_added_count",
                message=f"{added_count} item(s) added (threshold: >= {rules.max_added_count})",
            )
        )

    for row in diff_result.get("rows") or []:
        if not isinstance(row, dict):
            continue
        key = str(row.get("unique_key", ""))
        previous, current = row.get("previous_data") or {}, row.get("current_data") or {}
        if row.get("currency_changed"):
            for name in row.get("changed_fields") or []:
                if (name == "currency" or name.endswith("_currency")) and previous.get(name) and current.get(name):
                    violations.append(AlertViolation(
                        severity="critical",
                        rule="currency_changed",
                        message=(
                            f"{key}: {name} changed from {previous.get(name)} to "
                            f"{current.get(name)}; prices are not comparable"
                        ),
                        unique_key=key,
                    ))
        for name in row.get("price_missing") or []:
            violations.append(AlertViolation(
                severity="warning",
                rule="price_missing",
                message=f"{key}: {name} is no longer listed (was {_money(previous.get(name))})",
                unique_key=key,
            ))
        price_deltas = row.get("price_deltas") or {}
        if not isinstance(price_deltas, dict):
            continue
        for field_name, info in sorted(price_deltas.items()):
            if not isinstance(info, dict):
                continue
            pct = info.get("percent")
            if pct is None:
                continue
            try:
                pct_val = float(pct)
            except (TypeError, ValueError):
                continue

            if (
                rules.max_price_increase_pct is not None
                and rules.max_price_increase_pct > 0
                and pct_val >= rules.max_price_increase_pct
            ):
                violations.append(
                    AlertViolation(
                        severity="critical",
                        rule="max_price_increase_pct",
                        message=(
                            f"{key}.{field_name} increased by +{pct_val:.2f}% "
                            f"(threshold: >= +{rules.max_price_increase_pct:.1f}%)"
                        ),
                        unique_key=key,
                    )
                )
            elif (
                rules.max_price_decrease_pct is not None
                and rules.max_price_decrease_pct > 0
                and pct_val <= -rules.max_price_decrease_pct
            ):
                violations.append(
                    AlertViolation(
                        severity="warning",
                        rule="max_price_decrease_pct",
                        message=(
                            f"{key}.{field_name} dropped by {pct_val:.2f}% "
                            f"(threshold: <= -{rules.max_price_decrease_pct:.1f}%)"
                        ),
                        unique_key=key,
                    )
                )

    return violations
