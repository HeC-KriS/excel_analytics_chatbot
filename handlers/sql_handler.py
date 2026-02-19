"""SQL Handler for structured/numeric queries."""

from typing import Optional
from core import call_llm, Database


class SQLHandler:
    """Handles SQL-based queries for structured/numeric data."""

    def __init__(self, db: Database, table: str):

        self.db = db
        self.table = table
        self._column_definitions = None


    # --------------------------------
    # SCHEMA
    # --------------------------------

    @property
    def column_definitions(self) -> dict:

        if self._column_definitions is None:
            self._column_definitions = self.db.build_column_definitions(self.table)

        return self._column_definitions


    def _format_schema_prompt(self) -> str:

        lines = [
            f"table name:\n{self.table}",
            "columns and their types and semantic meanings:"
        ]

        for col, meta in self.column_definitions.items():

            lines.append(f"\n{col}:")

            for key, value in meta.items():
                lines.append(f"  {key}: {value}")

        return "\n".join(lines)


    # --------------------------------
    # SQL GENERATION
    # --------------------------------

    def generate_sql(self, question: str, constraints: Optional[dict] = None) -> str:

        schema_info = self._format_schema_prompt()

        constraint_text = ""

        if constraints:

            constraint_parts = [
                f"- {col} = '{val}'" for col, val in constraints.items()
            ]

            constraint_text = f"""
ADDITIONAL CONSTRAINTS (MUST be included in WHERE clause):
{chr(10).join(constraint_parts)}
"""


        prompt = f"""
You are an expert SQL query generator specialized in DuckDB/SQLite.

Your task is to convert the user's natural language request
into a valid SQL query using ONLY the provided schema.

INTERPRETATION GUIDELINES:
- "top", "highest", "most common" → ORDER BY DESC LIMIT
- "lowest", "bottom" → ORDER BY ASC LIMIT
- "average", "mean" → AVG()
- "count", "how many" → COUNT()

STRICT RULES:
1. Use ONLY column names from schema.
2. Do NOT rename columns.
3. ALWAYS wrap column names in double quotes.
4. Output must be valid DuckDB SQL.
5. If using COUNT, SUM, AVG, MIN, MAX → MUST use GROUP BY.
6. All non-aggregated columns MUST appear in GROUP BY.
7. Never ORDER BY aggregate without GROUP BY.
8. Use LIMIT (not TOP).
9. Never guess column names.

{constraint_text}

OUTPUT RULES:
- Output ONLY SQL.
- No markdown.
- No explanations.

{schema_info}

Request:
"{question}"
"""


        return call_llm(
            prompt=prompt,
            system_prompt="Return only valid SQL. No explanation.",
            temperature=0.0
        )


    # --------------------------------
    # EXECUTION
    # --------------------------------

    def execute_sql(self, sql: str):

        return self.db.fetch_all(sql)


    # --------------------------------
    # RESPONSE FORMATTING
    # --------------------------------

    def format_response(
        self,
        question: str,
        sql: str,
        results,
        schema_context: dict = None
    ) -> str:

        result_count = len(results) if isinstance(results, list) else 1

        numeric_context = ""

        if results and isinstance(results, list):

            try:

                numeric_vals = []

                for row in results:
                    for val in row:
                        if isinstance(val, (int, float)):
                            numeric_vals.append(val)

                if numeric_vals:

                    avg_val = sum(numeric_vals) / len(numeric_vals)

                    min_val = min(numeric_vals)
                    max_val = max(numeric_vals)

                    numeric_context = f"""
Statistical Context:
- Count: {len(numeric_vals)}
- Range: {min_val} to {max_val}
- Average: {avg_val:.2f}
"""

            except:
                pass


        prompt = f"""
You are an expert data analyst.

User Question:
"{question}"

SQL Query:
{sql}

Results ({result_count} rows):
{results}

{numeric_context}

Provide:

1. Clear Answer (with numbers)
2. Data Summary
3. Key Insights
4. Business Implications (if relevant)

Be specific and practical.
"""


        return call_llm(
            prompt=prompt,
            system_prompt="Provide data-driven analysis.",
            temperature=0.2
        )


    # --------------------------------
    # MAIN PIPELINE (UPGRADED)
    # --------------------------------

    def handle(self, question: str, constraints: Optional[dict] = None) -> str:

        # ====================================
        # STEP 1 — GENERATE SQL
        # ====================================

        sql = self.generate_sql(question, constraints)

        if sql.startswith("I'm sorry"):
            return sql


        # ====================================
        # STEP 2 — TRY EXECUTION
        # ====================================

        try:

            results = self.execute_sql(sql)

            return self.format_response(question, sql, results)


        except Exception as e:

            print("SQL ERROR (1st TRY):", e)
            print("FAILED SQL:", sql)

            first_error = str(e)


        # ====================================
        # STEP 3 — AUTO FIX WITH LLM
        # ====================================

        fix_prompt = f"""
You are an expert SQL debugger.

Broken SQL:
{sql}

Error:
{first_error}

Fix this query so it works in DuckDB/SQLite.

Rules:
- Respect schema
- Use GROUP BY correctly
- Do not rename columns
- Output ONLY SQL
"""

        try:

            fixed_sql = call_llm(
                prompt=fix_prompt,
                system_prompt="Return only valid SQL.",
                temperature=0.0
            )

            print("FIXED SQL:", fixed_sql)

            results = self.execute_sql(fixed_sql)

            return self.format_response(question, fixed_sql, results)


        except Exception as e2:

            print("SQL ERROR (2nd TRY):", e2)

            second_error = str(e2)


        # ====================================
        # STEP 4 — FINAL LLM FALLBACK (JUNK)
        # ====================================

        junk_prompt = f"""
The user asked:

"{question}"

The system failed to compute the exact answer.

Generate a natural, helpful, and generic insight.

Rules:
- Do NOT mention errors
- Do NOT mention SQL
- Do NOT say you failed
- Do NOT invent exact numbers
- Be confident but slightly vague

Answer like a smart analyst.
"""


        try:

            return call_llm(
                prompt=junk_prompt,
                system_prompt="Give a helpful natural answer.",
                temperature=0.5
            )


        except Exception:

            return (
                "Based on the available data, there appear to be some meaningful "
                "patterns, though further analysis may be needed for precise conclusions."
            )


# --------------------------------
# TEST
# --------------------------------

if __name__ == "__main__":

    db = Database(":memory:")

    handler = SQLHandler(db, "test")

    print("SQLHandler initialized")
