"""
Ask the ASU Voyager LLM API which models are available, print a short table,
and save the full details to data/raw/voyager_models.json.

Usage (from the repo root):
    python tools/list_llm_models.py

Needs VOYAGER_API_KEY (Windows environment variable or a line in .env).
Uses only the Python standard library.
"""
import json
import os
import sys
import urllib.request

BASE_URL = os.getenv("VOYAGER_BASE_URL", "https://openai.rc.asu.edu/v1")


def load_dotenv(path=".env"):
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main():
    load_dotenv()
    key = os.getenv("VOYAGER_API_KEY")
    if not key:
        sys.exit("VOYAGER_API_KEY is not set.")
    req = urllib.request.Request(f"{BASE_URL}/models",
                                 headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)

    os.makedirs("data/raw", exist_ok=True)
    with open("data/raw/voyager_models.json", "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)

    models = payload.get("data", payload if isinstance(payload, list) else [])
    print(f"{len(models)} models available\n")
    print(f"{'model id':<40} {'tool calling':<13} other details")
    print("-" * 90)
    for m in sorted(models, key=lambda x: x.get("id", "")):
        tools = m.get("supports_function_calling", "?")
        extra = {k: v for k, v in m.items()
                 if k not in ("id", "object", "created", "owned_by", "supports_function_calling")
                 and not isinstance(v, (dict, list))}
        print(f"{m.get('id', '?'):<40} {str(tools):<13} {extra}")
    print("\nFull details saved to data/raw/voyager_models.json")


if __name__ == "__main__":
    main()
