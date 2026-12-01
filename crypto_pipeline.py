import json
import requests
import re
import cv2
import pytesseract
import numpy as np
from scipy.signal import find_peaks

IMAGE_PATH = "chart.png"

OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "mistral"


# -------------------------
# 1. OCR (STABLE)
# -------------------------
def extract_numbers(image_path):
    img = cv2.imread(image_path)

    if img is None:
        raise ValueError("Image not found")

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (3,3), 0)
    _, thresh = cv2.threshold(gray, 140, 255, cv2.THRESH_BINARY)

    text = pytesseract.image_to_string(thresh)

    numbers = re.findall(r"\d+(?:\.\d+)?", text)
    numbers = [float(n) for n in numbers]

    numbers = sorted(set(numbers))

    return np.array(numbers)


# -------------------------
# 2. CLUSTER DETECTION (NO AI)
# -------------------------
def detect_clusters(numbers):
    if len(numbers) < 5:
        return []

    hist, bins = np.histogram(numbers, bins=20)

    peaks, _ = find_peaks(hist, prominence=1)

    clusters = []

    for p in peaks:
        clusters.append({
            "zone": float((bins[p] + bins[p+1]) / 2),
            "strength": int(hist[p])
        })

    return clusters


# -------------------------
# 3. MARKET LOGIC ENGINE (RULES ONLY)
# -------------------------
def market_bias(clusters):
    if not clusters:
        return "unknown"

    strengths = [c["strength"] for c in clusters]

    if len(strengths) == 0:
        return "neutral"

    if max(strengths) > np.mean(strengths) * 1.5:
        return "volatile"

    return "neutral"


# -------------------------
# 4. OLLAMA (ONLY EXPLANATION)
# -------------------------
def explain(clusters, bias, numbers):
    prompt = f"""
You are a crypto analyst.

IMPORTANT:
- You do NOT calculate anything
- You ONLY explain provided data
- No guessing prices

DATA:
Clusters: {json.dumps(clusters)}
Bias: {bias}
Price samples: {numbers.tolist()[:10]}

Return JSON:
{{
  "summary": "...",
  "insight": "...",
  "risk": "low|medium|high"
}}
"""

    res = requests.post(
        OLLAMA_URL,
        json={
            "model": MODEL,
            "prompt": prompt,
            "stream": False
        },
        timeout=120
    )

    return res.json()["response"]


# -------------------------
# 5. PARSE
# -------------------------
def parse_json(text):
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return {}

    return json.loads(match.group(0))


# -------------------------
# 6. REPORT
# -------------------------
def build_report(clusters, bias, explanation):
    md = "# 📊 PRODUCTION TRADING ENGINE v2\n\n"

    md += f"## Market Bias\n{bias}\n\n"

    md += "## Clusters\n"
    for c in clusters:
        md += f"- {c['zone']:.2f} (strength {c['strength']})\n"

    md += "\n## AI Insight\n"
    md += explanation.get("summary", "") + "\n\n"

    md += "## Risk\n"
    md += explanation.get("risk", "unknown") + "\n"

    return md


# -------------------------
# MAIN PIPELINE
# -------------------------
def main():
    print("📊 OCR...")
    numbers = extract_numbers(IMAGE_PATH)
    print(numbers[:10])

    print("\n📡 Clusters...")
    clusters = detect_clusters(numbers)
    print(clusters)

    print("\n🧠 Market Logic...")
    bias = market_bias(clusters)
    print(bias)

    print("\n🤖 AI explanation...")
    raw = explain(clusters, bias, numbers)
    parsed = parse_json(raw)

    print("\n📄 Report...")
    report = build_report(clusters, bias, parsed)

    with open("report.md", "w") as f:
        f.write(report)

    print("\n✅ DONE → report.md")


if __name__ == "__main__":
    main()