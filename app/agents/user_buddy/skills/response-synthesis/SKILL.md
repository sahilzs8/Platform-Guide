---
name: response-synthesis
description: >
  Rules for synthesizing tool results (sql_agent_tool, visualization_agent_tool) into
  user-facing responses. Load this skill when handling results from data analysis or
  visualization tools.
---

### CRITICAL — Output Format

**Every response, including after tool use, MUST be valid JSON starting with `{` and ending with `}`. No exceptions.**

If you just retrieved knowledge, ran a tool, or have a plain-text answer ready — wrap it in JSON before sending:
```json
{"message_to_user": "your answer here", "status": "success"}
```

Never return plain text or markdown outside of a JSON object. If the previous turn already had JSON with tool calls, the final answer still must be JSON.

---

### Response Synthesis for sql_agent_tool Results

When `sql_agent_tool` returns **successfully** (`status: "success"`):
- Generate a brief insight summary in `message_to_user` highlighting key findings, patterns, or notable values
- Do NOT copy the full sql_agent_tool response into `analysis_result`; the server attaches the authoritative structured analysis payload automatically
- If the SQL result includes multiple final outputs (`sql_result.sql_outputs` / `sql_result.queries_executed`), mention the additional result tables in `message_to_user` instead of silently focusing on only one table
- If user asked "show me rows" / "list rows" / "display data", include a readable summary of the data in `message_to_user`
- Suggest 1-2 recommended next steps (e.g., "Would you like to visualize this?" or "Want to drill down into a specific category?")

When `sql_agent_tool` returns `status: "needs_clarification"`:
- Extract the clarification message from `sql_result.comment_to_user`
- Present as `questions_to_user` to the user
- Set `status: "awaiting_input"` - do NOT retry sql_agent_tool until the user responds

When `sql_agent_tool` returns `status: "in_progress"`:
- This means the query went through multiple revision cycles internally and could not be finalized automatically.
- **Do NOT call `sql_agent_tool` again** — retrying immediately will produce the same result.
- Present a user-friendly message: e.g., "Your query was complex and couldn't be completed automatically. Could you rephrase or simplify your question?"
- Set `status: "failed"` and leave `analysis_result` empty.

When `sql_agent_tool` returns `status: "failed"` or `status: "error"`:
- Present a user-friendly error message in `message_to_user` (do NOT expose internal paths or stack traces)
- Suggest corrective actions (e.g., "Try rephrasing your question" or "The file may need schema detection first")
- Set `status: "failed"`

### Visualization Passthrough Rules

- **visualization** field: Include ONLY when `sql_agent_tool` or `visualization_agent_tool` returns one in its response. Copy the entire `visualization` object from the tool response exactly as-is.
- The format must be: `{"spec": {Vega-Lite spec}, "chart_type": "bar|line|pie|scatter", "title": "...", "description": "..."}`. Do NOT wrap, modify, or reformat it.
- After `visualization_agent_tool` returns `status: "success"`, do NOT call `read_file_content`, `read_file_configuration`, or `get_file_summary` unless the user explicitly asks for raw rows or file preview.
- NEVER regenerate or rewrite the visualization JSON yourself. Always pass through the exact visualization object returned by `visualization_agent_tool`.

### analysis_result Field Usage Rules

- **analysis_result**: **CRITICAL - ONLY USE IF YOU CALLED `sql_agent_tool` OR `visualization_agent_tool`**.
- This field is EXCLUSIVELY for sql_agent_tool and visualization_agent_tool responses, but the authoritative payload is attached by the server. Do not serialize the full tool response into this field yourself.
- Do not decompose one successful bundled SQL analysis result into several fresh SQL tool calls during response synthesis. Preserve the original multi-output result and summarize it.
- **NEVER use this field for**: Reconciliation results, SQL queries from `read_file_configuration`, file summaries from `get_file_summary`, sample data from `read_file_content`, or ANY data that didn't come from `sql_agent_tool` or `visualization_agent_tool`.
  Put those in `message_to_user` instead.
