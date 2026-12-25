"""Safe arithmetic expressions used for the fatigue function and the planning objective."""

from __future__ import annotations

import ast
import operator
from collections.abc import Callable, Mapping
from typing import Annotated, Any

from pydantic import BeforeValidator, PlainSerializer

from arch_plan.core.mission_loader.constants import FATIGUE_VARIABLES, OBJECTIVE_VARIABLES

_BINARY_OPERATORS: dict[type[ast.operator], Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARY_OPERATORS: dict[type[ast.unaryop], Callable[[Any], Any]] = {
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


class Expression:
    """A safe arithmetic expression over named variables, e.g. ``4*timespan + 5*avr_fatigue``.

    Only numbers, variable names, parentheses and ``+ - * /`` are accepted. The
    expression can be evaluated with plain numbers or with solver expressions (for
    example cpmpy variables), since it only applies Python arithmetic operators.
    """

    def __init__(self, text: str, allowed_variables: frozenset[str]) -> None:
        """Parse ``text`` and check that it only uses ``allowed_variables``.

        Raises:
            ValueError: if the text is not a valid arithmetic expression or uses an
                unknown variable.
        """
        self.text: str = text
        self._tree: ast.Expression = self._parse(text)
        self.variables: frozenset[str] = self._collect_variables(self._tree)
        unknown = self.variables - allowed_variables
        if unknown:
            raise ValueError(
                f"Expression '{text}' uses unknown variables {sorted(unknown)}; "
                f"allowed: {sorted(allowed_variables)}"
            )

    @staticmethod
    def _parse(text: str) -> ast.Expression:
        """Parse ``text`` into an AST and reject any non-arithmetic construct."""
        try:
            tree = ast.parse(text, mode="eval")
        except SyntaxError as exc:
            raise ValueError(f"Invalid expression '{text}': {exc.msg}") from exc
        for node in ast.walk(tree):
            allowed = (
                isinstance(node, ast.Expression | ast.Name | ast.Load)
                or (isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPERATORS)
                or (isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPERATORS)
                or (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, int | float)
                    and not isinstance(node.value, bool)
                )
                or type(node) in _BINARY_OPERATORS
                or type(node) in _UNARY_OPERATORS
            )
            if not allowed:
                raise ValueError(
                    f"Expression '{text}' contains unsupported element {type(node).__name__}"
                )
        return tree

    @staticmethod
    def _collect_variables(tree: ast.Expression) -> frozenset[str]:
        """Return the variable names used in ``tree``."""
        return frozenset(n.id for n in ast.walk(tree) if isinstance(n, ast.Name))

    def evaluate(self, values: Mapping[str, Any]) -> Any:
        """Evaluate the expression with ``values`` bound to its variables.

        Raises:
            KeyError: if a variable of the expression is missing from ``values``.
        """
        missing = self.variables - values.keys()
        if missing:
            raise KeyError(f"Missing values for {sorted(missing)} in '{self.text}'")
        return self._eval_node(self._tree.body, values)

    def _eval_node(self, node: ast.expr, values: Mapping[str, Any]) -> Any:
        """Recursively evaluate one AST node."""
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return values[node.id]
        if isinstance(node, ast.UnaryOp):
            return _UNARY_OPERATORS[type(node.op)](self._eval_node(node.operand, values))
        if isinstance(node, ast.BinOp):
            left = self._eval_node(node.left, values)
            right = self._eval_node(node.right, values)
            return _BINARY_OPERATORS[type(node.op)](left, right)
        raise ValueError(f"Unsupported node {type(node).__name__}")  # unreachable after _parse

    def __repr__(self) -> str:
        """Return a readable representation."""
        return f"Expression({self.text!r})"

    def __eq__(self, other: object) -> bool:
        """Two expressions are equal when their text is equal."""
        return isinstance(other, Expression) and other.text == self.text

    def __hash__(self) -> int:
        """Hash on the expression text."""
        return hash(self.text)


def _expression_validator(allowed: frozenset[str]) -> Callable[[Any], Expression]:
    """Build a pydantic before-validator that turns a string into an ``Expression``."""

    def validate(value: Any) -> Expression:
        """Accept an ``Expression`` or a string and return an ``Expression``."""
        if isinstance(value, Expression):
            return value
        if not isinstance(value, str):
            raise ValueError("Expression must be a string")
        return Expression(value, allowed)

    return validate


FatigueExpression = Annotated[
    Any,
    BeforeValidator(_expression_validator(FATIGUE_VARIABLES)),
    PlainSerializer(lambda e: e.text, return_type=str),
]
ObjectiveExpression = Annotated[
    Any,
    BeforeValidator(_expression_validator(OBJECTIVE_VARIABLES)),
    PlainSerializer(lambda e: e.text, return_type=str),
]
