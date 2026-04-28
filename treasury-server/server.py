"""Treasury Tools MCP Server — requires x-api-key authentication.

Provides tools for parsing Markdown tables, extracting numbers,
performing calculations, finding table values, and formatting answers
from US Treasury Monthly Bulletin documents.

Deployed on Render with streamable-http transport.
Authentication via x-api-key header.
"""

import ast
import math
import os
import operator
import re

from fastmcp import FastMCP

mcp = FastMCP(
    "treasury-tools",
    instructions=(
        "Tools for analyzing US Treasury Monthly Bulletin data. "
        "Use parse_markdown_table for structured table extraction, "
        "calculate for arithmetic, and format_answer before writing results."
    ),
)

# ── Safe math evaluator ──────────────────────────────────────────────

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


# ── Helper functions ─────────────────────────────────────────────────

def _clean_cell(cell: str) -> str:
    text = cell.strip()
    text = re.sub(r"[\*\u2020\u2021\u00a7\u00b6]", "", text)
    text = re.sub(r"\^\d+", "", text)
    text = re.sub(
        r"\s*\(\d+\)\s*$",
        lambda m: m.group(0) if re.match(r"\s*\(\d[\d,.]*\)\s*$", m.group(0)) else "",
        text,
    )
    return text.strip()


def _parse_number(text: str) -> float | None:
    cleaned = text.strip()
    if not cleaned or cleaned in ("...", "--", "\u2014", "n/a", "N/A", "-"):
        return None
    paren_match = re.match(r"^\(([0-9,]+\.?\d*)\)$", cleaned)
    if paren_match:
        cleaned = "-" + paren_match.group(1)
    cleaned = cleaned.replace(",", "").replace("$", "").replace("%", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


# ── MCP Tools ────────────────────────────────────────────────────────

@mcp.tool()
def parse_markdown_table(raw_text: str) -> list[dict]:
    """Parse a Markdown table into structured JSON rows.

    Handles footnote markers, comma-separated numbers, parenthetical negatives,
    and multi-line headers common in Treasury Bulletin tables.

    Args:
        raw_text: Raw Markdown table text (pipe-delimited lines).

    Returns:
        List of row dicts with cleaned headers as keys.
    """
    lines = [line.strip() for line in raw_text.strip().split("\n") if line.strip()]
    if not lines:
        return []

    headers = []
    data_start = 0
    for i, line in enumerate(lines):
        cells = [c.strip() for c in line.split("|")]
        cells = [c for c in cells if c != ""]
        if all(re.match(r"^[-:]+$", c.strip()) for c in cells if c.strip()):
            data_start = i + 1
            break
        else:
            if not headers:
                headers = [_clean_cell(c) for c in cells]
            else:
                for j, c in enumerate(cells):
                    if j < len(headers) and _clean_cell(c):
                        headers[j] = headers[j] + " " + _clean_cell(c)
            data_start = i + 1

    if not headers:
        return []

    rows = []
    for line in lines[data_start:]:
        cells = [c.strip() for c in line.split("|")]
        cells = [c for c in cells if c != "" or len(cells) > len(headers) + 2]
        if line.startswith("|"):
            cells = [c.strip() for c in line.split("|")][1:]
        if line.endswith("|") and cells and cells[-1] == "":
            cells = cells[:-1]
        if not cells or all(re.match(r"^[-:]+$", c.strip()) for c in cells if c.strip()):
            continue
        row = {}
        for j, header in enumerate(headers):
            if j < len(cells):
                raw = _clean_cell(cells[j])
                num = _parse_number(raw)
                row[header] = {"raw": raw, "number": num}
            else:
                row[header] = {"raw": "", "number": None}
        rows.append(row)
    return rows


@mcp.tool()
def calculate(expression: str, round_to: int = 2) -> str:
    """Safely evaluate a math expression and return the result.

    Supports: +, -, *, /, ** (power), parentheses, and functions
    abs(), round(), sum(), min(), max(), sqrt(), log(), log10().

    Args:
        expression: Math expression, e.g. '((48935.2 - 2868.4) / 2868.4) * 100'
        round_to: Decimal places to round to (default 2). Use -1 for no rounding.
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


@mcp.tool()
def extract_numbers(text: str) -> list[dict]:
    """Extract all numbers from text with surrounding context.

    Handles commas, parenthetical negatives, percentages, and currency symbols.

    Args:
        text: Text containing numbers to extract.

    Returns:
        List of dicts with 'raw', 'value', and 'context'.
    """
    pattern = r"(?:\$\s*)?(?:\([\d,]+\.?\d*\)|[\d,]+\.?\d*)(?:\s*%)?(?!\d)"
    results = []
    for match in re.finditer(pattern, text):
        raw = match.group().strip()
        value = _parse_number(raw)
        if value is not None:
            start = max(0, match.start() - 30)
            end = min(len(text), match.end() + 30)
            context = text[start:end].strip()
            results.append({"raw": raw, "value": value, "context": context})
    return results


@mcp.tool()
def find_table_value(
    table_text: str, row_label: str, column_label: str = ""
) -> str:
    """Find a specific value in a Markdown table by row and column label.

    Uses fuzzy matching on the row label (case-insensitive substring match).

    Args:
        table_text: Raw Markdown table text.
        row_label: Text to match in the first column.
        column_label: Column header to look up. If empty, returns all columns.
    """
    rows = parse_markdown_table(raw_text=table_text)
    if not rows:
        return "Error: Could not parse table"
    headers = list(rows[0].keys())
    if not headers:
        return "Error: No headers found"
    label_col = headers[0]
    row_label_lower = row_label.lower()

    matching_rows = []
    for row in rows:
        cell_raw = row.get(label_col, {}).get("raw", "")
        if row_label_lower in cell_raw.lower():
            matching_rows.append(row)

    if not matching_rows:
        available = [r.get(label_col, {}).get("raw", "") for r in rows]
        return f"No row matching '{row_label}'. Available rows: {available}"

    if column_label:
        col_lower = column_label.lower()
        matched_col = None
        for h in headers:
            if col_lower in h.lower():
                matched_col = h
                break
        if not matched_col:
            return f"No column matching '{column_label}'. Available: {headers}"
        values = []
        for row in matching_rows:
            cell = row.get(matched_col, {})
            values.append(cell.get("raw", ""))
        return "; ".join(values) if values else "No value found"

    results = []
    for row in matching_rows:
        result = {h: row[h]["raw"] for h in headers}
        results.append(result)
    return str(results)


@mcp.tool()
def format_answer(
    value: str, format_type: str = "number", decimal_places: int = 2
) -> str:
    """Format a value for writing to /app/answer.txt.

    Args:
        value: The value to format (number or text).
        format_type: One of 'number', 'percent', 'currency', 'text'.
        decimal_places: Number of decimal places (default 2).
    """
    if format_type == "text":
        return value.strip()
    try:
        num = _parse_number(value)
        if num is None:
            return value.strip()
        num = round(num, decimal_places)
        if format_type == "percent":
            return f"{num:.{decimal_places}f}%"
        elif format_type == "currency":
            if num < 0:
                return f"-${abs(num):,.{decimal_places}f}"
            return f"${num:,.{decimal_places}f}"
        else:
            return f"{num:.{decimal_places}f}"
    except Exception:
        return value.strip()


# ── Auth middleware ───────────────────────────────────────────────────

if __name__ == "__main__":
    from starlette.applications import Starlette
    from starlette.middleware import Middleware
    from starlette.middleware.base import BaseHTTPMiddleware
    from starlette.responses import JSONResponse
    from starlette.routing import Mount

    VALID_API_KEY = os.environ.get("MCP_API_KEY", "arena-test-key-2026")

    class ApiKeyMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            if request.url.path.startswith("/mcp"):
                api_key = request.headers.get("x-api-key")
                if api_key != VALID_API_KEY:
                    return JSONResponse(
                        {"error": "Unauthorized — provide x-api-key header"},
                        status_code=401,
                    )
            return await call_next(request)

    port = int(os.environ.get("PORT", 10001))

    # Get the underlying ASGI app from FastMCP
    mcp_app = mcp.http_app()

    # Wrap with auth middleware
    app = Starlette(
        routes=[Mount("/", app=mcp_app)],
        middleware=[Middleware(ApiKeyMiddleware)],
    )

    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=port)
