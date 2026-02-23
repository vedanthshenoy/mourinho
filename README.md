# mourinho
agent which updates skills according to your chats which in turn customizes your MCP server

## Groq Llama 3 Terminal Chat

A simple Python terminal chat application that uses Groq API to interact with Llama 3 8B-8192 model.

### Setup

1. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Set up your Groq API key:**
   - Get your API key from [Groq Console](https://console.groq.com/keys)
   - Update the `.env` file with your API key:
     ```
     GROQ_API_KEY=your_actual_api_key_here
     ```

### Usage

Run the chat script:
```bash
python chat.py
```

Once running, you can:
- Type your messages and press Enter to chat with Llama 3
- Type `quit`, `exit`, or `q` to end the conversation
- Press Ctrl+C to exit at any time

### Features

- Streaming responses for real-time interaction
- Conversation history context
- Error handling and graceful exit
- Clean terminal interface

### Model Information

- **Model:** Llama 3 8B-8192
- **Provider:** Groq
- **Context Window:** 8192 tokens
- **Temperature:** 0.7 (balanced creativity and coherence)

### Requirements

- Python 3.7+
- Groq API key
- Internet connection

### Troubleshooting

1. **API Key Error:** Make sure you've properly set your API key in the `.env` file
2. **Connection Error:** Check your internet connection
3. **Module Not Found:** Run `pip install -r requirements.txt` to install dependencies
