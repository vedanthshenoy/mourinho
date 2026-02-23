#!/usr/bin/env python3
"""
Agent Skills Manager
Manages discovery, loading, and execution of agent skills.
"""

import os
import yaml
import re
from typing import Dict, List, Optional, Tuple
from pathlib import Path

class Skill:
    """Represents a single agent skill"""
    
    def __init__(self, skill_path: str):
        self.path = Path(skill_path)
        self.name = ""
        self.description = ""
        self.instructions = ""
        self.loaded = False
        self._load_metadata()
    
    def _load_metadata(self):
        """Load just the metadata (name and description) from SKILL.md"""
        skill_file = self.path / "SKILL.md"
        if not skill_file.exists():
            return
        
        try:
            with open(skill_file, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Extract YAML frontmatter
            if content.startswith('---'):
                end_index = content.find('---', 3)
                if end_index != -1:
                    frontmatter = content[3:end_index].strip()
                    metadata = yaml.safe_load(frontmatter)
                    self.name = metadata.get('name', '')
                    self.description = metadata.get('description', '')
        except Exception as e:
            print(f"Error loading skill metadata from {skill_file}: {e}")
    
    def load_full_instructions(self) -> bool:
        """Load the full skill instructions"""
        if self.loaded:
            return True
        
        skill_file = self.path / "SKILL.md"
        if not skill_file.exists():
            return False
        
        try:
            with open(skill_file, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Remove YAML frontmatter
            if content.startswith('---'):
                end_index = content.find('---', 3)
                if end_index != -1:
                    self.instructions = content[end_index+3:].strip()
                else:
                    self.instructions = content
            else:
                self.instructions = content
            
            self.loaded = True
            return True
        except Exception as e:
            print(f"Error loading skill instructions from {skill_file}: {e}")
            return False
    
    def matches_query(self, query: str) -> bool:
        """Check if this skill matches a user query"""
        if not self.name or not self.description:
            return False
        
        # Simple keyword matching - in a real implementation, this could be more sophisticated
        query_lower = query.lower()
        name_lower = self.name.lower()
        description_lower = self.description.lower()
        
        # Check if query keywords appear in name or description
        query_words = query_lower.split()
        for word in query_words:
            if len(word) > 2 and (word in name_lower or word in description_lower):
                return True
        
        return False

class SkillsManager:
    """Manages all agent skills"""
    
    def __init__(self, skills_directory: str = "skills"):
        self.skills_directory = Path(skills_directory)
        self.skills: Dict[str, Skill] = {}
        self.discover_skills()
    
    def discover_skills(self):
        """Discover all available skills in the skills directory"""
        if not self.skills_directory.exists():
            print(f"Skills directory {self.skills_directory} not found. Creating it.")
            self.skills_directory.mkdir(exist_ok=True)
            return
        
        for item in self.skills_directory.iterdir():
            if item.is_dir():
                skill = Skill(item)
                if skill.name and skill.description:
                    self.skills[skill.name] = skill
                    print(f"Discovered skill: {skill.name} - {skill.description}")
    
    def get_relevant_skills(self, query: str) -> List[Skill]:
        """Get skills that are relevant to the user's query"""
        relevant_skills = []
        for skill in self.skills.values():
            if skill.matches_query(query):
                relevant_skills.append(skill)
        
        return relevant_skills
    
    def get_skill(self, name: str) -> Optional[Skill]:
        """Get a specific skill by name"""
        return self.skills.get(name)
    
    def list_skills(self) -> List[Tuple[str, str]]:
        """List all available skills with their descriptions"""
        return [(skill.name, skill.description) for skill in self.skills.values()]
    
    def load_skill_instructions(self, skill_name: str) -> Optional[str]:
        """Load and return the full instructions for a specific skill"""
        skill = self.get_skill(skill_name)
        if skill and skill.load_full_instructions():
            return skill.instructions
        return None