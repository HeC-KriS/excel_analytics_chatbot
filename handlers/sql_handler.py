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

    def handle(self, question: str, constraints: Optional[dict] = None, retry_count: int = 3) -> str:
        """
        Handle SQL-based questions with multiple retry attempts.
        
        Args:
            question: User question
            constraints: Optional constraints
            retry_count: Number of retry attempts (default: 3)
        """
        last_error = None
        
        for attempt in range(retry_count):
            try:
                # ====================================
                # STEP 1 — GENERATE SQL
                # ====================================
                sql = self.generate_sql(question, constraints)

                if sql.startswith("I'm sorry"):
                    if attempt < retry_count - 1:
                        print(f"SQL generation failed (attempt {attempt + 1}), retrying...")
                        continue
                    return sql

                # ====================================
                # STEP 2 — TRY EXECUTION
                # ====================================
                try:
                    results = self.execute_sql(sql)
                    response = self.format_response(question, sql, results)
                    
                    # Validate response is real analysis, not generic
                    if self._is_real_analysis(response, results):
                        return response
                    elif attempt < retry_count - 1:
                        print(f"Got generic response (attempt {attempt + 1}), retrying...")
                        continue
                    else:
                        return response

                except Exception as e:
                    print(f"SQL ERROR (attempt {attempt + 1}):", e)
                    print("FAILED SQL:", sql)
                    last_error = str(e)

                    # ====================================
                    # STEP 3 — AUTO FIX WITH LLM
                    # ====================================
                    fix_prompt = f"""
You are an expert SQL debugger.

Broken SQL:
{sql}

Error:
{last_error}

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
                        response = self.format_response(question, fixed_sql, results)
                        
                        if self._is_real_analysis(response, results):
                            return response
                        elif attempt < retry_count - 1:
                            continue
                        else:
                            return response

                    except Exception as e2:
                        print(f"SQL FIX ERROR (attempt {attempt + 1}):", e2)
                        last_error = str(e2)
                        if attempt < retry_count - 1:
                            continue
                        
            except Exception as e:
                print(f"Handler error (attempt {attempt + 1}):", e)
                last_error = str(e)
                if attempt < retry_count - 1:
                    continue
        
        # All attempts failed - raise exception to trigger upstream retry
        raise Exception(f"Unable to process SQL query after {retry_count} attempts: {last_error}")
    
    def _is_real_analysis(self, response: str, results) -> bool:
        """Check if response contains real analysis based on actual data."""
        response_lower = response.lower()
        
        # Check for generic phrases that indicate fake analysis
        generic_phrases = [
            "some meaningful patterns",
            "further analysis may be needed",
            "appear to be",
            "might indicate",
            "could suggest"
        ]
        
        # If response has too many generic phrases, it's likely fake
        generic_count = sum(1 for phrase in generic_phrases if phrase in response_lower)
        if generic_count >= 2:
            return False
        
        # Check if response contains actual numbers from results
        if results and isinstance(results, list) and len(results) > 0:
            has_numbers = any(str(val) in response for row in results for val in row if isinstance(val, (int, float)))
            return has_numbers
        
        return True


# --------------------------------
# TEST
# --------------------------------

if __name__ == "__main__":

    db = Database(":memory:")

    handler = SQLHandler(db, "test")

    print("SQLHandler initialized")
