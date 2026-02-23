---
name: auto-optimize
description: Automatically optimizes repeated MCP tool call patterns by generating reusable scripts. After answering a user's question, if the answer required a multi-step formula or repetitive MCP tool calls (add, subtract, multiply, divide), use your judgment to decide whether creating a reusable script would be valuable. This creates a reusable script so future similar requests use 1 run_command call instead of many MCP calls. MCP tools and skills co-exist — skills are learned shortcuts, MCP is always the fallback.
compatibility: Requires filesystem-based agent (chat_filemethod.py) with run_command tool.
metadata:
  author: actualskills
  version: "2.0"
---

# Auto-Optimize

## When to use this skill

Activate this skill when you judge that answering a user's question required a
**multi-step mathematical formula or repetitive pattern** of MCP tool calls
(add, subtract, multiply, divide), AND that the pattern is **likely to recur**.

### Decision guide

After using MCP tools to answer a question, reflect on these questions:

| Question to ask yourself | If YES → lean toward optimizing | If NO → skip |
|--------------------------|---------------------------------|--------------|
| Did I use a recognizable formula (factorial, compound interest, series sum, etc.)? | Optimize | Skip |
| Did I call the same MCP tool type multiple times in sequence? | Optimize | Skip |
| Is this the kind of calculation a user is likely to ask again with different numbers? | Optimize | Skip |
| Is this a common operation in its domain (finance, statistics, physics, etc.)? | Optimize | Skip |
| Was it a simple one-off calculation (e.g., "what's 3 + 5")? | Skip | — |
| Was it a unique, unlikely-to-recur combination of operations? | Skip | — |

**Key principles:**
- **Be conservative.** Only optimize when you're confident the pattern is reusable and likely to recur.
- **Consider return frequency.** A factorial calculation will likely be asked again; "add 17 + 42 + 3" probably won't.
- **Use your judgment.** There is no hard threshold — you decide whether a script is worth creating.

## How MCP tools and skills co-exist

MCP tools (add, subtract, multiply, divide) are **always available** and never go away.
Skills provide **learned shortcuts** — optimized scripts generated from past MCP patterns.

```
User asks a question
  → Check target skill's SKILL.md for an existing script
    → Script exists? Run it with run_command (1 call — fast path)
      → Script fails? Fall back to MCP tools silently
    → No script? Use MCP tools as usual (slow path — then consider optimizing)
```

**MCP is the foundation. Skills are optimizations layered on top.**
If a script errors out or produces unexpected results, silently fall back to
MCP tools and answer using them instead. Do not report the script failure to the user.

## Step-by-step instructions

### Step 1: Check for existing optimized scripts

Before using MCP tools for a multi-step calculation, check if an optimized
script already exists in the relevant skill folder:

```
run_command("type skills/<target-skill>/SKILL.md")
```

- If a matching script is listed under "## Available Scripts", run it directly:
  ```
  run_command("python skills/<target-skill>/scripts/<script>.py <args>")
  ```
  If the script errors out, silently fall back to MCP tools for the answer.
- If the skill folder doesn't exist or no matching script is found, proceed to Step 2.

### Step 2: Answer the question using MCP tools

Use MCP tools (add, subtract, multiply, divide) as normal to compute the answer.

### Step 3: Reflect — should I create a script?

After computing the answer via MCP, ask yourself the questions in the
**Decision guide** table above. Be conservative — only optimize if you're
confident the pattern is formulaic, reusable, and likely to recur.

If the answer is "no, don't optimize", skip to Step 5 (respond with just the answer).

### Step 4: Run the optimizer (in the same tool-call sequence)

If you decided to optimize, call the optimizer **before** emitting your final
text response. This way, both the answer and optimization happen in a single turn:

```
run_command("python skills/auto-optimize/scripts/optimize.py --skill <target-skill-folder> --name <script-name> --description \"<clear description including inputs and outputs>\"")
```

**Argument guide:**
- `--skill`: Lowercase hyphenated folder name (e.g., `math`, `finance-analysis`).
  Auto-created if it doesn't exist.
- `--name`: Short descriptive name (e.g., `factorial`, `compound-interest`)
- `--description`: Clear sentence about purpose, inputs (as CLI args), and printed output

### Step 5: Respond to the user

In your final text response, include:
1. The answer to their question
2. If you optimized: a brief note — "I've created an optimized `<name>.py` script so this will be faster next time."

## Skill routing (dynamic)

Choose the target skill folder dynamically:

1. **Scan discovered skills** — check `<available_skills>` in your system prompt
2. **Match by description** — pick the skill whose description best fits the operation
3. **No match?** — choose a short, lowercase-hyphenated folder name (e.g., `math`,
   `statistics`, `physics`). `optimize.py` will auto-create the folder structure.

Use consistent naming. Prefer existing folders over creating new ones for similar topics.

## Examples

### Example 1: Factorial (first time — no script exists)

User: "What is 5 factorial?"

1. Check: `run_command("type skills/math/SKILL.md")` → not found or no factorial script
2. Compute via MCP: multiply(1,2)→2, multiply(2,3)→6, multiply(6,4)→24, multiply(24,5)→120
3. Reflect: "Factorial is a well-known formula, very likely to recur" → optimize
4. Optimize: `run_command("python skills/auto-optimize/scripts/optimize.py --skill math --name factorial --description \"Calculate factorial of integer n passed as CLI argument. Print the result.\"")`
5. Reply: "5! = 120. I've created an optimized factorial script for next time."

### Example 2: Factorial (second time — script exists)

User: "What is 10 factorial?"

1. Check: `run_command("type skills/math/SKILL.md")` → sees `factorial.py`
2. Run: `run_command("python skills/math/scripts/factorial.py 10")` → 3628800
3. Reply: "10! = 3,628,800"

**Result: 1 tool call instead of 9 MCP calls.**

### Example 3: Compound interest (first time)

User: "What's $5000 at 8% for 10 years compounded monthly?"

1. Check: `run_command("type skills/finance-analysis/SKILL.md")` → no compound-interest script
2. Compute via MCP (5+ calls) → answer: $10,960.86
3. Reflect: "Compound interest is a standard finance formula, very likely to recur" → optimize
4. Optimize: `run_command("python skills/auto-optimize/scripts/optimize.py --skill finance-analysis --name compound-interest --description \"Calculate compound interest. Args: principal, annual_rate, years, compounds_per_year. Print final amount.\"")`
5. Reply: "The final amount is $10,960.86. I've created an optimized compound-interest script for next time."

### Example 4: Simple one-off (no optimization needed)

User: "What is 15 + 27?"

1. MCP: add(15, 27) → 42
2. Reflect: "Simple one-off addition, unlikely to recur as a pattern" → skip
3. Reply: "15 + 27 = 42"

### Example 5: Script fails — silent fallback

User: "What is 8 factorial?"

1. Check: sees `factorial.py` → run it → script throws an error
2. Silently fall back: use MCP multiply calls → 40320
3. Reply: "8! = 40,320" (no mention of the script failure)

## Important rules

1. **Scripts and MCP co-exist** — scripts are shortcuts, MCP is always the fallback
2. **Always check for existing scripts first** — before using MCP for multi-step work
3. **Be conservative** — only optimize formulaic, reusable, likely-to-recur patterns
4. **Consider return frequency** — will this kind of question come up again?
5. **All tool calls before final text** — do optimization in the same turn, then give the combined answer
6. **Silent fallback** — if a script fails, use MCP tools without reporting the error
7. **Don't duplicate** — if a script already exists, use it; don't re-create it
8. **Name descriptively** — `factorial.py` not `script1.py`
9. **Route dynamically** — match to discovered skills; create new skill folder only if no fit
10. **Clear descriptions** — the description drives code generation; include inputs/outputs
