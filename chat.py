import os
import sys
import json
import asyncio
import re
import yaml
from pathlib import Path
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
    """Scan the skills directory and return metadata for each valid skill."""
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
                meta["activated"] = False
                skills.append(meta)
    return skills


def parse_skill_metadata(skill_md: Path) -> dict | None:
    """Extract YAML frontmatter (name + description) from a SKILL.md file."""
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
# 2. METADATA INJECTION — build the <available_skills> block for the prompt
# ---------------------------------------------------------------------------

def build_skills_prompt(skills: list[dict]) -> str:
    """Build an <available_skills> XML block from discovered skill metadata."""
    if not skills:
        return ""
    lines = ["<available_skills>"]
    for s in skills:
        lines.append("  <skill>")
        lines.append(f"    <name>{s['name']}</name>")
        lines.append(f"    <description>{s['description']}</description>")
        lines.append("  </skill>")
    lines.append("</available_skills>")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 3. SKILL ACTIVATION — load full SKILL.md body when the model requests it
# ---------------------------------------------------------------------------

def load_skill_instructions(skill: dict) -> str:
    """Load the full Markdown body (after frontmatter) from SKILL.md."""
    content = skill["skill_md"].read_text(encoding="utf-8")
    # Strip frontmatter
    body = re.sub(r"^---\s*\n.*?\n---\s*\n?", "", content, count=1, flags=re.DOTALL)
    return body.strip()


def load_skill_resource(skill: dict, relative_path: str) -> str | None:
    """Load a resource file (references/, scripts/, assets/) from the skill folder."""
    target = (skill["path"] / relative_path).resolve()
    # Security: ensure the file is inside the skill folder
    if not str(target).startswith(str(skill["path"].resolve())):
        return None
    if not target.is_file():
        return None
    return target.read_text(encoding="utf-8")


def list_skill_resources(skill: dict) -> list[str]:
    """List all files in the skill folder (relative paths)."""
    files = []
    for f in skill["path"].rglob("*"):
        if f.is_file() and f.name != "SKILL.md":
            files.append(str(f.relative_to(skill["path"])))
    return sorted(files)


# ---------------------------------------------------------------------------
# 4. SKILL TOOLS — tool-based agent approach (model calls tools to use skills)
# ---------------------------------------------------------------------------

def build_skill_tools() -> list[dict]:
    """Define the skill management tools the model can call."""
    return [
        {
            "type": "function",
            "function": {
                "name": "activate_skill",
                "description": "Activate a skill by name to load its full instructions into context. Call this when the user's request matches a skill description.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "skill_name": {
                            "type": "string",
                            "description": "The name of the skill to activate.",
                        }
                    },
                    "required": ["skill_name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_skill_resource",
                "description": "Read a resource file from an activated skill (e.g. references/ratios.md, scripts/ratios.py, assets/analysis-template.md).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "skill_name": {
                            "type": "string",
                            "description": "The name of the activated skill.",
                        },
                        "resource_path": {
                            "type": "string",
                            "description": "Relative path to the resource file within the skill folder.",
                        },
                    },
                    "required": ["skill_name", "resource_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_skill_resources",
                "description": "List all available resource files in an activated skill.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "skill_name": {
                            "type": "string",
                            "description": "The name of the activated skill.",
                        }
                    },
                    "required": ["skill_name"],
                },
            },
        },
    ]


def handle_skill_tool_call(
    fn_name: str, fn_args: dict, skills: list[dict]
) -> str:
    """Handle a skill-related tool call and return the result string."""
    skill_name = fn_args.get("skill_name", "")
    skill = next((s for s in skills if s["name"] == skill_name), None)

    if fn_name == "activate_skill":
        if not skill:
            return f"Error: Skill '{skill_name}' not found."
        instructions = load_skill_instructions(skill)
        skill["activated"] = True
        resources = list_skill_resources(skill)
        res_list = "\n".join(f"  - {r}" for r in resources) if resources else "  (none)"
        return (
            f"Skill '{skill_name}' activated.\n\n"
            f"## Instructions\n\n{instructions}\n\n"
            f"## Available resources\n{res_list}"
        )

    if fn_name == "list_skill_resources":
        if not skill:
            return f"Error: Skill '{skill_name}' not found."
        resources = list_skill_resources(skill)
        if not resources:
            return f"Skill '{skill_name}' has no additional resource files."
        return "\n".join(resources)

    if fn_name == "read_skill_resource":
        if not skill:
            return f"Error: Skill '{skill_name}' not found."
        resource_path = fn_args.get("resource_path", "")
        content = load_skill_resource(skill, resource_path)
        if content is None:
            return f"Error: Resource '{resource_path}' not found in skill '{skill_name}'."
        return content

    return f"Error: Unknown skill tool '{fn_name}'."


SKILL_TOOL_NAMES = {"activate_skill", "read_skill_resource", "list_skill_resources"}


# ---------------------------------------------------------------------------
# MCP tools (math server)
# ---------------------------------------------------------------------------

async def get_mcp_tools(session: ClientSession) -> list[dict]:
    """Fetch tools from MCP server and convert to OpenAI function format."""
    tools_result = await session.list_tools()
    openai_tools = []
    for tool in tools_result.tools:
        openai_tools.append({
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description or "",
                "parameters": tool.inputSchema,
            },
        })
    return openai_tools


async def call_mcp_tool(session: ClientSession, name: str, args: dict) -> str:
    """Call a tool on the MCP server and return the result as a string."""
    result = await session.call_tool(name, arguments=args)
    texts = [block.text for block in result.content if hasattr(block, "text")]
    return "\n".join(texts)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def main():
    # --- Step 1: Discover skills (load only name + description) ---
    skills = discover_skills(SKILLS_DIR)
    if skills:
        print(f"Discovered {len(skills)} skill(s): {[s['name'] for s in skills]}")
    else:
        print("No skills found.")

    skills_prompt = build_skills_prompt(skills)

    # --- Connect to MCP math server ---
    python_exe = sys.executable
    server_params = StdioServerParameters(
        command=python_exe,
        args=["math_server.py"],
    )

    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            mcp_tools = await get_mcp_tools(session)
            mcp_tool_names = {t["function"]["name"] for t in mcp_tools}

            # Combine: MCP tools + skill management tools
            skill_tools = build_skill_tools() if skills else []
            all_tools = mcp_tools + skill_tools

            tool_names = [t["function"]["name"] for t in all_tools]
            print(f"Available tools: {tool_names}")
            print("Chat started. Type 'quit' to exit.\n")

            # --- Step 2: Inject skill metadata into system prompt ---
            system_content = (
                "You are a helpful assistant.\n\n"
                "## MCP Tools\n"
                "Use the available math tools (add, subtract, multiply, divide) when the user asks for calculations.\n\n"
                "## Agent Skills\n"
                "You have access to agent skills listed below. When a user's request matches a skill's description, "
                "call `activate_skill` to load its full instructions. Then follow those instructions. "
                "Use `list_skill_resources` and `read_skill_resource` to access reference docs, scripts, and templates "
                "bundled with the skill.\n\n"
                f"{skills_prompt}"
            )

            messages = [{"role": "system", "content": system_content}]

            while True:
                try:
                    user_input = await asyncio.get_event_loop().run_in_executor(
                        None, lambda: input("You: ").strip()
                    )
                except (EOFError, KeyboardInterrupt):
                    print("\nGoodbye!")
                    break

                if user_input.lower() in ("quit", "exit"):
                    print("Goodbye!")
                    break
                if not user_input:
                    continue

                messages.append({"role": "user", "content": user_input})

                # First call to the model
                response = client.chat.completions.create(
                    model=deployment,
                    messages=messages,
                    tools=all_tools,
                )

                assistant_msg = response.choices[0].message

                # Handle tool calls in a loop (model may chain multiple)
                while assistant_msg.tool_calls:
                    messages.append(assistant_msg)

                    for tool_call in assistant_msg.tool_calls:
                        fn_name = tool_call.function.name
                        fn_args = json.loads(tool_call.function.arguments)
                        print(f"  [Calling tool: {fn_name}({fn_args})]")

                        try:
                            if fn_name in SKILL_TOOL_NAMES:
                                # Handle skill tools locally
                                result = handle_skill_tool_call(fn_name, fn_args, skills)
                            elif fn_name in mcp_tool_names:
                                # Route to MCP server
                                result = await call_mcp_tool(session, fn_name, fn_args)
                            else:
                                result = f"Error: Unknown tool '{fn_name}'."
                        except Exception as e:
                            result = f"Error: {e}"

                        messages.append({
                            "role": "tool",
                            "tool_call_id": tool_call.id,
                            "content": result,
                        })

                    # Get next response after tool results
                    response = client.chat.completions.create(
                        model=deployment,
                        messages=messages,
                        tools=all_tools,
                    )
                    assistant_msg = response.choices[0].message

                reply = assistant_msg.content or ""
                messages.append({"role": "assistant", "content": reply})
                print(f"\nAssistant: {reply}\n")


if __name__ == "__main__":
    asyncio.run(main())
