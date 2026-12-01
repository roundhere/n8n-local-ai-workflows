import base64
import requests
import json
import re
from datetime import datetime

# =========================
# CONFIG
# =========================
OLLAMA_URL = "http://172.21.64.1:11434/api/generate"
MODEL = "llama3.2-vision:11b"
TIMEOUT = 120

# =========================
# LOAD IMAGE
# =========================
with open("chart.png", "rb") as f:
    img = base64.b64encode(f.read()).decode("utf-8")

# =========================
# STAGE 1 - EXTRACTION (STRICT)
# =========================
stage1_prompt = """
You are a STRICT VISUAL EXTRACTION SYSTEM.

RULES:
- ONLY extract visible labels
- NO interpretation
- NO trading logic
- NO explanations
- NO code
- NO markdown
- NO hallucination

If uncertain → empty arrays

OUTPUT ONLY JSON:
{"axis_x":[],"axis_y":[],"visible_text":[],"notes":""}
"""

print("⏳ Stage 1 sending...")

res1 = requests.post(
    OLLAMA_URL,
    json={
        "model": MODEL,
        "prompt": stage1_prompt,
        "images": [img],
        "stream": False
    },
    timeout=TIMEOUT
)

print("✅ Stage 1 received")

raw = res1.json().get("response", "")

# =========================
# JSON EXTRACTION (ROBUST)
# =========================
def extract_json(text):
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        return json.loads(text[start:end+1])
    except:
        return None

stage1_data = extract_json(raw)

if not stage1_data:
    print("❌ JSON EXTRACTION FAILED")
    print(raw)
    exit()

print("\n📦 STAGE 1:\n", stage1_data)

# =========================
# STAGE 2 - GUIDED ANALYSIS (FIXED)
# =========================
stage2_prompt = f"""
You are a professional crypto liquidation analyst.

CRITICAL RULES:
- You MUST use the provided data
- You are NOT allowed to say "no data available"
- If values exist, you MUST interpret them
- If a field is empty, you must infer structure from other fields
- NEVER ignore axis values

INPUT DATA:
{json.dumps(stage1_data, indent=2)}

TASK:
1. Interpret axis_x and axis_y as chart structure
2. Estimate price zones from relative positioning
3. Identify likely liquidation clusters (based on density or grouping)
4. Derive market bias from structure
5. Provide trading insight based on zones

IMPORTANT:
Even partial data must be used. No section may be empty.

OUTPUT FORMAT:

## Market Overview
## Long Liquidations
## Short Liquidations
## Strongest Cluster
## Market Bias
## Trading Insight
"""

print("\n⏳ Stage 2 sending...")

res2 = requests.post(
    OLLAMA_URL,
    json={
        "model": MODEL,
        "prompt": stage2_prompt,
        "stream": False
    },
    timeout=TIMEOUT
)

report = res2.json().get("response", "")

# =========================
# SAVE REPORT
# =========================
filename = f"btc_report_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.md"

with open(filename, "w", encoding="utf-8") as f:
    f.write(report)

# =========================
# OUTPUT
# =========================
print("\n====================")
print("📊 FINAL REPORT")
print("====================\n")
print(report)

print("\n💾 Saved:", filename)