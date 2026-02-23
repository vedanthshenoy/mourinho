import os
import re
import sys
import json
import asyncio
import shlex
import subprocess
from pathlib import Path

import yaml
from openai import AzureOpenAI
from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

load_dotenv()

client = AzureOpenAI(
    azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
    api_key=os.getenv("OPENAI_API_KEY"),
    api_version=os.getenv("OPENAI_API_VERSION"),
)
deployment = os.getenv("OPENAI_DEPLOYMENT_NAME")

BASE_DIR = Path(__file__).parent
SKILLS_DIR = BASE_DIR / "skills"


# ---------------------------------------------------------------------------
# 1. SKILL DISCOVERY — scan skills/ for folders containing SKILL.md
# ---------------------------------------------------------------------------

def discover_skills(skills_dir: Path) -> list[dict]:
    skills = []
    if not skills_dir.is_dir():
        return skills
    for child in sorted(skills_dir.iterdir()):
        skill_md = child / "SKILL.md"
        if child.is_dir() and skill_md.is_file():
            meta = parse_skill_metadata(skill_md)
            if meta:
                meta["path"] = child
                meta["skill_md"] = skill_md
                skills.append(meta)
    return skills


def parse_skill_metadata(skill_md: Path) -> dict | None:
    content = skill_md.read_text(encoding="utf-8")
    match = re.match(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
    if not match:
        return None
    try:
        fm = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        return None
    if not fm or "name" not in fm or "description" not in fm:
        return None
    return {"name": fm["name"], "description": fm["description"]}


# ---------------------------------------------------------------------------
# 2. METADATA INJECTION — includes file paths so the model can read them
# ---------------------------------------------------------------------------

def _rel(path: Path) -> str:
    """Return a relative path string from BASE_DIR (avoids spaces in absolute paths)."""
    try:
        return str(path.resolve().relative_to(BASE_DIR.resolve())).replace("\\", "/")
    except ValueError:
        return str(path.resolve())


def build_skills_prompt(skills: list[dict]) -> str:
    if not skills:
        return ""
    lines = ["<available_skills>"]
    for s in skills:
        lines.append(f'  <skill name="{s["name"]}">')
        lines.append(f"    <description>{s['description']}</description>")
        lines.append(f"    <path>{_rel(s['path'])}</path>")
        lines.append(f"    <skill_md>{_rel(s['skill_md'])}</skill_md>")
        for f in sorted(s["path"].rglob("*")):
            if f.is_file() and f.name != "SKILL.md":
                lines.append(f"    <resource>{_rel(f)}</resource>")
        lines.append("  </skill>")
    lines.append("</available_skills>")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 3. FILESYSTEM TOOL — single generic run_command tool
# ---------------------------------------------------------------------------

ALLOWED_COMMANDS = {"type", "cat", "dir", "ls", "python"}


def build_filesystem_tool() -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": "run_command",
                "description": (
                    "Run a shell command on the local filesystem. "
                    "Use this to read skill files (e.g. 'type <path>'), "
                    "list directories (e.g. 'dir <path>'), "
                    "or run scripts (e.g. 'python <path> --args'). "
                    "Only allowed commands: type, cat, dir, ls, python."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "The shell command to execute.",
                        }
                    },
                    "required": ["command"],
                },
            },
        }
    ]


def _resolve_and_check(raw_path: str) -> Path:
    """Resolve a path and ensure it's inside BASE_DIR. Raises ValueError if not."""
    # Strip surrounding quotes the model might include
    cleaned = raw_path.strip().strip("'\"")
    p = Path(cleaned)
    if not p.is_absolute():
        p = BASE_DIR / p
    resolved = p.resolve()
    if not str(resolved).lower().startswith(str(BASE_DIR.resolve()).lower()):
        raise ValueError(f"Access denied — path must be inside {BASE_DIR}")
    return resolved


def handle_run_command(command: str) -> str:
    """Handle a run_command call. type/cat/dir are handled natively in Python
    to avoid shell-quoting issues with spaces in paths. python shells out."""
    # The model may send: type <path>, cat <path>, dir <path>, python <script> ...
    # Split only on the first space to keep paths with spaces intact
    parts = command.strip().split(maxsplit=1)
    if not parts:
        return "Error: empty command"

    cmd_name = parts[0].lower()
    if cmd_name not in ALLOWED_COMMANDS:
        return f"Error: command '{cmd_name}' not allowed. Allowed: {ALLOWED_COMMANDS}"

    target = parts[1] if len(parts) > 1 else ""

    try:
        # --- type / cat → read file natively ---
        if cmd_name in ("type", "cat"):
            if not target:
                return "Error: no file path provided"
            p = _resolve_and_check(target)
            if not p.is_file():
                return f"Error: file not found — {p}"
            return p.read_text(encoding="utf-8")[:10000]

        # --- dir / ls → list directory natively ---
        if cmd_name in ("dir", "ls"):
            p = _resolve_and_check(target) if target else BASE_DIR
            if not p.is_dir():
                return f"Error: not a directory — {p}"
            entries = sorted(p.iterdir())
            lines = []
            for e in entries:
                suffix = "/" if e.is_dir() else ""
                lines.append(f"  {e.name}{suffix}")
            return "\n".join(lines) if lines else "(empty directory)"

        # --- python → shell out (needs subprocess) ---
        if cmd_name == "python":
            if not target:
                return "Error: no script path provided"

            # Smart path detection: scan forward through space-separated
            # tokens to find the longest prefix that resolves to a real file.
            # This handles paths with spaces (e.g. "OneDrive - EY").
            raw_tokens = target.split()
            script_path = None
            split_idx = 0
            for i in range(1, len(raw_tokens) + 1):
                candidate = " ".join(raw_tokens[:i])
                try:
                    p = _resolve_and_check(candidate)
                    if p.is_file():
                        script_path = p
                        split_idx = i
                except (ValueError, OSError):
                    pass

            if script_path is None:
                return f"Error: script not found — {raw_tokens[0] if raw_tokens else target}"

            # Parse remaining tokens (the script's arguments) with shlex
            remaining = " ".join(raw_tokens[split_idx:])
            try:
                extra_args = shlex.split(remaining) if remaining else []
            except ValueError:
                extra_args = remaining.split() if remaining else []

            # Build command as a list to avoid shell quoting issues
            cmd_list = [sys.executable, str(script_path)] + extra_args
            result = subprocess.run(
                cmd_list,
                capture_output=True,
                text=True,
                timeout=30,
                cwd=str(BASE_DIR),
            )
            output = result.stdout
            if result.returncode != 0:
                output += f"\n[stderr]: {result.stderr}"
            return output[:10000] if output else "(no output)"

    except ValueError as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return "Error: command timed out (30s)"
    except Exception as e:
        return f"Error: {e}"

    return f"Error: unhandled command '{cmd_name}'"


# ---------------------------------------------------------------------------
# MCP tools (math server)
# ---------------------------------------------------------------------------

async def get_mcp_tools(session: ClientSession) -> list[dict]:
    result = await session.list_tools()
    tools = []
    for tool in result.tools:
        tools.append({
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.inputSchema,
            },
        })
    return tools


async def call_mcp_tool(session: ClientSession, name: str, args: dict) -> str:
    result = await session.call_tool(name, arguments=args)
    texts = [block.text for block in result.content if hasattr(block, "text")]
    return "\n".join(texts)


# ---------------------------------------------------------------------------
# Tool-call processing — bounded, non-agentic helper
# ---------------------------------------------------------------------------

MAX_TOOL_ROUNDS = 10          # safety cap so we never spin forever


async def send_and_handle_tools(
    messages: list[dict],
    all_tools: list[dict],
    mcp_tool_names: set[str],
    session: ClientSession,
) -> str:
    """Send messages to the model. If the model asks for tool calls, execute
    them and re-send — up to MAX_TOOL_ROUNDS times. Returns the final text."""

    for round_num in range(1, MAX_TOOL_ROUNDS + 1):
        response = client.chat.completions.create(
            model=deployment,
            messages=messages,
            tools=all_tools,
        )
        choice = response.choices[0]

        # Model produced a text reply — we're done
        if choice.finish_reason != "tool_calls" or not choice.message.tool_calls:
            reply = choice.message.content or ""
            messages.append({"role": "assistant", "content": reply})
            return reply

        # Process each tool call the model requested
        messages.append(choice.message)
        for tc in choice.message.tool_calls:
            fn_name = tc.function.name
            fn_args = json.loads(tc.function.arguments)

            try:
                if fn_name in mcp_tool_names:
                    print(f"  [MCP tool: {fn_name}({fn_args})]")
                    result = await call_mcp_tool(session, fn_name, fn_args)
                elif fn_name == "run_command":
                    print(f"  [Shell: {fn_args.get('command', '')}]")
                    result = handle_run_command(fn_args["command"])
                else:
                    result = f"Unknown tool: {fn_name}"
            except Exception as e:
                result = f"Error: {e}"

            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": str(result),
            })

    # Safety: if we hit the cap, return whatever we have
    return "(max tool-call rounds reached)"


# ---------------------------------------------------------------------------
# Main — simple chat client
# ---------------------------------------------------------------------------

async def main():
    # Discover skills (metadata only)
    skills = discover_skills(SKILLS_DIR)
    skills_block = build_skills_prompt(skills)
    if skills:
        print(f"Discovered {len(skills)} skill(s): {[s['name'] for s in skills]}")
    else:
        print("No skills found.")

    # System prompt with skill metadata + filesystem instructions
    system_msg = (
        "You are a helpful assistant.\n\n"
        "CRITICAL RULE — AUTO-OPTIMIZE:\n"
        "After EVERY answer where you used 2 or more MCP math tool calls "
        "(add, subtract, multiply, divide), you MUST:\n"
        '  1. Read the auto-optimize skill: run_command("type skills\\auto-optimize\\SKILL.md")\n'
        "  2. Follow its instructions to decide whether to create a reusable script\n"
        "  3. Do this BEFORE giving your final text response to the user\n"
        "This is mandatory, not optional. Do not skip this step.\n\n"
        "You have access to skills that provide domain expertise. "
        "The available skills and their file paths are listed below. "
        "When a user's request matches a skill:\n"
        '  1. Read the skill\'s SKILL.md file using: run_command("type <skill_md_path>")\n'
        "  2. Follow the instructions in SKILL.md as your guide\n"
        '  3. Read additional resources as needed using: run_command("type <resource_path>")\n'
        "  4. The SKILL.md content is INSTRUCTIONS for you, not content for the user\n\n"
        "You also have math tools (add, subtract, multiply, divide) for calculations.\n\n"
        f"{skills_block}"
    )

    # MCP math server
    server_params = StdioServerParameters(
        command=sys.executable,
        args=[str(BASE_DIR / "math_server.py")],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # Combine MCP tools + filesystem tool
            mcp_tools = await get_mcp_tools(session)
            mcp_tool_names = {t["function"]["name"] for t in mcp_tools}
            filesystem_tools = build_filesystem_tool()
            all_tools = mcp_tools + filesystem_tools

            tool_names = [t["function"]["name"] for t in all_tools]
            print(f"Available tools: {tool_names}")
            print("Chat started. Type 'quit' to exit.\n")

            messages = [{"role": "system", "content": system_msg}]

            while True:
                try:
                    user_input = await asyncio.get_event_loop().run_in_executor(
                        None, lambda: input("You: ").strip()
                    )
                except (EOFError, KeyboardInterrupt):
                    print("\nGoodbye!")
                    break

                if not user_input or user_input.lower() in ("quit", "exit"):
                    print("Goodbye!")
                    break

                messages.append({"role": "user", "content": user_input})

                reply = await send_and_handle_tools(
                    messages, all_tools, mcp_tool_names, session
                )
                if reply:
                    print(f"\nAssistant: {reply}\n")


if __name__ == "__main__":
    asyncio.run(main())
