#!/usr/bin/env python3
"""
《小美人魚守護海洋》33 頁繪本批次生圖腳本（嚴格角色鎖定升級版）
Google GenAI SDK + Nano Banana 2.1

特色：
1. 強制鎖定傳統亞麻畫布油彩畫風（無 AI 塑膠油膩反光）與國小低年級 3.5 頭身可愛童書比例，嚴禁寫實成人比例。
2. 嚴格鎖定角色年齡與造型：
   - 小美人魚莉莉：國小二年級 8-9 歲（栗棕微捲髮、黃色熱帶花、米白金邊刺繡短衫、深翡翠綠魚尾）
   - 哥哥（男孩）：國小三年級 10 歲（較高、黑色短髮、亮黃色T恤、卡其短褲）
   - 妹妹（女孩）：國小一年級 7 歲（明顯較矮、黑色短髮配髮夾、薄荷綠洋裝）
   - 海龜爺爺：固定配戴圓框黃銅小眼鏡
   - 小螃蟹：可愛圓潤橘紅螃蟹
3. 雙參考圖自動鎖定機制：
   - 全書帶入 cover.webp 鎖定畫風與人魚／海龜／螃蟹造型。
   - 第 3 課與第 4 課結局（出現人類小孩的頁面）會自動額外帶入 L3_P01.webp 作為第二張參考圖，確保哥哥與妹妹 100% 長相與服裝一致！

使用範例（CMD，於 books/little-mermaid 資料夾內執行）：
    set GEMINI_API_KEY=你的金鑰
    python batch_generate_images.py --out-dir images --ref images/cover.webp --force
    python batch_generate_images.py --out-dir images --ref images/cover.webp --only L1_P03 L1_P04 L2_P01 --force
"""

import argparse
import os
import re
import sys
import time
from io import BytesIO
from pathlib import Path

from google import genai
from google.genai.types import GenerateContentConfig, ImageConfig
from PIL import Image

DEFAULT_MODEL = "gemini-nano-banana-2.1"
DEFAULT_PROMPTS_MD = "little-mermaid-prompts.md"
DEFAULT_OUTPUT_DIR = "images"

# 需要出現兩位台灣小朋友（10歲哥哥 + 7歲妹妹）的頁碼
KIDS_PAGES = {
    "L3_P02", "L3_P03", "L3_P04", "L3_P05", "L3_P06", "L3_P07", "L3_P08",
    "L4_P06", "L4_P07",
}

CHARACTER_BIBLE_LOCK = (
    "STRICT ART & CHARACTER CONSISTENCY RULES:\n"
    "1. STYLE: Classic hand-painted matte traditional oil painting on textured linen canvas, "
    "visible painterly brushstrokes, matte mineral pigments, ZERO glossy digital or plastic AI sheen.\n"
    "2. PROPORTIONS: Keep the EXACT cute rounded 3.5-head-tall elementary storybook child proportions "
    "(round child face, rosy cheeks, big friendly expressive eyes) from the reference image. "
    "STRICTLY FORBIDDEN to draw realistic adult, teenager, or elongated classical painting proportions.\n"
    "3. LILY (Little Mermaid, Grade 2, age 8-9): Always a cute 8-to-9-year-old girl with warm chestnut-brown "
    "wavy hair, a bright yellow tropical flower hairpin, a modest cream-and-gold embroidered sea-tunic top, "
    "and a shimmering deep jade-green mermaid tail.\n"
    "4. SEA FRIENDS: Grandpa Sea Turtle is ALWAYS a cute plump green sea turtle wearing tiny round brass "
    "spectacles. Little Crab is ALWAYS a cute round cheerful orange-red crab.\n"
    "5. HUMAN KIDS (when present): Older brother is a cute 10-year-old (Grade 3, slightly taller) Taiwanese boy "
    "with short neat black hair, bright yellow t-shirt, and khaki shorts. Younger sister is a cute 7-year-old "
    "(Grade 1, noticeably shorter) Taiwanese girl with short black hair, hairclips, and a mint-green sundress. "
    "Both MUST match the exact cute 3.5-head-tall oil-painted storybook child style.\n"
    "6. NO TEXT: Strictly text-free, no words, no letters, no speech bubbles, no watermarks.\n"
)


def parse_prompts_markdown(md_path: Path) -> list[dict]:
    """從 little-mermaid-prompts.md 的 Markdown 表格解析 Page_ID、檔名與英文提示詞。"""
    if not md_path.exists():
        raise FileNotFoundError(f"找不到提示詞檔案：{md_path}")

    text = md_path.read_text(encoding="utf-8")
    pattern = re.compile(
        r"^\|\s*\*\*([A-Z0-9_]+)\*\*\s*\|\s*`([^`]+)`\s*\|\s*(.+?)\s*\|\s*$",
        re.MULTILINE,
    )
    items = []
    for match in pattern.finditer(text):
        page_id, filename, prompt = match.groups()
        items.append(
            {
                "page_id": page_id.strip(),
                "filename": filename.strip(),
                "prompt": prompt.strip(),
            }
        )
    return items


def extract_image_bytes(response) -> bytes | None:
    """從 generate_content 回應中擷取生成的圖片位元組。"""
    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            inline_data = getattr(part, "inline_data", None)
            if inline_data and getattr(inline_data, "data", None):
                return inline_data.data
    return None


def generate_single_image(
    client: genai.Client,
    model: str,
    prompt: str,
    ref_image: Image.Image | None,
    kids_ref_image: Image.Image | None,
    page_id: str,
    aspect_ratio: str,
    image_size: str,
    max_retries: int = 3,
) -> Image.Image:
    """呼叫 Gemini Nano Banana 模型生成單張圖片，支援封面與小孩雙參考圖鎖定與 429 重試。"""
    refs: list[Image.Image] = []
    if ref_image is not None and page_id != "COVER":
        refs.append(ref_image)
    if kids_ref_image is not None and page_id in KIDS_PAGES:
        refs.append(kids_ref_image)

    if refs:
        if page_id.endswith("_P08"):
            instruction = (
                f"{CHARACTER_BIBLE_LOCK}\n"
                "Match the exact matte oil-painting texture and character designs from the reference image(s), "
                "and create this decorative border frame with a completely clean empty parchment center:\n"
                f"{prompt}"
            )
        elif len(refs) == 2:
            instruction = (
                f"{CHARACTER_BIBLE_LOCK}\n"
                "Reference Image 1 defines the matte oil-painting style, 8-to-9-year-old mermaid Lily, "
                "spectacled sea turtle, and orange crab. Reference Image 2 defines the exact appearance "
                "and outfits of the 10-year-old boy (yellow t-shirt) and 7-year-old girl (mint-green sundress). "
                "Keep ALL characters 100% consistent with both references and generate this new scene:\n"
                f"{prompt}"
            )
        else:
            instruction = (
                f"{CHARACTER_BIBLE_LOCK}\n"
                "Match the exact matte traditional oil-painting brushwork and cute 3.5-head-tall child "
                "proportions from the reference image. Generate this new scene faithfully:\n"
                f"{prompt}"
            )
        contents = [*refs, instruction]
    else:
        contents = f"{CHARACTER_BIBLE_LOCK}\n{prompt}"

    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            response = client.models.generate_content(
                model=model,
                contents=contents,
                config=GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=ImageConfig(
                        aspect_ratio=aspect_ratio,
                        image_size=image_size,
                    ),
                ),
            )
            img_bytes = extract_image_bytes(response)
            if img_bytes:
                return Image.open(BytesIO(img_bytes)).convert("RGB")
            raise RuntimeError("API 回傳成功但未包含圖片資料（可能被安全規則過濾）。")
        except Exception as exc:
            last_err = exc
            wait_sec = 5 * attempt
            print(f"  [重試 {attempt}/{max_retries}] 發生錯誤：{exc}，等待 {wait_sec} 秒後重試...")
            time.sleep(wait_sec)

    raise RuntimeError(f"{page_id} 在重試 {max_retries} 次後仍失敗：{last_err}")


def main() -> None:
    parser = argparse.ArgumentParser(description="批次生成《小美人魚守護海洋》33 頁繪本插圖（嚴格角色鎖定版）")
    parser.add_argument("--prompts", default=DEFAULT_PROMPTS_MD, help="提示詞 Markdown 路徑")
    parser.add_argument("--out-dir", default=DEFAULT_OUTPUT_DIR, help="圖片輸出資料夾")
    parser.add_argument("--ref", default="images/cover.webp", help="主風格與人魚參考圖路徑（cover.webp）")
    parser.add_argument("--kids-ref", default="", help="兩位小孩參考圖路徑（預設自動使用生成好的 L3_P01.webp）")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Gemini 生圖模型名稱")
    parser.add_argument("--aspect-ratio", default="16:9", help="圖片長寬比")
    parser.add_argument("--image-size", default="1K", choices=["1K", "2K", "4K"], help="輸出解析度")
    parser.add_argument("--delay", type=float, default=3.0, help="每張圖之間的間隔秒數")
    parser.add_argument("--only", nargs="*", default=[], help="只生成指定的 Page_ID（例如 L1_P03 L2_P01）")
    parser.add_argument("--force", action="store_true", help="強制覆蓋已存在的圖檔（注意：不會覆蓋作為參考圖的 COVER）")
    parser.add_argument("--include-cover", action="store_true", help="搭配 --force 時一併重畫 COVER")
    args = parser.parse_args()

    if not os.environ.get("GEMINI_API_KEY"):
        print("錯誤：請先設定環境變數 GEMINI_API_KEY。", file=sys.stderr)
        sys.exit(1)

    items = parse_prompts_markdown(Path(args.prompts))
    if not items:
        print("錯誤：無法從 Markdown 解析到任何提示詞，請確認表格格式。", file=sys.stderr)
        sys.exit(1)

    if args.only:
        only_set = set(args.only)
        items = [item for item in items if item["page_id"] in only_set]

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    ref_image = None
    if args.ref:
        ref_path = Path(args.ref)
        if ref_path.exists():
            ref_image = Image.open(ref_path).convert("RGB")
            print(f"已載入主參考圖（畫風＋8-9歲莉莉＋眼鏡海龜＋小螃蟹）：{ref_path}")
        else:
            print(f"警告：找不到主參考圖 {ref_path}，將改用純文字提示詞生成。")

    kids_ref_image = None
    if args.kids_ref:
        kids_path = Path(args.kids_ref)
        if kids_path.exists():
            kids_ref_image = Image.open(kids_path).convert("RGB")
            print(f"已載入小孩角色參考圖（10歲哥哥＋7歲妹妹）：{kids_path}")
    else:
        default_l3_p01 = out_dir / "L3_P01.webp"
        if default_l3_p01.exists():
            kids_ref_image = Image.open(default_l3_p01).convert("RGB")
            print(f"已自動載入既有 L3_P01.webp 作為小孩角色參考圖：{default_l3_p01}")

    client = genai.Client()
    total = len(items)
    print(f"準備處理 {total} 頁插圖（模型：{args.model}，解析度：{args.image_size}）...\n")

    for i, item in enumerate(items, start=1):
        page_id = item["page_id"]
        out_path = out_dir / item["filename"]

        # 預設保護已定調的封面 cover.webp，除非明確加上 --include-cover
        if page_id == "COVER" and out_path.exists() and not args.include_cover:
            print(f"[{i}/{total}] 保留已定調封面：{out_path.name}")
            continue

        if out_path.exists() and not args.force:
            print(f"[{i}/{total}] 略過已存在檔案：{out_path.name}")
            continue

        print(f"[{i}/{total}] 正在生成 {page_id} -> {out_path.name} ...")
        try:
            img = generate_single_image(
                client=client,
                model=args.model,
                prompt=item["prompt"],
                ref_image=ref_image,
                kids_ref_image=kids_ref_image,
                page_id=page_id,
                aspect_ratio=args.aspect_ratio,
                image_size=args.image_size,
            )
            img.save(out_path, format="WEBP", quality=92, method=6)
            print(f"  ✓ 完成儲存：{out_path}")

            # 一旦重新生成了 L3_P01，立即更新小孩參考圖供後續頁面鎖定角色
            if page_id == "L3_P01" and not args.kids_ref:
                kids_ref_image = img.copy()
                print("  ★ 已鎖定新生成的 L3_P01.webp 作為後續 10歲哥哥＋7歲妹妹 角色參考圖！")
        except Exception as exc:
            print(f"  ✗ 失敗：{exc}")

        if i < total:
            time.sleep(args.delay)

    print("\n批次生圖作業結束！")


if __name__ == "__main__":
    main()