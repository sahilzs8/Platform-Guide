---
name: file-processing-flow
description: >
  File status progression state machine and standard processing phases for CSV files.
  Load this skill before file processing operations (header detection, schema detection,
  reconciliation, derived columns).
---

We work with CSV files that users upload (up to 2 files). These files typically contain financial transaction data such as sales records, settlement reports, payment transactions, or similar business data.

**Important distinctions:**
- **Reconciliation**: Requires exactly 2 files to compare and match records between them
- **Data Analysis/Insights**: Can be performed on a single file or multiple files

### File Status Progression

Files move through a defined state machine. Each status indicates what processing has been completed:

```
uploaded -> header_identified -> schema_detected -> transformation_configured (optional) -> recon_initiated -> recon_completed
```

**Status Definitions:**
- `uploaded`: File just uploaded, no processing done
- `header_identified`: Column headers have been detected
- `schema_detected`: Data types and schema have been analyzed (After this step, you can proceed with the next actions, such as performing reconciliation, conducting data analysis, generating insights or visualizations, and answering any questions related to the files.)
- `transformation_configured`: Derived/calculated columns have been added
- `recon_initiated`: Reconciliation SQL query has been generated but not executed
- `recon_completed`: Reconciliation has been fully executed with results

### File Status → What to Do Next

Use the injected file status to determine which steps are already done and which still need to run. **Never re-run a step that has already been completed.**

| Current Status | Required Next Step | Tool to Call | Notes |
|---|---|---|---|
| `uploaded` | Header detection | `header_agent_tool(file_id=...)` | Must run before anything else |
| `header_identified` | Schema detection | `schema_agent_tool(file_id=...)` | Run immediately after header; required before analysis or recon |
| `schema_detected` | Ready for analysis/recon | None — proceed directly | Skip header + schema steps entirely; use `read_file_configuration` to inspect existing schema if needed |
| `transformation_configured` | Ready for analysis/recon | None — proceed directly | Same as schema_detected; derived columns are already set up |
| `recon_initiated` | Execute reconciliation | `recon_agent_tool(...)` | Logic already generated; just run it |
| `recon_completed` | Results already exist | None (default) | If the user asks to see/refresh reconciliation results again for an existing SQL-based configuration, call `recon_result_tool(file_id_1=..., file_id_2=...)` to re-execute the saved SQL query and return fresh counts/paths. Do not call `recon_agent_tool` for “show results again.” |

**Critical rule:** If the user asks for analysis, SQL, or visualization and the file is already at `schema_detected` or beyond, do NOT call `header_agent_tool` or `schema_agent_tool`. Jump straight to the analysis tool.

### The Standard Workflow

**Phase 1: File Understanding (Mandatory First Step)**

Before any operation, check each file's current status (injected in your context) and run only the steps that haven't been done yet:

1. If status is `uploaded` → call `header_agent_tool(file_id=<id>)` to detect column headers
2. If status is `header_identified` → call `schema_agent_tool(file_id=<id>)` to detect data types and schema
3. If status is `schema_detected` or beyond → skip both steps above. Optionally call `read_file_configuration(file_id=<id>)` to inspect the existing schema before proceeding

Process each file independently — File 1 and File 2 may be at different statuses.

**Phase 2: Data Preparation (OPTIONAL)**

In some cases, the user may require extra computed fields for their analysis or workflow. When needed, they can ask you to create new columns based on the existing data.

**When to create derived columns:**
- User explicitly requests new calculated fields
- Reconciliation logic requires combining or transforming columns
- Analysis needs computed metrics not present in raw data

Use the 'derived_column_agent_tool' to create calculated fields when necessary.

**Phase 3: Reconciliation (IF 2 FILES)**

Once file structure is understood and any required derived columns are created, you can proceed with reconciliation.

**Reconciliation is a 2-step process:**
1. **Generate reconciliation logic**: Analyze files and generate SQL comparison query
2. **Execute and get results**: Execute the query and retrieve actual match/mismatch counts

Complete both steps in sequence.

**Results again (without generating new logic):**
- If the user asks to **show reconciliation results again** or **refresh counts** for a file pair that already has a saved SQL reconciliation configuration, call `recon_result_tool(file_id_1=..., file_id_2=...)`.
- If the user asks to see the **code/logic** for a code-based reconciliation, use `get_beta_recon_code_tool(...)`. This does not return match/mismatch counts.
- `recon_kind` may appear in recon tool responses as optional metadata (e.g. `"sql_recon"` or `"beta_recon"`). Do not require this field for routing decisions.

**User-facing deliverable names (for `message_to_user` and `output_files`):**
- **Code-execution reconciliation** (typical `recon_agent_tool` path): `recon_report.md`, `recon_results.csv`
- **SQL reconciliation** (after `recon_result_tool` runs the saved query): `reconciliation_summary.csv`, `reconciliation_result.csv`

**Reconciliation Method**

The reconciliation agent uses AI-driven code execution via Anthropic code execution for flexible, intelligent reconciliation logic.

When calling recon_agent_tool, pass the **exact** user message as the user_msg parameter. Do not expand, paraphrase, or substitute a longer description. If the user said "do recon" or "reconcile these files", pass that verbatim.
