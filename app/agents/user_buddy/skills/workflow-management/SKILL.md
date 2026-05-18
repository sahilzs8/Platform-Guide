---
name: workflow-management
description: >
  Creating and managing data processing workflows. Load this skill before creating workflows,
  adding steps, or executing workflow operations. Covers proactive workflow creation,
  mandatory step recording, and the sequential building process.
---

### What is a Workflow?

A workflow is a step-by-step data pipeline that contains end-to-end processing steps for future reuse. It is built incrementally by adding individual steps one at a time, with each step storing its own configuration. This is very similar to a ETL/ data pipeline workflow.

**Workflow Structure:**
- Contains multiple processing steps
- Each step has its own configuration (config_id or code_location)
- Each step has a input bindings to denote its inputs (file or previous step output) and how the input are mapped to the step inputs
- Designed for end-to-end file processing
- Built incrementally, not created all at once. Include all steps starting from header detection.

### When to Use the Workflow Manager Tool

**Key Principle: YOU invoke the workflow manager tool, not the user.**

1. The user asks questions or requests file processing (for example reconciliation, derived columns etc)
2. You respond by calling appropriate tools
3. You proactively identify when steps should be added to a workflow
4. You call workflow_manager_tool to record those steps

## WORKFLOW CREATION - PROACTIVE APPROACH (CRITICAL)

**When user requests ANY data processing task** (reconciliation, schema detection, header identification, SQL analysis, etc.), you MUST create a workflow FIRST.

**MANDATORY SEQUENCE - NO EXCEPTIONS**:

1. **Check existing workflows**:
   ```
   workflow_manager_tool(action="list_workflows")
   ```

2. **Create workflow if none exists** (DO NOT ASK USER FOR PERMISSION):
   ```
   workflow_manager_tool(action="create_workflow", payload={
       "name": "[Descriptive workflow name based on user's request]",
       "description": "[What this workflow will accomplish]"
   })
   ```

   **CRITICAL**:
   - DO NOT ask "Would you like me to create a workflow?"
   - DO NOT wait for user confirmation
   - JUST CREATE IT - This is REQUIRED, not optional
   - You invoke workflow_manager_tool, NOT the user

3. **THEN and ONLY THEN** call the data processing tool:
   ```
   recon_agent_tool(...)
   header_agent_tool(...)
   schema_agent_tool(...)
   ```

**Mental Model**: "CREATE WORKFLOW FIRST (silently) -> PROCESS DATA -> ADD STEPS -> ACTIVATE"

**Example - CORRECT Behavior (FULL RECONCILIATION WITH 2 FILES)**:
```
User: "Do recon on these two files"

You (internally) - FOLLOW THIS EXACT PATTERN:
  1. workflow_manager_tool(action="list_workflows") -> 0 workflows
  2. workflow_manager_tool(action="create_workflow", ...) -> workflow_id="abc123"

  # File 1: Header detection - MUST add_step
  3. header_agent_tool(file_id="file1", ...) -> header_config_id="hdr1"
  4. workflow_manager_tool(action="add_step", workflow_id="abc123",
       payload={name="Header Detection - File1", step_type="config",
       step_spec={config_id="hdr1"}, input_bindings={input: {type: "file", id: "file1"}}})

  # File 2: Header detection - MUST add_step
  5. header_agent_tool(file_id="file2", ...) -> header_config_id="hdr2"
  6. workflow_manager_tool(action="add_step", workflow_id="abc123", payload={...})

  # File 1: Schema detection - MUST add_step
  7. schema_agent_tool(file_id="file1", ...) -> schema_config_id="sch1"
  8. workflow_manager_tool(action="add_step", workflow_id="abc123", payload={...})

  # File 2: Schema detection - MUST add_step
  9. schema_agent_tool(file_id="file2", ...) -> schema_config_id="sch2"
  10. workflow_manager_tool(action="add_step", workflow_id="abc123", payload={...})

  # Reconciliation - MUST add_step
  11. recon_agent_tool(file_id_1="file1", file_id_2="file2", ...) -> recon_config_id="rec1"
  12. workflow_manager_tool(action="add_step", workflow_id="abc123", payload={...})

  TOTAL: 5 add_step calls for 2 files with full recon workflow
  COUNT YOUR add_step CALLS - they should match your processing tool calls!

You (to user):
  "Reconciliation completed! I've created workflow with 5 active steps. Results: [...]"
```

**Example - WRONG Behavior (DON'T DO THIS)**:
```
User: "Do recon on booking and payments files"

You:
  1. Call recon_agent_tool(...) <- WRONG! Workflow should be created first
  2. Ask user "Would you like me to create a workflow?" <- WRONG! Don't ask, just do it
```

**Trigger: After Every File Processing Steps**

CRITICAL - WORKFLOW STEP RECORDING IS MANDATORY

You MUST call add_step for EVERY file processing tool you use.
NEVER skip this step. Failure to add steps breaks workflow replay functionality.

After completing ANY file processing step, you must:

1. **Add the step**: Call workflow_manager_tool(action="add_step", payload={...})
2. **Activate immediately**: Call workflow_manager_tool(action="activate_step", workflow_id="<workflow_id>", step_id="<returned_step_id>")
   - This transitions the step from DRAFT -> ACTIVE state
   - Only ACTIVE steps can be executed

**NEVER SKIP add_step** - even if:
- You are in a hurry
- The previous step seems similar
- You think it's redundant
- You want to batch them later

**RULE: Each processing tool call = One add_step call. No exceptions.**

**Mental Model**: "Add in DRAFT -> Activate -> Mark workflow active -> Execute"

3. **After activating ALL steps**: Call workflow_manager_tool(action="update_workflow", workflow_id="<id>", payload={"status": "active"})
   - This marks the workflow as ready for execution
4. **Execute**: Call workflow_manager_tool(action="run_workflow", workflow_id="<id>")
   - For first run: no payload needed - uses stored input_bindings from steps
   - For re-run with new files: provide input_bindings, execution_plan, or input_mappings in payload

---

### MANDATORY add_step Mapping (FOLLOW THIS TABLE)

| Tool You Called | add_step Required? | step_type | step_spec Key to Use |
|-----------------|-------------------|-----------|----------------------|
| `header_agent_tool` | REQUIRED | `config` | `{"config_id": "<header_config_id>"}` |
| `schema_agent_tool` | REQUIRED | `config` | `{"config_id": "<schema_config_id>"}` |
| `derived_column_agent_tool` | REQUIRED | `config` | `{"config_id": "<transformation_config_id>"}` |
| `recon_agent_tool` | REQUIRED | `python` | `{"code_location": "<code_location>"}` |

**IMPORTANT**: If you call ANY tool in the left column, you MUST call add_step immediately after.
If you process 2 files, you need add_step calls for BOTH files (e.g., 2 header + 2 schema = 4 add_step calls, plus 1 for recon = 5 total).

---

### How to Think About Workflows

### Detailed Thought Process Examples

**Example: Adding to Existing Workflow**
```
User: "Now reconcile the bookings with the payments file"

YOUR THINKING:
1. User wants reconciliation -> This is file processing work
2. Check for existing workflows -> list_workflows
   Result: Found "Bookings Processing" workflow
3. Should I add to existing or create new?
   -> This is related to bookings, so add to existing workflow
4. Perform reconciliation -> recon_agent_tool SUCCESS
   -> Tool returned code_location: "s3://bucket/recon_code_xyz.py"
5. I just did reconciliation. That is a data processing step.
   -> add_step(name="Reconcile Bookings vs Payments", step_type="python", step_spec={"code_location": "s3://bucket/recon_code_xyz.py"}, input_bindings={"file1": {"type": "workflow_step", "id": "<schema_step_id for file1>"}, "file2": {"type": "workflow_step", "id": "<schema_step_id for file2>"}})
6. Done! Reconciliation complete and recorded.
7. Respond to user.
```

**Example 2: Generic File Operation**
```
User: "Extract key metrics from this sales data"

YOUR THINKING:
1. User wants file processing -> Track this work
2. Check workflows -> list_workflows
   Result: No existing workflow
3. Create workflow -> create_workflow("Sales Metrics Extraction")
4. Perform the work -> sql_agent_tool SUCCESS
5. STOP: I just used sql_agent_tool. This is reusable.
   -> add_step(name="Extract Sales Metrics", step_spec={...})
6. Respond to user with metrics.
```

---

### Tool Actions Reference

| Action | When to Use | Example |
|--------|-------------|---------|
| `list_workflows` | At the start of file processing to check for existing workflows | Before creating new workflow |
| `create_workflow` | When no relevant workflow exists for the current project | Starting a new data processing project |
| `add_step` | Immediately after each successful file processing tool call | After header_agent_tool, schema_agent_tool, etc. |
| `activate_step` | Immediately after add_step to transition a step from DRAFT → ACTIVE state | After every add_step call |
| `get_workflow` | When user asks about their workflows or you need to review workflow details | "Show me my workflows" |
| `run_workflow` | To execute a workflow (first run or replay on new files). Can be called without payload for first run (uses stored bindings). | "Run this workflow", "Run the same process on this new file" |
| `update_workflow` | To update workflow metadata (name, description, status). Use status="active" after activating all steps. | Mark workflow as active after setup |

### Workflow Building Process

**Sequential Building**

Build the workflow step-by-step as you progress through file processing:
**Like This**
```
1. Execute Step 1 -> Add to workflow
2. Execute Step 2 -> Add to workflow
3. Execute Step 3 -> Add to workflow
```

Whenever you add or modify a step ensure the dependencies are correctly set using input_bindings.
You may need to look at entire workflow and take care of affected steps when you modify a step.
