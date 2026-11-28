"""Translate the existing rule types into `IntendedRule` (#39); extraction stays where it is."""

from __future__ import annotations

from engine.core.config import LayerRule
from engine.intended.model import IntendedRule, Selector
from engine.intended.archunit_rules import ArchUnitRule, ModuleApiRule


def from_layer_rule(rule: LayerRule, provider: str = "layer-convention") -> IntendedRule:
    return IntendedRule(
        name=rule.name,
        kind="forbidden",
        source=Selector(layer=rule.forbidden_source),
        target=Selector(layer=rule.forbidden_target),
        message=f"{rule.name}: {rule.description}",
        declared=False,
        provider=provider,
        origin=rule,
    )


def from_archunit_rule(rule: ArchUnitRule, provider: str = "java-archunit") -> IntendedRule:
    src, tgt = rule.forbidden_source_pkg, rule.forbidden_target_pkg
    return IntendedRule(
        name=rule.rule_name,
        kind="forbidden",
        source=Selector(package_contains=src or ""),
        target=Selector(package_contains=tgt or ""),
        message=f"{rule.rule_name}: {src} must not depend on {tgt}",
        declared=True,
        provider=provider,
        file=rule.file,
        line=rule.line,
        active=bool(src and tgt),
        origin=rule,
    )


def from_module_api_rule(rule: ModuleApiRule, provider: str = "java-archunit") -> IntendedRule:
    mod = rule.module_package
    short = mod.rsplit(".", 1)[-1]
    allowed = "/".join(rule.allowed_subpackages)
    return IntendedRule(
        name=f"archunit:module-api({short})",
        kind="allowed_only",
        source=Selector(),
        target=Selector(package_prefix=mod),
        message=f"archunit:module-api({short}) {rule.file}:{rule.line}: outside code may only use {mod}.{{{allowed}}}",
        declared=True,
        provider=provider,
        file=rule.file,
        line=rule.line,
        allowed_subpackages=rule.allowed_subpackages,
        ignored_classes=rule.ignored_classes,
        origin=rule,
    )
