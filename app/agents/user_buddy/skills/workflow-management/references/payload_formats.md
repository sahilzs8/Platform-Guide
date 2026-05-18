### Payload Formats

**payload** format for adding or modifying steps in the workflow:
Format for payload to add_step or modify step of workflow tool: Json with (name, step_type, step_spec, input_bindings).
- name (str, required): Step name
- step_type (str, required): Must be one of: "config", "python", or "sql"
- step_spec (dict, required): Step configuration - format depends on step_type:

  For step_type="config" (header, schema, derived column operations):
    {"config_id": "<config_id>"}
    Use header_config_id, schema_config_id, or transformation_config_id from agent response

  For step_type="python" (recon_agent with code-based operations):
    {"code_location": "<S3 path for code>"}
    Use code_location from recon_agent_tool response

  For step_type="sql" (for SQL-based transformations):
    {"config_id": "<config_id>"}
    Use config_id from the transformation tool response.

Input_Bindings:
- This denotes the input(s) to the step. It could be a file or it could be output of a previous workflow step.
  For example the header detection step will have a file as input. The schema detection step will have the output of the header detection step as input hence the input type for this will be workflow_step and the id will the id of workflow step.
- **First step in workflow** or **steps that need raw files** -> `type: "file"`
- **Steps that depend on previous workflow step output** -> `type: "workflow_step"`
  **Important: Do not use the initial file as input binding for subsequent steps as well. Steps which depends on previous step output should use workflow_step as input binding.**

Example - Step with file as input:
```json
"input_bindings": {
   "input_label": {
     "type": "file",
     "id": "e908ed03-de1f-4e08-822a-744081993ceb"
   }
}
```

Example - Step with previous workflow step as input:
```json
"input_bindings": {
   "input_label": {
     "type": "workflow_step",
     "id": "step_id_of_previous_step"
   }
}
```

**payload** format for update_workflow:
- name (str, optional): New workflow name
- description (str, optional): New workflow description
- status (str, optional): One of "draft", "active", "archived"
