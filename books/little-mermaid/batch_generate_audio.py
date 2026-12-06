#!/usr/bin/env python3
"""
《小美人魚守護海洋》64 檔雙語配音批次生成腳本（混合最佳方案）
- 中文旁白 (32 檔)：edge-tts (zh-TW-HsiaoChenNeural 台灣說故事姊姊，含狀聲詞停頓與溫柔語調)
- 英文對白 (32 檔)：Gemini TTS (gemini-2.5-flash-preview-tts，依角色年紀配音＋雙人對話分聲線)

安裝相依套件：
    pip install --upgrade edge-tts google-genai imageio-ffmpeg

設定 API Key（CMD，於 books/little-mermaid 資料夾內執行）：
    set GEMINI_API_KEY=你的_Gemini_API_Key

執行範例：
    python batch_generate_audio.py --only L1_P03 L2_P03 L3_P02
    python batch_generate_audio.py
"""

import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import edge_tts
from google import genai
from google.genai import types

DEFAULT_BOOK_DATA = "book-data.js"
DEFAULT_OUT_DIR = "audio"
DEFAULT_TTS_MODEL = "gemini-2.5-flash-preview-tts"

# 中文 Edge-TTS 設定（台灣繁中故事姊姊）
CN_VOICE = "zh-TW-HsiaoChenNeural"
CN_RATE = "-7%"
CN_PITCH = "+2Hz"

# 英文角色聲線與年紀演技設定
VOICE_PROFILES = {
    "Mermaid": {
        "voice": "Leda",
        "direction": "Speak like a bright, kind, expressive 8-to-9-year-old elementary school girl, clear and friendly for Grade 1-2 English learners, slightly unhurried pace."
    },
    "Girl": {
        "voice": "Zephyr",
        "direction": "Speak like a sweet, earnest 7-year-old Grade 1 girl, light and gentle voice, clear pronunciation."
    },
    "Boy": {
        "voice": "Puck",
        "direction": "Speak like an energetic, cheerful 10-year-old Grade 3 boy, bright and expressive."
    },
    "Sea Turtle": {
        "voice": "Charon",
        "direction": "Speak like a gentle, wise, warmhearted grandpa sea turtle, slow and kind."
    },
    "Crab": {
        "voice": "Fenrir",
        "direction": "Speak like a lively, playful, slightly impatient little crab, expressive with bouncy energy."
    },
    "Octopus": {
        "voice": "Orus",
        "direction": "Speak like a helpful, cheerful octopus friend, warm and enthusiastic."
    },
    "Whale": {
        "voice": "Kore",
        "direction": "Speak like a gentle, loving mother whale, warm, calm, and soothing."
    },
    "Fish": {
        "voice": "Zephyr",
        "direction": "Speak like a cute little ocean fish, worried or cheerful depending on the line, clear for young kids."
    },
    "Kids": {
        "voice": "Puck",
        "direction": "Speak like cheerful elementary school children, sincere and clear."
    },
    "Friends": {
        "voice": "Aoede",
        "direction": "Speak warmly and cheerfully like friendly animal companions."
    },
    "Everyone": {
        "voice": "Aoede",
        "direction": "Speak joyfully and enthusiastically like a happy group of ocean friends cheering together."
    },
    "Narrator": {
        "voice": "Kore",
        "direction": "Speak like a warm, encouraging elementary English teacher summarizing key lessons clearly and gently, pausing briefly between each sentence."
    },
}


def resolve_ffmpeg() -> str:
    """尋找可用的 ffmpeg 執行檔（優先系統 PATH，其次 imageio-ffmpeg）。"""
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        raise RuntimeError(
            "找不到 ffmpeg，請執行 `pip install imageio-ffmpeg` 或安裝系統 ffmpeg。"
        )


def parse_book_data(js_path: Path) -> list[dict]:
    """從 book-data.js 解析出所有包含音檔的頁面物件。"""
    if not js_path.exists():
        raise FileNotFoundError(f"找不到繪本資料檔：{js_path}")

    text = js_path.read_text(encoding="utf-8")
    # 擷取 pages 陣列內的每個 JSON 物件
    page_blocks = re.findall(r"\{\s*\"Page_ID\":[\s\S]*?\}", text)
    pages = []
    for block in page_blocks:
        # 清除行尾多餘註解或尾逗號後解析
        cleaned = re.sub(r"//.*", "", block)
        cleaned = re.sub(r",\s*}", "}", cleaned)
        try:
            obj = json.loads(cleaned)
            if obj.get("Lesson_No", 0) > 0:
                pages.append(obj)
        except json.JSONDecodeError as exc:
            print(f"警告：略過無法解析的頁面區塊：{exc}")
    return pages


def enhance_cn_story_for_tts(text: str) -> str:
    """為中文故事的狀聲詞與轉折詞加入自然停頓，讓講故事更有戲劇趣味。"""
    replacements = [
        ("「咕嚕嚕」", "「咕嚕嚕…」"),
        ("「呼」", "「呼——」"),
        ("糟糕！", "糟糕！…… "),
        ("小心翼翼地", "小心翼翼地，"),
        ("「砰」", "「砰！」"),
    ]
    result = text
    for old, new in replacements:
        result = result.replace(old, new)
    return result


async def generate_cn_audio(text: str, out_path: Path) -> None:
    """使用 edge-tts 台灣女聲生成中文故事 MP3。"""
    styled_text = enhance_cn_story_for_tts(text)
    communicate = edge_tts.Communicate(
        text=styled_text,
        voice=CN_VOICE,
        rate=CN_RATE,
        pitch=CN_PITCH,
    )
    await communicate.save(str(out_path))


def match_voice_profile(speaker_name: str) -> dict:
    """依角色名稱匹配最適合的聲線與語氣指令。"""
    lower = speaker_name.lower()
    for key, profile in VOICE_PROFILES.items():
        if key.lower() in lower:
            return profile
    return VOICE_PROFILES["Mermaid"]


def pcm_to_mp3(pcm_bytes: bytes, out_path: Path, ffmpeg_exe: str) -> None:
    """將 Gemini TTS 回傳的 24kHz 16-bit mono PCM 轉存為 MP3。"""
    cmd = [
        ffmpeg_exe,
        "-y",
        "-f", "s16le",
        "-ar", "24000",
        "-ac", "1",
        "-i", "pipe:0",
        "-codec:a", "libmp3lame",
        "-q:a", "2",
        str(out_path),
    ]
    proc = subprocess.run(
        cmd,
        input=pcm_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg 轉檔失敗：{proc.stderr.decode('utf-8', errors='ignore')}")


def extract_audio_pcm(response) -> bytes | None:
    """從 Gemini TTS 回應中擷取音訊位元組。"""
    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline_data = getattr(part, "inline_data", None)
            if inline_data and getattr(inline_data, "data", None):
                return inline_data.data
    return None


def generate_en_audio(
    client: genai.Client,
    model: str,
    role: str,
    dialogue: str,
    out_path: Path,
    ffmpeg_exe: str,
    max_retries: int = 3,
) -> None:
    """使用 Gemini TTS 生成英文對白（自動判斷單人或雙人對話模式）。"""
    lines = [ln.strip().strip('"') for ln in dialogue.splitlines() if ln.strip()]
    speakers = [s.strip() for s in role.split("&") if s.strip()]

    is_multi = len(speakers) == 2 and len(lines) >= 2
    if is_multi:
        spk1, spk2 = speakers[0], speakers[1]
        p1 = match_voice_profile(spk1)
        p2 = match_voice_profile(spk2)
        # 若兩個角色剛好分到同一個 voice，自動微調第二位避免撞聲
        v1 = p1["voice"]
        v2 = p2["voice"] if p2["voice"] != v1 else ("Puck" if v1 != "Puck" else "Aoede")

        prompt = (
            f"Perform this short elementary-school English storybook dialogue clearly and warmly "
            f"for Grade 1-2 learners, leaving a brief natural pause between speakers:\n"
            f"{spk1} ({p1['direction']}): {lines[0]}\n"
            f"{spk2} ({p2['direction']}): {' '.join(lines[1:])}"
        )
        speech_cfg = types.SpeechConfig(
            multi_speaker_voice_config=types.MultiSpeakerVoiceConfig(
                speaker_voice_configs=[
                    types.SpeakerVoiceConfig(
                        speaker=spk1,
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=v1)
                        ),
                    ),
                    types.SpeakerVoiceConfig(
                        speaker=spk2,
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=v2)
                        ),
                    ),
                ]
            )
        )
    else:
        profile = match_voice_profile(role)
        joined = " ... ".join(lines)
        prompt = (
            f"{profile['direction']} Read the following English storybook line(s) clearly "
            f"for young learners with lively, natural emotion:\n{joined}"
        )
        speech_cfg = types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=profile["voice"])
            )
        )

    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=speech_cfg,
                ),
            )
            pcm = extract_audio_pcm(response)
            if pcm:
                pcm_to_mp3(pcm, out_path, ffmpeg_exe)
                return
            raise RuntimeError("API 回傳未包含音訊資料。")
        except Exception as exc:
            last_err = exc
            wait_sec = 4 * attempt
            print(f"  [重試 {attempt}/{max_retries}] 英文配音錯誤：{exc}，等待 {wait_sec} 秒...")
            time.sleep(wait_sec)

    raise RuntimeError(f"英文配音失敗：{last_err}")


async def async_main() -> None:
    parser = argparse.ArgumentParser(description="批次生成《小美人魚守護海洋》64 檔中英文配音")
    parser.add_argument("--book-data", default=DEFAULT_BOOK_DATA, help="book-data.js 路徑")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="音檔輸出資料夾")
    parser.add_argument("--model", default=DEFAULT_TTS_MODEL, help="Gemini TTS 模型")
    parser.add_argument("--only", nargs="*", default=[], help="只生成指定 Page_ID（例如 L1_P03 L2_P03）")
    parser.add_argument("--cn-only", action="store_true", help="只生成中文配音")
    parser.add_argument("--en-only", action="store_true", help="只生成英文配音")
    parser.add_argument("--force", action="store_true", help="強制覆蓋已存在的音檔")
    parser.add_argument("--delay", type=float, default=1.5, help="每次 Gemini API 呼叫間隔秒數")
    args = parser.parse_args()

    pages = parse_book_data(Path(args.book_data))
    if args.only:
        only_set = set(args.only)
        pages = [p for p in pages if p.get("Page_ID") in only_set]

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    client = None
    ffmpeg_exe = None
    if not args.cn_only:
        if not os.environ.get("GEMINI_API_KEY"):
            print("錯誤：生成英文配音請先設定環境變數 GEMINI_API_KEY。", file=sys.stderr)
            sys.exit(1)
        client = genai.Client(http_options={"api_version": "v1beta"})
        ffmpeg_exe = resolve_ffmpeg()

    total = len(pages)
    print(f"準備處理 {total} 頁配音（中文：edge-tts / 英文：{args.model}）...\n")

    for i, p in enumerate(pages, start=1):
        page_id = p.get("Page_ID", f"P{i}")

        # 1. 中文旁白
        if not args.en_only and p.get("Audio_CN_Filename") and p.get("Story_CN"):
            cn_path = out_dir / p["Audio_CN_Filename"]
            if cn_path.exists() and not args.force:
                print(f"[{i}/{total}] 略過已存在中文：{cn_path.name}")
            else:
                print(f"[{i}/{total}] 生成中文旁白 -> {cn_path.name}")
                await generate_cn_audio(p["Story_CN"], cn_path)

        # 2. 英文對白
        if not args.cn_only and p.get("Audio_EN_Filename") and p.get("Dialogue_EN_Pure"):
            en_path = out_dir / p["Audio_EN_Filename"]
            if en_path.exists() and not args.force:
                print(f"[{i}/{total}] 略過已存在英文：{en_path.name}")
            else:
                print(f"[{i}/{total}] 生成英文對白 ({p.get('Role')}) -> {en_path.name}")
                generate_en_audio(
                    client=client,
                    model=args.model,
                    role=p.get("Role", "Mermaid"),
                    dialogue=p["Dialogue_EN_Pure"],
                    out_path=en_path,
                    ffmpeg_exe=ffmpeg_exe,
                )
                if i < total:
                    time.sleep(args.delay)

    print("\n批次配音作業完成！")


if __name__ == "__main__":
    asyncio.run(async_main())