"""Pure RuleEngine for auto-categorization - no database dependencies."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from finance.modules.categories.models import MatchType

__all__ = [
    "MatchResult",
    "MatchType",
    "Rule",
    "RuleEngine",
    "RuleValidationError",
    "compile_rules",
    "validate_rule",
]


@dataclass(frozen=True, slots=True)
class Rule:
    """A single categorization rule."""
    id: str
    pattern: str
    match_type: MatchType
    category_id: str
    priority: int


@dataclass(frozen=True, slots=True)
class MatchResult:
    """Result of rule matching."""
    matched: bool
    category_id: str | None
    rule_id: str | None


class RuleEngine:
    """
    Pure rule engine for auto-categorization.
    
    Takes a list of rules and finds the highest priority matching rule.
    No database dependencies - pure Python.
    """
    
    def __init__(self, rules: list[Rule]) -> None:
        # Sort by priority descending (highest first)
        self.rules = sorted(rules, key=lambda r: r.priority, reverse=True)
        self._compiled_patterns: dict[str, re.Pattern] = {}
        
        # Pre-compile regex patterns
        for rule in self.rules:
            if rule.match_type == MatchType.REGEX:
                self._compiled_patterns[rule.id] = re.compile(rule.pattern)
    
    @staticmethod
    def normalize(text: str) -> str:
        """
        Normalize text for matching:
        - Lowercase
        - Remove accents (NFD + remove combining chars)
        - Collapse whitespace
        - Strip
        """
        if not text:
            return ""
        # NFD decomposes accented chars into base + combining mark
        # Then filter out combining marks
        text = unicodedata.normalize("NFD", text)
        text = "".join(c for c in text if not unicodedata.combining(c))
        # Lowercase and collapse whitespace
        text = text.lower()
        text = re.sub(r"\s+", " ", text)
        return text.strip()
    
    def match(self, description: str) -> MatchResult:
        """
        Find the highest priority rule matching the description.
        
        Returns MatchResult with category_id if matched, None otherwise.
        """
        normalized = self.normalize(description)
        
        for rule in self.rules:
            if self._rule_matches(rule, normalized):
                return MatchResult(
                    matched=True,
                    category_id=rule.category_id,
                    rule_id=rule.id,
                )
        
        return MatchResult(matched=False, category_id=None, rule_id=None)
    
    def _rule_matches(self, rule: Rule, normalized: str) -> bool:
        """Check if a single rule matches the normalized description."""
        if rule.match_type == MatchType.CONTAINS:
            # Simple substring match (case-insensitive already normalized)
            return rule.pattern.lower() in normalized
        if rule.match_type == MatchType.REGEX:
            pattern = self._compiled_patterns.get(rule.id)
            if pattern:
                return pattern.search(normalized) is not None
            return False
        return False


# Validation functions for rule creation/update
MAX_PATTERN_LENGTH = 200
MAX_REGEX_LENGTH = 200

class RuleValidationError(ValueError):
    """Raised when rule validation fails."""
    pass


def validate_rule(pattern: str, match_type: str) -> None:
    """
    Validate a rule pattern.
    
    Raises:
        RuleValidationError: If pattern is invalid
    """
    if not pattern or not pattern.strip():
        raise RuleValidationError("Pattern cannot be empty")
    
    if len(pattern) > MAX_PATTERN_LENGTH:
        raise RuleValidationError(f"Pattern too long (max {MAX_PATTERN_LENGTH} chars)")
    
    if match_type == "regex":
        # Validate regex compiles and limit length
        if len(pattern) > MAX_REGEX_LENGTH:
            raise RuleValidationError(f"Regex pattern too long (max {MAX_REGEX_LENGTH} chars)")
        try:
            re.compile(pattern)
        except re.error as e:
            raise RuleValidationError(f"Invalid regex: {e}") from e
        
        # Basic ReDoS protection: warn on dangerous patterns
        dangerous = [
            r"\(\?.*\)",  # Lookahead/lookbehind
            r"\+\+",      # Nested quantifiers
            r"\*\*",      # Nested quantifiers
            r"\{.*\{.*\}", # Nested braces
        ]
        for d in dangerous:
            if re.search(d, pattern):
                # Don't block, but could log warning
                pass


def compile_rules(rules_data: list[dict]) -> list[Rule]:
    """
    Compile raw rule data into Rule objects.
    
    Args:
        rules_data: List of dicts with keys: id, pattern, match_type, category_id, priority
        
    Returns:
        List of Rule objects
        
    Raises:
        RuleValidationError: If any rule is invalid
    """
    rules = []
    for data in rules_data:
        match_type = data["match_type"]
        if isinstance(match_type, str):
            match_type = MatchType(match_type)
        
        validate_rule(data["pattern"], data["match_type"])
        
        rule = Rule(
            id=str(data["id"]),
            pattern=data["pattern"],
            match_type=match_type,
            category_id=str(data["category_id"]),
            priority=data["priority"],
        )
        rules.append(rule)
    
    return rules