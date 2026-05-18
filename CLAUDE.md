# CLAUDE.md

This file provides critical guidance for Claude Code when working with this repository.

**📚 Detailed Documentation**: See `.claude/` folder for comprehensive guides.

## Critical Rules

### Database Operations
- **ALWAYS** use async: `async with get_db() as db:`
- **NEVER** use sync database calls or blocking operations
- Use `@transaction` decorator for write operations
- Queries should go through repositories, not raw SQL in services

### File Operations
- **ALWAYS** use `FileManager` for file access - never direct file I/O
- Support both file IDs (UUID) and local paths in workflow inputs
- File resolution auto-detects UUID vs path format

### Configuration Resolution
- Check if `config_data` exists before resolving `config_id`
- Workflows auto-resolve missing configs before execution
- Support both embedded configs and config references

### Code Organization
- Follow repository pattern: Controller → Service → Repository → Database
- Keep business logic in services, not API routes
- All agents inherit from `BaseAgentRunner`
- Split large tools into focused, single-purpose tools

### Testing
- Run `pytest` before committing
- Use `uv run python <script>` to use project environment
- Test workflows with `verify_workflow.py`

### Change Process
Before implementing any code changes:
1. **Analyze** the current code and understand the requirements
2. **Provide Diff Summary** with:
   - Files to be modified
   - Functions/methods affected
   - Key logic changes (pseudo code or brief description)
   - Example code snippets showing before/after
3. **Wait for confirmation** before making changes
4. **Implement** only after approval

**Diff Summary Format**:
```
# Proposed Changes

## Change 1: One line description of change
### File: path/to/file.py

#### Function: function_name (lines X-Y)
**Current**: Brief description of current behavior
**Proposed**: Brief description of new behavior

**Change Summary**:
- What features added / modified (one or more bullet points as needed)
- How is it done? (one or more bullet points as needed)

#### Change Preview
**Code Snippet** (pseudo code or key lines):
# Before
old_code_pattern()

# After
new_code_pattern()
```

## Quick Commands

```bash
# Development
uv sync                          # Install dependencies
docker-compose up               # Start all services
uv run uvicorn app.main:app --reload  # Run FastAPI

# Database
cd app && alembic upgrade head  # Run migrations
uv run python query_workflow_steps.py  # Query DB

# Testing
pytest                          # Run tests
python verify_workflow.py       # Test workflow engine
```

**Full command reference**: `.claude/commands.md`

## Architecture Overview

**Tech Stack**: FastAPI + SQLAlchemy 2.0 (AsyncPG) + PostgreSQL + Google ADK + Redis + Qdrant

**Key Patterns**:
- **Multi-Agent**: Master-coordinator with specialized sub-agents (User Buddy → Coordinator/Analyst)
- **Workflows**: DAG-based execution engine with topological sort (config/sql/python steps)
- **Sessions**: PostgreSQL-backed agent sessions with state persistence
- **Files**: S3 primary storage, local tmp for processing, FileManager for access

**Key Directories**:
- `/app/api/routes/` - FastAPI endpoints
- `/app/services/` - Business logic
- `/app/repositories/` - Data access
- `/app/agents/` - Agent definitions and tools
- `/app/etl_engine/workflow_engine/` - DAG workflow engine

**Detailed architecture**: `.claude/architecture.md`

## Development Guides

### Adding New Features
- **New Agent**: `.claude/development-guide.md#adding-a-new-agent`
- **New Workflow Step**: `.claude/development-guide.md#adding-a-new-workflow-step-type`
- **New Tool**: Split by responsibility, register in agent.py

### Common Tasks
- **DB Migration**: `cd app && alembic revision --autogenerate -m "description"`
- **Query DB**: Create Python script with `from app.core.database import get_db`
- **Debug Workflow**: `uv run python query_workflow_steps.py`

**Full development guide**: `.claude/development-guide.md`

## Project Structure

```
app/
├── agents/           # Agent definitions, runners, tools
├── api/routes/       # FastAPI endpoints
├── services/         # Business logic layer
├── repositories/     # Data access layer
├── models/           # SQLAlchemy ORM models
├── schemas/          # Pydantic schemas
├── etl_engine/       # Workflow engine + executors
└── core/             # Database, config, shared utilities

.claude/              # Detailed documentation
├── architecture.md   # Full technical architecture
├── development-guide.md  # How-to guides
└── commands.md       # Command reference
```

## Important Files

**Entry Points**:
- `/app/main.py` - FastAPI initialization
- `/app/core/database.py` - Database setup
- `/app/agents/user_buddy/agent.py` - Master agent

**Workflow Engine**:
- `/app/etl_engine/workflow_engine/workflow_execution_engine.py` - DAG orchestration
- `/app/etl_engine/workflow_engine/step_executors/` - Step implementations
- `/app/managers/workflow_manager/workflow_manager.py` - Workflow CRUD + execution

**Base Classes**:
- `/app/agents/base/base_agent_runner.py` - Agent runner base
- `/app/etl_engine/workflow_engine/step_executors/base_executor.py` - Step executor base

## Environment

Required variables (see `env.template`):
- `DATABASE_*` - PostgreSQL connection
- `REDIS_*` - Redis connection
- `AZURE_ANTHROPIC_*` - Claude API
- `AWS_*` - S3 storage

Load with: `source .env` or Docker Compose handles it automatically.
