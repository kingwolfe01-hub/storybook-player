import os
import json
import base64
import time
import requests

# ================= 設定區 =================
API_KEY = "AIzaSyDVWQRS1-JKvLKMVDlfGjS3iaJhVjI7MjI"  # 請填入您的 Google Cloud API Key
JSON_FILE = "script_data.json"
OUTPUT_BASE = os.path.join("books", "momotaro", "audio")

ROLES = {
    "zh": {
        "narrator": {"languageCode": "cmn-TW", "name": "cmn-TW-Wavenet-A", "speakingRate": 0.94, "pitch": 0.5},
        "momotaro": {"languageCode": "cmn-TW", "name": "cmn-TW-Wavenet-A", "speakingRate": 1.02, "pitch": 3.5},
        "grandma":  {"languageCode": "cmn-TW", "name": "cmn-TW-Wavenet-A", "speakingRate": 0.90, "pitch": -1.5},
        "grandpa":  {"languageCode": "cmn-TW", "name": "cmn-TW-Wavenet-B", "speakingRate": 0.90, "pitch": -2.0},
        "villager": {"languageCode": "cmn-TW", "name": "cmn-TW-Wavenet-A", "speakingRate": 1.00, "pitch": 2.0},
        "dog":      {"languageCode": "cmn-TW", "name": "cmn-TW-Wavenet-C", "speakingRate": 1.02, "pitch": 3.0},
        "monkey":   {"languageCode": "cmn-TW", "name": "cmn-TW-Wavenet-A", "speakingRate": 1.08, "pitch": 5.0},
        "pheasant": {"languageCode": "cmn-TW", "name": "cmn-TW-Wavenet-A", "speakingRate": 0.98, "pitch": 2.2},
        "oni_red":  {"languageCode": "cmn-TW", "name": "cmn-TW-Wavenet-B", "speakingRate": 0.95, "pitch": -3.5},
        "oni_blue": {"languageCode": "cmn-TW", "name": "cmn-TW-Wavenet-C", "speakingRate": 0.95, "pitch": -2.5}
    },
    "en": {
        "narrator": {"languageCode": "en-US", "name": "en-US-Neural2-F", "speakingRate": 0.90, "pitch": 0.5},
        "momotaro": {"languageCode": "en-US", "name": "en-US-Neural2-F", "speakingRate": 0.96, "pitch": 3.5},
        "grandma":  {"languageCode": "en-US", "name": "en-US-Neural2-C", "speakingRate": 0.86, "pitch": -1.5},
        "grandpa":  {"languageCode": "en-US", "name": "en-US-Neural2-D", "speakingRate": 0.86, "pitch": -2.0},
        "villager": {"languageCode": "en-US", "name": "en-US-Neural2-E", "speakingRate": 0.95, "pitch": 2.0},
        "dog":      {"languageCode": "en-US", "name": "en-US-Neural2-A", "speakingRate": 0.98, "pitch": 3.0},
        "monkey":   {"languageCode": "en-US", "name": "en-US-Neural2-F", "speakingRate": 1.04, "pitch": 5.0},
        "pheasant": {"languageCode": "en-US", "name": "en-US-Neural2-C", "speakingRate": 0.94, "pitch": 2.2},
        "oni_red":  {"languageCode": "en-US", "name": "en-US-Neural2-D", "speakingRate": 0.90, "pitch": -3.5},
        "oni_blue": {"languageCode": "en-US", "name": "en-US-Neural2-A", "speakingRate": 0.90, "pitch": -2.5}
    }
}
# ==========================================

TTS_ENDPOINT = "https://texttospeech.googleapis.com/v1/text:synthesize?key=" + API_KEY

def synthesize_segment(text, role, lang, add_pause=False):
    cfg = ROLES[lang].get(role, ROLES[lang]["narrator"])
    pause_tag = '<break time="350ms"/>' if add_pause else ""
    ssml_text = "<speak>" + pause_tag + text + "</speak>"
    payload = {
        "input": {"ssml": ssml_text},
        "voice": {"languageCode": cfg["languageCode"], "name": cfg["name"]},
        "audioConfig": {
            "audioEncoding": "MP3",
            "speakingRate": cfg["speakingRate"],
            "pitch": cfg["pitch"],
            "effectsProfileId": ["headphone-class-device"]
        }
    }
    response = requests.post(TTS_ENDPOINT, json=payload, timeout=30)
    if response.status_code == 200:
        audio_b64 = response.json().get("audioContent", "")
        return base64.b64decode(audio_b64)
    print("  [錯誤] HTTP", response.status_code, response.text)
    return b""

def main():
    if not API_KEY or API_KEY == "YOUR_GOOGLE_CLOUD_API_KEY":
        print("❌ 請先填入您的 Google Cloud API_KEY！")
        return

    zh_dir = os.path.join(OUTPUT_BASE, "zh")
    en_dir = os.path.join(OUTPUT_BASE, "en")
    os.makedirs(zh_dir, exist_ok=True)
    os.makedirs(en_dir, exist_ok=True)

    with open(JSON_FILE, "r", encoding="utf-8") as f:
        pages = json.load(f)

    total = len(pages) * 2
    success_count = 0
    print(f"🎙️ 開始生成 10 角色雙語語音，共 {total} 個 MP3...\n")

    for item in pages:
        page_id = item["id"]
        lines = item["lines"]
        for lang, out_dir in [("zh", zh_dir), ("en", en_dir)]:
            out_path = os.path.join(out_dir, f"{page_id}.mp3")
            if os.path.exists(out_path):
                print(f"⏭️  已存在略過: {out_path}")
                success_count += 1
                continue

            print(f"🔊 合成 {lang.upper()}: {page_id}.mp3 ({len(lines)} 段聲線)...")
            combined_audio = bytearray()
            ok = True
            for idx, line in enumerate(lines):
                seg_bytes = synthesize_segment(line[lang], line["role"], lang, idx > 0)
                if not seg_bytes:
                    ok = False
                    break
                combined_audio.extend(seg_bytes)
                time.sleep(0.15)

            if ok and combined_audio:
                with open(out_path, "wb") as f:
                    f.write(combined_audio)
                success_count += 1

    print(f"\n✅ 全部完成！成功產出 {success_count} / {total} 個語音檔。")

if __name__ == "__main__":
    main()