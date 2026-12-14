"""Deterministic local tools (not hosted on MCP servers)."""

from __future__ import annotations

import ast
import operator
from typing import Any

from enterprise_assistant.domain.exceptions import ToolError
from enterprise_assistant.domain.tools import ToolSpec

_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
}
_UNARY: dict[type[ast.unaryop], Any] = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval_node(node.left), _eval_node(node.right)
        if isinstance(node.op, ast.Div | ast.Mod) and right == 0:
            raise ToolError("division by zero")
        return float(_OPS[type(node.op)](left, right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return float(_UNARY[type(node.op)](_eval_node(node.operand)))
    raise ToolError(f"unsupported expression element: {type(node).__name__}")


async def _calculate(args: dict[str, Any]) -> str:
    expr = str(args.get("expression", "")).strip()
    if not expr or len(expr) > 200:
        raise ToolError("expression must be 1..200 characters")
    try:
        tree = ast.parse(expr, mode="eval")
        val = _eval_node(tree)
    except ToolError:
        raise
    except Exception as exc:
        raise ToolError(f"invalid arithmetic expression: {exc}") from exc
    return str(int(val) if val.is_integer() else round(val, 6))


CALCULATOR_TOOL = ToolSpec(
    name="calculator",
    description="Evaluate an arithmetic expression (e.g. '24 * 8' or '(120 + 30) / 3').",
    parameters={
        "type": "object",
        "properties": {
            "expression": {"type": "string", "description": "Arithmetic expression to evaluate."},
        },
        "required": ["expression"],
    },
    invoke=_calculate,
    server="local",
)
