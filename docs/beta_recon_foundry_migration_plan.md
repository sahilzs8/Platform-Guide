# Beta Recon: E2B to Foundry Migration Plan

## Overview

Migrate the beta_recon agent from **E2B sandbox** to **Anthropic Foundry native code execution** for ~4x faster execution (66s vs 259s).

---

## Architecture Comparison

### Current (E2B)
```
User Request → BetaReconPlugin → E2BExecutor → E2B Sandbox
                    ↓                              ↓
              Upload files to /tmp/         Run Python code
                    ↓                              ↓
              Download results ← ─ ─ ─ ─ ─  Write output files
                    ↓
              Save to S3 via FileManager
```

### Target (Foundry)
```
User Request → FoundryBetaReconPlugin → Foundry Files API (upload)
                    ↓
              messages.create() with native code_execution tool
                    ↓
              Parse response for generated file_ids
                    ↓
              Foundry Files API (download)
                    ↓
              Save to S3 via FileManager (existing)
```

---

## Key Architecture Change

> **Foundry's code execution is a native Claude tool**, not a custom function tool.
> The agent doesn't call our `run_python_code` function - Claude directly invokes its built-in `code_execution_20250825` tool.

---

## File Isolation Strategy (Simplified)

**No new database table needed.** The existing `FileManager` pattern handles isolation:

1. **All Foundry API calls are server-side** - Users never have API keys
2. **We control the upload** - Only upload files belonging to the current user
3. **We control the download** - Only download outputs from the current run
4. **We save via FileManager** - Existing user isolation is preserved
5. **Optional cleanup** - Delete Foundry files after download (they're ephemeral)

```python
class FoundryBetaReconPlugin:
    def __init__(self, user_id, file_path_1, file_path_2, ...):
        self.user_id = user_id
        self.foundry_file_ids = {}  # In-memory tracking for this run only
    
    async def before_run(self):
        # Upload user's files to Foundry
        self.foundry_file_ids["input1"] = await foundry_upload(self.file_path_1)
        self.foundry_file_ids["input2"] = await foundry_upload(self.file_path_2)
    
    async def after_run(self, response):
        # Download outputs from Foundry
        output_files = parse_file_ids_from_response(response)
        for filename, file_id in output_files.items():
            content = await foundry_download(file_id)
            # Save via existing FileManager (enforces user isolation)
            await self.file_manager.save_beta_recon_output(content, filename, ...)
        
        # Optional: cleanup Foundry files
        for file_id in self.foundry_file_ids.values():
            await foundry_delete(file_id)
```

---

## Files to Change

### DELETE
| File | Reason |
|------|--------|
| `app/agents/beta_recon/utils/e2b_executor.py` | Replaced by Foundry API calls |

### NEW
| File | Purpose |
|------|---------|
| `app/agents/beta_recon/utils/foundry_executor.py` | Foundry API wrapper for upload/download/execute |

### MODIFY
| File | Changes |
|------|---------|
| `app/agents/beta_recon/plugins/beta_recon_plugin.py` | Replace E2B with Foundry, remove `_EXECUTOR_REGISTRY` |
| `app/agents/beta_recon/agent.py` | Remove custom tools, use direct API call |
| `app/agents/beta_recon/main.py` | Simplify to use Foundry executor |
| `app/agents/beta_recon/beta_recon_master_tool.py` | Update imports |

---

## FoundryExecutor Class

```python
class FoundryExecutor:
    """Wrapper for Anthropic Foundry code execution."""
    
    BETA_CODE_EXEC = "code-execution-2025-08-25"
    BETA_FILES = "files-api-2025-04-14"
    MODEL = "claude-sonnet-4-6"
    
    def __init__(self):
        self.client = AnthropicFoundry(
            api_key=os.getenv("AZURE_ANTHROPIC_API_KEY"),
            base_url=os.getenv("AZURE_ANTHROPIC_API_BASE")
        )
        self.uploaded_file_ids: Dict[str, str] = {}
    
    async def upload_file(self, local_path: str) -> str:
        """Upload file to Foundry, return file_id."""
        response = self.client.beta.files.upload(
            file=Path(local_path),
            betas=[self.BETA_FILES]
        )
        return response.id
    
    async def execute_with_files(
        self, prompt: str, file_ids: List[str], max_tokens: int = 32768
    ) -> dict:
        """Run reconciliation with native code execution tool."""
        content = [{"type": "text", "text": prompt}]
        content.extend([
            {"type": "container_upload", "file_id": fid} 
            for fid in file_ids
        ])
        
        response = self.client.beta.messages.create(
            model=self.MODEL,
            betas=[self.BETA_CODE_EXEC, self.BETA_FILES],
            max_tokens=max_tokens,
            messages=[{"role": "user", "content": content}],
            tools=[{"type": "code_execution_20250825", "name": "code_execution"}]
        )
        return response
    
    async def download_file(self, file_id: str) -> bytes:
        """Download file from Foundry."""
        return self.client.beta.files.download(
            file_id=file_id, 
            betas=[self.BETA_FILES]
        ).read()
    
    async def delete_file(self, file_id: str) -> None:
        """Delete file from Foundry (cleanup)."""
        try:
            self.client.beta.files.delete(file_id=file_id, betas=[self.BETA_FILES])
        except Exception:
            pass  # Best-effort cleanup
```

---

## Environment Variables

### Required
```bash
AZURE_ANTHROPIC_API_BASE=https://<resource>.services.ai.azure.com/anthropic
AZURE_ANTHROPIC_API_KEY=<key>
```

### Remove
```bash
E2B_API_KEY  # No longer needed
```

---

## Standalone Demo Script

Location: `scripts/foundry_code_execution_demo.py`

```bash
python scripts/foundry_code_execution_demo.py \
    --file1 tests/comparison/test_data/sample_payments.csv \
    --file2 tests/comparison/test_data/sample_invoices.csv \
    --goal "Match payments to invoices by amount"
```

This script demonstrates the complete Foundry workflow without any E2B dependencies.

---

## Migration Checklist

### Phase 1: Foundation
- [ ] Create `FoundryExecutor` class
- [ ] Test standalone demo script works

### Phase 2: Integration
- [ ] Refactor `BetaReconPlugin` to use `FoundryExecutor`
- [ ] Update `agent.py` (remove custom tools)
- [ ] Update `main.py` runner
- [ ] Update `beta_recon_master_tool.py` imports

### Phase 3: Cleanup
- [ ] Delete `e2b_executor.py`
- [ ] Remove E2B SDK from requirements
- [ ] Remove `E2B_API_KEY` from env examples

### Phase 4: Testing
- [ ] Run `test_beta_recon_with_paths.py` with real files
- [ ] Run comparison test to verify performance
- [ ] Test multi-user scenarios for isolation

---

## Performance Comparison (from tests/comparison)

| Metric | E2B | Foundry | Improvement |
|--------|-----|---------|-------------|
| Setup Time | 3.90s | 0.01s | 390x faster |
| Upload Time | 0.80s | 15.95s | 20x slower |
| Execution Time | 12.44s | 48.31s | 4x slower (includes LLM) |
| Download Time | 5.56s | 2.21s | 2.5x faster |
| **Total Time** | **259.25s** | **66.48s** | **3.9x faster** |

> Note: E2B "Execution Time" only measures code run time, not LLM latency.
> The ~237s of hidden LLM latency in E2B is the main bottleneck.
