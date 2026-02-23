#!/usr/bin/env python3
"""
Auto-Optimize: Generate reusable scripts from MCP tool call patterns.

This script uses Azure OpenAI to generate a Python CLI script based on a
description, writes it to the target skill's scripts/ folder, and updates
the target skill's SKILL.md to document the new script.

Usage:
    python optimize.py --skill <target-skill> --name <script-name> --description "<what it does>"

Example:
    python optimize.py --skill finance-analysis --name factorial --description "Calculate factorial of integer n passed as CLI argument. Print the result."
"""

import argparse
import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import AzureOpenAI

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
SCRIPT_DIR = Path(__file__).parent          # auto-optimize/scripts/
SKILL_DIR = SCRIPT_DIR.parent               # auto-optimize/
SKILLS_ROOT = SKILL_DIR.parent              # skills/
PROJECT_ROOT = SKILLS_ROOT.parent           # actualskills/

# Load .env from project root
load_dotenv(PROJECT_ROOT / ".env")

client = AzureOpenAI(
    azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
    api_key=os.getenv("OPENAI_API_KEY"),
    api_version=os.getenv("OPENAI_API_VERSION"),
)
deployment = os.getenv("OPENAI_DEPLOYMENT_NAME")


# ---------------------------------------------------------------------------
# 1. Generate script code via LLM
# ---------------------------------------------------------------------------

def generate_script(name: str, description: str) -> str:
    """Call Azure OpenAI to generate a self-contained Python CLI script."""
    prompt = (
        f"Generate a self-contained Python CLI script.\n\n"
        f"Script name: {name}.py\n"
        f"Purpose: {description}\n\n"
        f"Requirements:\n"
        f"- Accept input via command-line arguments (sys.argv or argparse)\n"
        f"- Print the result to stdout\n"
        f"- Include a short docstring\n"
        f"- Include input validation and error handling\n"
        f"- Use only Python standard library (math, sys, argparse, decimal, fractions, etc. are all fine)\n"
        f"- Be ready to run with: python {name}.py <args>\n\n"
        f"Return ONLY the Python code. No markdown, no explanation, no code fences."
    )

    response = client.chat.completions.create(
        model=deployment,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a Python code generator. Return only clean, "
                    "executable Python code with no surrounding text or formatting."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0,
    )

    code = response.choices[0].message.content.strip()
    # Strip code fences if the model added them anyway
    code = re.sub(r"^```(?:python)?\s*\n?", "", code)
    code = re.sub(r"\n?```\s*$", "", code)
    return code


# ---------------------------------------------------------------------------
# 2. Write script to target skill
# ---------------------------------------------------------------------------

def write_script(target_skill: str, name: str, code: str) -> Path:
    """Write the generated script to skills/<target_skill>/scripts/<name>.py."""
    target_dir = SKILLS_ROOT / target_skill / "scripts"
    target_dir.mkdir(parents=True, exist_ok=True)
    script_path = target_dir / f"{name}.py"

    if script_path.exists():
        print(f"Warning: overwriting existing script at {script_path}")

    script_path.write_text(code, encoding="utf-8")
    return script_path


# ---------------------------------------------------------------------------
# 3. Update target skill's SKILL.md
# ---------------------------------------------------------------------------

def update_skill_md(target_skill: str, name: str, description: str) -> bool:
    """Append script documentation to skills/<target_skill>/SKILL.md."""
    skill_md = SKILLS_ROOT / target_skill / "SKILL.md"

    if not skill_md.is_file():
        print(f"Warning: {skill_md} not found — skipping SKILL.md update")
        return False

    content = skill_md.read_text(encoding="utf-8")

    # Don't duplicate if already documented
    if f"### {name}.py" in content:
        print(f"Script '{name}.py' already documented in SKILL.md — skipping.")
        return True

    entry = (
        f"\n### {name}.py\n"
        f"- **Purpose**: {description}\n"
        f"- **Usage**: `python scripts/{name}.py <args>`\n"
        f"- **When to use**: Prefer this script over multiple MCP tool calls "
        f"for {name} operations.\n"
    )

    # Append under "## Available Scripts" if it exists, otherwise create the section
    if "## Available Scripts" in content:
        # Insert after the heading
        content = content.replace(
            "## Available Scripts",
            f"## Available Scripts\n{entry}",
            1,
        )
    else:
        content += f"\n\n## Available Scripts\n{entry}"

    skill_md.write_text(content, encoding="utf-8")
    return True


# ---------------------------------------------------------------------------
# 4. Auto-create target skill folder
# ---------------------------------------------------------------------------

def create_skill_folder(skill_name: str) -> Path:
    """Create a new skill folder with a minimal SKILL.md, scripts/, assets/, references/ structure."""
    skill_path = SKILLS_ROOT / skill_name
    skill_path.mkdir(parents=True, exist_ok=True)
    (skill_path / "scripts").mkdir(exist_ok=True)
    (skill_path / "assets").mkdir(exist_ok=True)
    (skill_path / "references").mkdir(exist_ok=True)

    skill_md = skill_path / "SKILL.md"
    if not skill_md.is_file():
        # Build a clean display name: "math" -> "Math", "finance-analysis" -> "Finance Analysis"
        display_name = skill_name.replace("-", " ").title()
        content = (
            f"---\n"
            f"name: {skill_name}\n"
            f"description: Auto-created skill for {display_name} operations. "
            f"Contains optimized scripts generated by auto-optimize.\n"
            f"metadata:\n"
            f"  author: auto-optimize\n"
            f'  version: \"1.0\"\n'
            f"---\n\n"
            f"# {display_name}\n\n"
            f"## When to use this skill\n\n"
            f"Use the scripts in this skill when the user asks for {display_name.lower()} "
            f"calculations. Prefer running an existing script over making multiple MCP tool calls.\n\n"
            f"## Step-by-step instructions\n\n"
            f"1. Check **Available Scripts** below for a matching script\n"
            f"2. If found, run it: `run_command(\"python <script_path> <args>\")`\n"
            f"3. If not found, answer using MCP tools — auto-optimize will create a script if needed\n\n"
            f"## Available Scripts\n"
        )
        skill_md.write_text(content, encoding="utf-8")
        print(f"[auto-optimize] Created {skill_md}")

    return skill_path


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Auto-generate optimized scripts for agent skills"
    )
    parser.add_argument(
        "--skill", required=True, help="Target skill folder name (e.g. finance-analysis)"
    )
    parser.add_argument(
        "--name", required=True, help="Script name without .py (e.g. factorial)"
    )
    parser.add_argument(
        "--description", required=True, help="Clear description of what the script should do"
    )
    args = parser.parse_args()

    # Auto-create target skill if it doesn't exist
    target_path = SKILLS_ROOT / args.skill
    if not target_path.is_dir():
        print(f"[auto-optimize] Skill '{args.skill}' not found — creating it...")
        create_skill_folder(args.skill)

    print(f"[auto-optimize] Generating '{args.name}.py' for skill '{args.skill}'...")

    # Step 1: Generate code via LLM
    code = generate_script(args.name, args.description)
    print(f"[auto-optimize] Code generated ({len(code)} chars)")

    # Step 2: Write to target skill's scripts/
    script_path = write_script(args.skill, args.name, code)
    print(f"[auto-optimize] Script written to: {script_path}")

    # Step 3: Update target skill's SKILL.md
    updated = update_skill_md(args.skill, args.name, args.description)
    if updated:
        print(f"[auto-optimize] SKILL.md updated for '{args.skill}'")

    print(f"[auto-optimize] Done! Run with: python scripts/{args.name}.py <args>")


if __name__ == "__main__":
    main()
