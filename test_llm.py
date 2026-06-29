import asyncio
import httpx
import json

async def test():
    prompt = """Generate 1 multiple-choice study questions from the TEXT below.

Return ONLY a valid JSON array. No markdown, no explanation outside the JSON.
Each element MUST follow this exact schema:
{
  "question": "<question text>",
  "options": [
    {"key": "A", "text": "<option text>", "correct": false},
    {"key": "B", "text": "<option text>", "correct": true},
    {"key": "C", "text": "<option text>", "correct": false},
    {"key": "D", "text": "<option text>", "correct": false}
  ],
  "explanation": "<why the correct option is right>"
}

RULES:
- Exactly 4 options per question (keys A, B, C, D).
- Exactly ONE option has "correct": true per question.
- Questions must be answerable from the TEXT only.
- Do not repeat the same question.

TEXT:
SQL Server Express is a free edition of SQL Server ideal for development and production for desktop, web, and small server applications.

JSON array of 1 questions (start with '['):"""

    payload = {
        "model": "phi3:mini",
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {
            "temperature": 0.3,
            "num_predict": 1024,
        }
    }
    
    async with httpx.AsyncClient() as client:
        resp = await client.post("http://localhost:11434/api/generate", json=payload, timeout=60.0)
        data = resp.json()
        raw = data.get("response", "")
        print("RAW RESPONSE:")
        print(raw)
        
        try:
            parsed = json.loads(raw)
            print("\nPARSED SUCCESSFULLY:")
            print(json.dumps(parsed, indent=2))
        except Exception as e:
            print("\nPARSE FAILED:", e)

if __name__ == "__main__":
    asyncio.run(test())
