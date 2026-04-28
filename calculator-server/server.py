"""Calculator MCP Server — no authentication required.

A single-tool MCP server for safe math expression evaluation.
Deployed on Render with streamable-http transport.
"""

import ast
import math
import os
import operator

from fastmcp import FastMCP

mcp = FastMCP(
    "calculator",
    instructions="Safe math expression evaluator. Use for all arithmetic.",
)

# Safe operators
_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

_SAFE_FUNCS = {
    "abs": abs,
    "round": round,
    "sum": sum,
    "min": min,
    "max": max,
    "sqrt": math.sqrt,
    "log": math.log,
    "log10": math.log10,
}


def _safe_eval(node):
    """Recursively evaluate an AST node with only safe operations."""
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)
    elif isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError(f"Unsupported constant: {node.value!r}")
    elif isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in _SAFE_OPS:
            raise ValueError(f"Unsupported operator: {op_type.__name__}")
        return _SAFE_OPS[op_type](_safe_eval(node.left), _safe_eval(node.right))
    elif isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type not in _SAFE_OPS:
            raise ValueError(f"Unsupported unary operator: {op_type.__name__}")
        return _SAFE_OPS[op_type](_safe_eval(node.operand))
    elif isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id in _SAFE_FUNCS:
            args = [_safe_eval(a) for a in node.args]
            return _SAFE_FUNCS[node.func.id](*args)
        raise ValueError("Unsupported function call")
    elif isinstance(node, ast.List):
        return [_safe_eval(e) for e in node.elts]
    elif isinstance(node, ast.Tuple):
        return tuple(_safe_eval(e) for e in node.elts)
    else:
        raise ValueError(f"Unsupported expression: {type(node).__name__}")


@mcp.tool()
def calculate(expression: str, round_to: int = 2) -> str:
    """Safely evaluate a math expression and return the result.

    Supports: +, -, *, /, ** (power), parentheses, and functions
    abs(), round(), sum(), min(), max(), sqrt(), log(), log10().

    Args:
        expression: Math expression, e.g. '((48935.2 - 2868.4) / 2868.4) * 100'
        round_to: Decimal places to round to (default 2). Use -1 for no rounding.

    Returns:
        The computed result as a string.
    """
    try:
        tree = ast.parse(expression.strip(), mode="eval")
        result = _safe_eval(tree)
        if round_to >= 0:
            result = round(result, round_to)
        if round_to >= 0 and isinstance(result, float):
            return f"{result:.{round_to}f}"
        return str(result)
    except Exception as e:
        return f"Error: {e}"


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)
