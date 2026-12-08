"""Configurable diff alert threshold rules and evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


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
        if not isinstance(data, dict):
            return cls()

        def _opt_float(key: str, default: Optional[float]) -> Optional[float]:
            val = data.get(key, default)
            if val is None or val == "":
                return None
            try:
                f = float(val)
                return f if f >= 0 else None
            except (TypeError, ValueError):
                return default

        def _opt_int(key: str, default: Optional[int]) -> Optional[int]:
            val = data.get(key, default)
            if val is None or val == "":
                return None
            try:
                i = int(val)
                return i if i >= 0 else None
            except (TypeError, ValueError):
                return default

        return cls(
            enabled=bool(data.get("enabled", True)),
            max_price_increase_pct=_opt_float("max_price_increase_pct", 10.0),
            max_price_decrease_pct=_opt_float("max_price_decrease_pct", 20.0),
            max_removed_count=_opt_int("max_removed_count", 1),
            max_added_count=_opt_int("max_added_count", None),
        )


@dataclass(frozen=True)
class AlertViolation:
    """One threshold alert triggered by a diff evaluation."""

    severity: str  # "warning" | "critical"
    rule: str
    message: str
    unique_key: Optional[str] = None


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
                message=f"{key}: {name} is no longer listed (was {previous.get(name)})",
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
