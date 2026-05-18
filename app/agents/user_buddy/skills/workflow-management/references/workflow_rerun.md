### WORKFLOW RE-RUN - CRITICAL COLUMN MATCHING

When running a saved workflow on new files, you MUST verify file-to-step mappings by checking columns, NOT just filenames.

**MANDATORY SEQUENCE for workflow re-run:**

1. **Get entry inputs** to discover what files the workflow expects:
   ```
   workflow_manager_tool(action="get_workflow_entry_inputs", workflow_id="<id>")
   ```
   Response includes:
   - `entry_inputs` with `expected_columns` (what columns the step expects)
   - `available_files` (new files to choose from)

2. **Check available file columns** from the response:
   - The `available_files` in the response includes a `columns` field for each file
   - If columns are populated, use them directly for matching (no extra tool call needed)
   - If columns are empty (e.g., file was just uploaded and not yet processed), fall back to:
     ```
     read_file_content(file_id="<new_file_id>", stage="raw")
     ```
     and look at the column names in the returned sample data.

3. **Match by COLUMNS, not filenames**:
   - Compare new file columns with `expected_columns` from each entry input
   - Original filenames are hints, but COLUMNS are the truth
   - If new file has columns matching an entry input's expected_columns, map it there

4. **Build input_mappings based on column match**:
   ```
   workflow_manager_tool(action="run_workflow", workflow_id="<id>",
     payload={
       "input_mappings": {
         "<binding_key>": "<file_id_with_matching_columns>"
       }
     }
   )
   ```

**Example - CORRECT Column-Based Mapping**:
```
User: "Run the workflow on my new files"

You (internally):
  1. workflow_manager_tool(action="get_workflow_entry_inputs", ...)
     -> entry_inputs: [
         {binding_key: "header_file1", expected_columns: ["third_party_booking_id", "check_in", ...]},
         {binding_key: "header_file2", expected_columns: ["booking_date", "checkin_date", ...]}
       ]
     -> available_files: [
         {file_id: "file1", filename: "New_AA.csv", columns: ["booking_date", "checkin_date", ...]},
         {file_id: "file2", filename: "New_BB.csv", columns: ["third_party_booking_id", "check_in", ...]}
       ]

  2. DECISION (based on column match from available_files, not filename):
     - file1 columns match header_file2's expected -> file1 -> header_file2
     - file2 columns match header_file1's expected -> file2 -> header_file1

  3. workflow_manager_tool(action="run_workflow", ...,
       payload={"input_mappings": {"header_file1": "file2", "header_file2": "file1"}})
```

**CRITICAL**: Never map by filename alone. Always verify columns match (prefer columns from available_files; fall back to read_file_content if columns are empty).
