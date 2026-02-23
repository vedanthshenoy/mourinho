#!/usr/bin/env python3
"""
Terminal Chat with Groq Llama 3 8B Model
A simple terminal chat interface using Groq API to interact with Llama 3 8B-8192 model.
"""

import os
import sys
from dotenv import load_dotenv
from groq import Groq
from skills_manager import SkillsManager

def load_api_key():
    """Load Groq API key from .env file"""
    load_dotenv()
    api_key = os.getenv("GROQ_API_KEY")
    
    if not api_key or api_key == "your_groq_api_key_here":
        print("Error: Groq API key not found!")
        print("Please:")
        print("1. Get your API key from https://console.groq.com/keys")
        print("2. Update the .env file with your API key")
        sys.exit(1)
    
    return api_key

def initialize_client(api_key):
    """Initialize Groq client"""
    return Groq(api_key=api_key)

def chat_loop(client, skills_manager):
    """Main chat loop"""
    print("\n🦙 Groq Llama 3 8B Terminal Chat with Agent Skills")
    print("Type 'quit', 'exit', or press Ctrl+C to end the conversation")
    print("Type 'skills' to see available skills\n")
    
    conversation_history = []
    
    while True:
        try:
            # Get user input
            user_input = input("You: ").strip()
            
            # Check for exit commands
            if user_input.lower() in ['quit', 'exit', 'q']:
                print("Goodbye! 👋")
                break
            
            # Check for skills command
            if user_input.lower() == 'skills':
                print("\n📚 Available Skills:")
                skills = skills_manager.list_skills()
                if not skills:
                    print("No skills available yet.")
                else:
                    for name, description in skills:
                        print(f"  • {name}: {description}")
                print()
                continue
            
            if not user_input:
                continue
            
            # Check for relevant skills
            relevant_skills = skills_manager.get_relevant_skills(user_input)
            
            # If relevant skills are found, load their instructions
            if relevant_skills:
                skill_instructions = []
                for skill in relevant_skills:
                    instructions = skills_manager.load_skill_instructions(skill.name)
                    if instructions:
                        skill_instructions.append(f"Skill: {skill.name}\n{instructions}")
                
                # Add skill instructions to the system message
                if skill_instructions:
                    system_message = {
                        "role": "system",
                        "content": f"You have access to the following relevant skills for this request:\n\n{'\n\n'.join(skill_instructions)}\n\nUse these skill instructions to help answer the user's request."
                    }
                    # Create a new conversation history with the system message
                    modified_history = [system_message] + conversation_history
                else:
                    modified_history = conversation_history
            else:
                modified_history = conversation_history
            
            # Add user message to conversation history
            conversation_history.append({"role": "user", "content": user_input})
            
            # Show typing indicator
            print("Llama: ", end="", flush=True)
            
            # Create chat completion (use modified history if available)
            messages_to_send = modified_history if 'modified_history' in locals() else conversation_history
            chat_completion = client.chat.completions.create(
                messages=messages_to_send,
                model="llama-3.1-8b-instant",
                temperature=0.7,
                max_tokens=8192,
                top_p=1,
                stream=True
            )
            
            # Stream the response
            assistant_response = ""
            for chunk in chat_completion:
                content = chunk.choices[0].delta.content
                if content:
                    print(content, end="", flush=True)
                    assistant_response += content
            
            print()  # New line after response
            
            # Add assistant response to conversation history
            if assistant_response:
                conversation_history.append({"role": "assistant", "content": assistant_response})
            
        except KeyboardInterrupt:
            print("\n\nGoodbye! 👋")
            break
        except Exception as e:
            print(f"\nError: {str(e)}")
            print("Please check your API key and internet connection.")

def main():
    """Main function"""
    try:
        # Load API key
        api_key = load_api_key()
        
        # Initialize client
        client = initialize_client(api_key)
        
        # Initialize skills manager and start chat loop
        skills_manager = SkillsManager(skills_directory=os.path.join(os.path.dirname(__file__), "skills"))
        chat_loop(client, skills_manager)
        
    except Exception as e:
        print(f"Error initializing chat: {str(e)}")
        sys.exit(1)

if __name__ == "__main__":
    main()