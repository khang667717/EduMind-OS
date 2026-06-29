import asyncio
import sys
import os

# Add root path to sys.path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.llm_client import get_llm_client

async def main():
    print("Testing connection to Ollama...")
    client = get_llm_client()
    try:
        # Test free text generate
        print("Testing generate...")
        text = await client.generate("Hi, are you there? Reply in 3 words.")
        print(f"Generate response: {text}")
        
        # Test generate json
        print("Testing generate_json...")
        prompt = "Provide a JSON list of 3 colors. Return ONLY JSON. Example: {\"colors\": [\"red\", \"blue\", \"green\"]}"
        res = await client.generate_json(prompt, expected_type=dict)
        print(f"Generate JSON response: {res}")
    except Exception as e:
        import traceback
        print(f"Error occurred: {type(e).__name__}: {e}")
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
