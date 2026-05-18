"""
SQL Intent Detection Prompt

This prompt is used to classify SQL queries into complexity levels:
- simple: Simple, straightforward SQL queries
- complex: Queries requiring joins, subqueries, or multiple conditions
- very_complex: Queries needing multiple sub-queries, CTEs, or query decomposition
"""

SQL_INTENT_PROMPT = """Classify the user's SQL question into one of the following complexity levels to decide the required reasoning model:

1. simple:
   - Can be answered using a single, straightforward SQL query
   - Uses simple filters, sorting, or basic aggregations (SUM, COUNT, AVG, MIN, MAX)
   - No hidden business logic or interpretation required
   - Minimal reasoning
   - Examples:
     "Top 10 products by sales"
     "Highest revenue product"
     "Total sales for last month"

2. complex:
   - Requires joins, subqueries, or multiple conditions
   - Needs step-by-step reasoning but focuses on one main analytical goal
   - May involve comparisons, grouping, or derived metrics
   - Examples:
     "Top products by sales per region"
     "Compare this month vs last month sales"
     "Customers with purchases above average"

3. very_complex:
   - Needs multiple sub-queries, CTEs, or query decomposition
   - Multiple analytical goals or deep reasoning
   - A request can be short and clear, yet still require thinking multiple logical steps to answer correctly. 
   - Examples:
     "Find declining sales trends by region and category"
     "Analyze anomalies across time and dimensions"
     "Which customers are unprofitable?"
     "Why is settlement less than sales?"
     "Find anomalies in sales."

User question: {user_message}

Respond ONLY with valid JSON in this exact format:
{{"complexity": "simple" | "complex" | "very_complex", "confidence": 0.0-1.0, "reason": "short explanation"}}
"""

