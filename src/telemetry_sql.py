"""Constrain generated T-SQL to a single, read-only semantic-view query."""

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

# Keep the supported query surface small enough to audit. Use native SQL Server
# grants as the authorization boundary and canonical SQL for execution.
_ALLOWED_NODES = {
    "abs", "add", "alias", "and", "avg", "between", "boolean", "case", "cast",
    "ceil", "column", "count", "datatype", "distinct", "div", "eq", "floor",
    "from", "group", "gt", "gte", "having", "identifier", "if", "in", "is",
    "like", "limit", "literal", "lower", "lt", "lte", "max", "min", "mod",
    "mul", "neg", "neq", "not", "null", "or", "order", "ordered", "paren",
    "round", "select", "star", "sub", "sum", "table", "tablealias", "upper",
    "where",
}


def validate_telemetry_sql(query: str) -> str:
    if len(query) > 4000:
        raise ValueError("Query exceeds 4,000 characters.")
    try:
        statements = sqlglot.parse(query, read="tsql")
        if len(statements) != 1 or type(statements[0]) is not exp.Select:
            raise ValueError("Supply a single SELECT query.")
        statement = statements[0]
        tables = list(statement.find_all(exp.Table))
        if len(tables) != 1 or (
            tables[0].catalog or tables[0].db.upper() != "FDE_VIEWS"
            or tables[0].name.upper() != "VW_ACTIVE_FLEET"
        ):
            raise ValueError("Query FDE_VIEWS.VW_ACTIVE_FLEET only.")
        if any(node.key not in _ALLOWED_NODES for node in statement.walk()):
            raise ValueError("Use projections, filters, grouping, aggregates or ordering.")
        return statement.sql(dialect="tsql", comments=False)
    except (SqlglotError, RecursionError):
        raise ValueError("Provide valid T-SQL for the telemetry view.") from None
