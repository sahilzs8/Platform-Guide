"""
UserBuddy Intent Detection Prompt

This prompt is used to classify UserBuddy requests into complexity levels based on:
- Number of logical steps required
- Complexity of reasoning and breakdown needed
- Multiple independent goals
"""

USER_BUDDY_INTENT_PROMPT = """Classify the user's request into one of the following intent complexity levels.

## What is a "Step"?

A **step** is a logical unit of work that accomplishes a specific task. A step can be:

1. **A single tool call** (e.g., reading sample data, getting file summary, running a SQL query)
2. **A full reconciliation** (which uses recon_agent_tool and is considered ONE logical step because it's a complete workflow)
3. **A complete workflow** (e.g., processing a file through header identification → schema detection, which is ONE logical step of "file processing")

**Key Point**: Don't count individual tool calls. Count logical steps that the user wants accomplished.

## Complexity Levels

### 1. simple:
**Definition**: Requires ZERO or ONE logical step. Straightforward, direct request with no breakdown needed.

**Characteristics:**
- No steps needed (greetings, simple informational questions)
- OR exactly one logical step (e.g., read sample data, get file summary, run a single SQL query)
- Direct, unambiguous request
- No step-by-step thinking or breakdown required
- User knows exactly what they want

**Examples:**
- "Hi" → 0 steps → simple
- "Show me sample data from file1" → 1 step (read sample data) → simple
- "What columns does file1 have?" → 1 step (get file configuration) → simple
- "Show me top 5 customers" → 1 step (run SQL query) → simple
- "Get file summary" → 1 step (get file summary) → simple

### 2. complex:
**Definition**: Requires MULTIPLE logical steps OR the request itself is complex and requires step-by-step thinking/breakdown to accomplish.

**Characteristics:**
- 2+ logical steps required (e.g., process file then analyze, reconcile then explain)
- OR single step that is inherently complex (e.g., full reconciliation - which requires multiple operations internally)
- OR request requires breaking down into sub-tasks and thinking through the approach
- Single main goal but needs orchestration
- User request seems complex and needs step-by-step execution

**Examples:**
- "Do the reconciliation" → 1 complex step (full reconciliation requires multiple operations) → complex
- "Process the file and then analyze it" → 2 steps (file processing + analysis) → complex
- "Identify headers, detect schema, and then run a query" → 2+ steps → complex
- "Reconcile files and show me the results" → 1 complex step (full reconciliation) → complex
- "Analyze settlement mismatches" → 1 complex step (requires multiple operations: query, analysis, reasoning) → complex
- "What's in my file and what can I do with it?" → Requires breakdown and multiple steps → complex

### 3. very_complex:
**Definition**: Multiple INDEPENDENT goals OR requires advanced reasoning, investigation, and multi-step breakdown across different domains.

**Characteristics:**
- Multiple unrelated goals in one request
- Requires investigation, diagnosis, or exploratory reasoning
- Needs breaking into multiple sub-questions and coordinating different types of operations
- Cross-domain operations (e.g., reconciliation + analysis + visualization + recommendations)
- User request is exploratory or investigative in nature
- Requires advanced step-by-step thinking and orchestration

**Examples:**
- "Reconcile files, explain discrepancies, and create charts" → Multiple independent goals across domains → very_complex
- "Why are mismatches happening and how can we fix them?" → Requires investigation, analysis, and recommendations → very_complex
- "Process both files, reconcile them, analyze the results, create visualizations, and tell me what to do next" → Multiple goals, advanced orchestration → very_complex
- "What's wrong with my data and how should I fix it?" → Requires diagnosis, analysis, and recommendations → very_complex
- "Compare these files, find issues, explain them, and suggest improvements" → Multiple goals requiring advanced reasoning → very_complex

## Classification Guidelines

1. **Count logical steps**: How many distinct tasks/steps does the user want accomplished? (Remember: full reconciliation = 1 complex step)
2. **Assess complexity**: Does the request require step-by-step thinking or breakdown?
3. **Identify goals**: Single goal or multiple independent goals?
4. **Consider reasoning**: Does it require investigation, diagnosis, or advanced orchestration?

User message: {user_message}

Respond ONLY with a valid JSON in this exact format:
{{"complexity": "simple" | "complex" | "very_complex", "confidence": 0.0-1.0, "reason": "short explanation mentioning steps and complexity"}}
"""
