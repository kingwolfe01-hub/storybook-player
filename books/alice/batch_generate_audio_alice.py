#!/usr/bin/env python3
"""
《愛麗絲夢遊仙境：小小生活冒險家》64 檔雙語配音批次生成腳本（混合最佳方案）
- 中文旁白 (32 檔)：edge-tts (zh-TW-HsiaoChenNeural 台灣說故事姊姊，含狀聲詞停頓與生活口訣強調)
- 英文對白 (32 檔)：Gemini TTS (gemini-2.5-flash-preview-tts，11 組專屬角色聲線＋逐頁情境演技指令＋雙人對話分聲線)

安裝相依套件（若已跑過小美人魚腳本則無需重裝）：
    pip install --upgrade edge-tts google-genai imageio-ffmpeg

設定 API Key（CMD，於 books/alice 資料夾內執行）：
    set GEMINI_API_KEY=你的_Gemini_API_Key

執行範例：
    python batch_generate_audio.py --only L1_P01 L1_P03 L4_P07
    python batch_generate_audio.py --en-only --force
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

# 英文角色聲線與基本個性設定（已確認所有雙人頁面皆不撞聲）
VOICE_PROFILES = {
    "Alice": {
        "voice": "Leda",
        "direction": (
            "Speak like a bright, curious, polite 7-to-8-year-old elementary school girl, "
            "clear and friendly for Grade 1 English learners, slightly unhurried pace."
        ),
    },
    "White Rabbit": {
        "voice": "Puck",
        "direction": (
            "Speak like an energetic, slightly anxious but warmhearted White Rabbit, "
            "expressive and clear for young learners."
        ),
    },
    "Cheshire Cat": {
        "voice": "Fenrir",
        "direction": (
            "Speak like a playful, mysterious, smiling Cheshire Cat, "
            "whimsical and friendly with lively intonation."
        ),
    },
    "Caterpillar": {
        "voice": "Charon",
        "direction": (
            "Speak like a calm, slow-paced, wise blue caterpillar mentor, "
            "gentle, steady, and reassuring."
        ),
    },
    "Mad Hatter": {
        "voice": "Orus",
        "direction": (
            "Speak like an enthusiastic, theatrical, cheerful Mad Hatter hosting a tea party, "
            "lively and expressive."
        ),
    },
    "March Hare": {
        "voice": "Puck",
        "direction": (
            "Speak like a bouncy, excitable, playful March Hare, "
            "expressive with animated child-friendly energy."
        ),
    },
    "Card Soldiers": {
        "voice": "Fenrir",
        "direction": (
            "Speak like hurried, slightly nervous playing-card soldiers rushing to finish painting roses."
        ),
    },
    "Queen of Hearts": {
        "voice": "Kore",
        "direction": (
            "Speak like a dramatic, commanding Queen of Hearts in a children's storybook, "
            "expressive and clear, never genuinely scary."
        ),
    },
    "Nurse Card": {
        "voice": "Zephyr",
        "direction": (
            "Speak like a gentle, caring, reassuring little playing-card nurse, "
            "warm and soothing."
        ),
    },
    "Everyone": {
        "voice": "Aoede",
        "direction": (
            "Speak joyfully and enthusiastically like a happy group of Wonderland friends cheering together."
        ),
    },
    "Narrator": {
        "voice": "Kore",
        "direction": (
            "Speak like a warm, encouraging Grade 1 English teacher summarizing key sentences clearly and slowly, "
            "pausing distinctly between each sentence so young students can repeat after you."
        ),
    },
}

# 32 頁逐頁情境演技提示（讓同一角色在不同頁面展現準確的情緒轉折）
PAGE_EMOTION_HINTS = {
    # 第一課：兔子洞
    "L1_P01": "Urgent and flustered, shouting while running and checking a pocket watch.",
    "L1_P02": "Curious and excited, calling out joyfully while chasing the rabbit.",
    "L1_P03": "White Rabbit sounds genuinely concerned and caring; Alice replies politely and reassuringly.",
    "L1_P04": "Puzzled and curious, looking closely at a mysterious purple bottle.",
    "L1_P05": "Thoughtful and hesitating gently, inviting young listeners to choose.",
    "L1_P06": "Confident, cheerful, and firm about making a healthy, safe choice.",
    "L1_P07": "White Rabbit praises warmly and energetically; Alice responds brightly and enthusiastically.",
    "L1_P08": "Warm teacher review voice, slow and crisp, with a clear pause after each sentence.",
    # 第二課：蘑菇森林
    "L2_P01": "Playful, grinning, slightly mysterious, asking a teasing question from a tree branch.",
    "L2_P02": "Caterpillar asks slowly and calmly; Alice answers politely and brightly.",
    "L2_P03": "Alice sounds uncomfortable and slightly urgent about her itchy arm; Caterpillar responds calmly with helpful advice.",
    "L2_P04": "Delighted and full of wonder upon seeing colorful flowers.",
    "L2_P05": "Gentle, wise guiding question, encouraging the child to think carefully.",
    "L2_P06": "Proud, bright, and determined like a little forest guardian.",
    "L2_P07": "Cheshire Cat gives a friendly reminder; Alice replies eagerly and sincerely.",
    "L2_P08": "Warm teacher review voice, slow and crisp, with a clear pause after each sentence.",
    # 第三課：六點鐘茶會
    "L3_P01": "Warm, theatrical, and enthusiastically welcoming Alice to the tea table.",
    "L3_P02": "Alice reminds politely and clearly; March Hare agrees cheerfully and energetically.",
    "L3_P03": "March Hare yelps dramatically in surprise from hot tea; Alice responds quickly, calmly, and helpfully.",
    "L3_P04": "Loud, brisk, and playful announcement to switch seats.",
    "L3_P05": "Thoughtful and gently questioning, prompting kids to make a responsible choice.",
    "L3_P06": "Upbeat, proactive, and encouraging everyone to tidy up together.",
    "L3_P07": "Mad Hatter admires the spotless table proudly; Alice celebrates happily.",
    "L3_P08": "Warm teacher review voice, slow and crisp, with a clear pause after each sentence.",
    # 第四課：紅心皇后
    "L4_P01": "Hasty and slightly panicked, urging fellow soldiers to paint faster.",
    "L4_P02": "Queen of Hearts invites boldly and grandly; Alice gives a friendly, upbeat reminder to stretch first.",
    "L4_P03": "Huffy, stomping, and dramatically grumpy like a storybook queen, yet still kid-friendly.",
    "L4_P04": "Soft, attentive, and caring nurse checking on someone in the shade, pausing briefly between the two lines.",
    "L4_P05": "Gentle, comforting, and guiding a calm emotional choice.",
    "L4_P06": "Slow, soothing, and peaceful, demonstrating taking a deep breath.",
    "L4_P07": "Queen of Hearts sounds genuinely relieved, smiling, and happy; Everyone cheers joyfully together!",
    "L4_P08": "Warm teacher review voice, slow and crisp, with a clear pause after each sentence.",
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
    """從 book-data.js 解析出所有包含音檔的頁面物件（排除 COVER）。"""
    if not js_path.exists():
        raise FileNotFoundError(f"找不到繪本資料檔：{js_path}")

    text = js_path.read_text(encoding="utf-8")
    page_blocks = re.findall(r'\{\s*"Page_ID":[\s\S]*?\}', text)
    pages = []
    for block in page_blocks:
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
    """為愛麗絲中文故事的狀聲詞、安全口訣與重點編號加入自然停頓，提升聽覺趣味。"""
    replacements = [
        ("「咻」", "「咻——」"),
        ("「砰！」", "「砰！……」"),
        ("「嘩啦」", "「嘩啦！」"),
        ("「沖、脫、泡、蓋、送」", "「沖、脫、泡、蓋、送！」"),
        ("第一，", "……第一，"),
        ("第二，", "……第二，"),
        ("第三，", "……第三，"),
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
    lower = speaker_name.strip().lower()
    for key, profile in VOICE_PROFILES.items():
        if key.lower() == lower:
            return profile
    for key, profile in VOICE_PROFILES.items():
        if key.lower() in lower:
            return profile
    return VOICE_PROFILES["Alice"]


def pcm_to_mp3(pcm_bytes: bytes, out_path: Path, ffmpeg_exe: str) -> None:
    """將 Gemini TTS 回傳的 24kHz 16-bit mono PCM 轉存為高品質 MP3。"""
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
    page_id: str,
    role: str,
    dialogue: str,
    out_path: Path,
    ffmpeg_exe: str,
    max_retries: int = 3,
) -> None:
    """使用 Gemini TTS 生成英文對白（自動判斷單人或雙人對話模式，並注入逐頁情境演技）。"""
    lines = [ln.strip().strip('"') for ln in dialogue.splitlines() if ln.strip()]
    speakers = [s.strip() for s in role.split("&") if s.strip()]
    scene_hint = PAGE_EMOTION_HINTS.get(page_id, "Expressive, clear, and warm for Grade 1 English learners.")

    is_multi = len(speakers) == 2 and len(lines) >= 2
    if is_multi:
        spk1, spk2 = speakers[0], speakers[1]
        p1 = match_voice_profile(spk1)
        p2 = match_voice_profile(spk2)
        v1 = p1["voice"]
        v2 = p2["voice"] if p2["voice"] != v1 else ("Puck" if v1 != "Puck" else "Aoede")

        prompt = (
            f"Perform this short Grade 1 English storybook dialogue clearly, warmly, and expressively. "
            f"Scene direction: {scene_hint} "
            f"Leave a brief natural pause between speakers and read the exact words verbatim:\n"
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
            f"{profile['direction']} "
            f"Scene direction: {scene_hint} "
            f"Read the following English storybook line(s) verbatim with clear pronunciation for Grade 1 learners:\n"
            f"{joined}"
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

    raise RuntimeError(f"英文配音失敗 ({page_id})：{last_err}")


async def async_main() -> None:
    parser = argparse.ArgumentParser(description="批次生成《愛麗絲夢遊仙境》64 檔中英文配音")
    parser.add_argument("--book-data", default=DEFAULT_BOOK_DATA, help="book-data.js 路徑")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help="音檔輸出資料夾")
    parser.add_argument("--model", default=DEFAULT_TTS_MODEL, help="Gemini TTS 模型")
    parser.add_argument("--only", nargs="*", default=[], help="只生成指定 Page_ID（例如 L1_P01 L4_P07）")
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
    print(f"🎙️ 準備處理《愛麗絲夢遊仙境》共 {total} 頁配音（中文：edge-tts / 英文：{args.model}）...\n")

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
                print(f"[{i}/{total}] 生成英文對白 ({page_id} / {p.get('Role')}) -> {en_path.name}")
                generate_en_audio(
                    client=client,
                    model=args.model,
                    page_id=page_id,
                    role=p.get("Role", "Alice"),
                    dialogue=p["Dialogue_EN_Pure"],
                    out_path=en_path,
                    ffmpeg_exe=ffmpeg_exe,
                )
                if i < total:
                    time.sleep(args.delay)

    print("\n🎉 《愛麗絲夢遊仙境》批次配音作業完成！")


if __name__ == "__main__":
    asyncio.run(async_main())
