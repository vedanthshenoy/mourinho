# Auto-Optimize Reference

## Architecture

```
User question
    ↓
Model checks target skill's SKILL.md for existing scripts
    ├── Script exists → run it directly (1 call) → Done
    └── No script found
            ↓
        Model answers using MCP tools (add, sub, mul, div)
            ↓
        Tool call count > threshold (3)?
            ├── No  → Done
            └── Yes → Model activates auto-optimize skill
                          ↓
                      Reads auto-optimize SKILL.md instructions
                          ↓
                      Calls optimize.py with --skill, --name, --description
                          ↓
                      optimize.py auto-creates target skill folder if needed
                          ↓
                      optimize.py calls Azure OpenAI to generate script code
                          ↓
                      Writes script to target skill's scripts/ folder
                          ↓
                      Updates target skill's SKILL.md with script docs
                          ↓
                      Next time → model reads updated SKILL.md → runs script directly
```

## Skill routing

Routing is **dynamic** — no hardcoded keyword lists. The model picks the
best target skill by matching the user's request against discovered skill
descriptions. If no existing skill fits, it chooses a descriptive folder name
and `optimize.py` auto-creates the skill.

## How optimize.py works

1. **Receives** args: target skill name, script name, description
2. **Auto-creates** target skill folder + SKILL.md if it doesn't exist
3. **Calls Azure OpenAI** with a code-generation prompt
4. **Writes** the generated code to `skills/<target>/scripts/<name>.py`
5. **Updates** `skills/<target>/SKILL.md` with an "Available Scripts" entry

## Path resolution

```
optimize.py location:  skills/auto-optimize/scripts/optimize.py
                            ↑ SCRIPT_DIR
                        skills/auto-optimize/
                            ↑ SKILL_DIR
                        skills/
                            ↑ SKILLS_ROOT
                        actualskills/
                            ↑ PROJECT_ROOT (.env lives here)
```

## Requirements

- Azure OpenAI credentials in `.env` (used by optimize.py to generate code)
- `openai` and `python-dotenv` packages installed
- Filesystem-based agent with `run_command` tool (chat_filemethod.py)

## Limitations

- Generated scripts use only Python standard library
- The LLM may produce imperfect code — manual review recommended for complex patterns
- Only works with chat_filemethod.py (needs `run_command` to execute optimize.py)
- Tool-based chat.py would need a `run_skill_script` tool to support this
