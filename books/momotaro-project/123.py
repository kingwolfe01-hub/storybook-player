import os
from PIL import Image

INPUT_DIR = "raw_images"  # 請將下載的封面與 L1_P01 ~ L4_P08 原圖放進此資料夾
OUTPUT_DIR = os.path.join("books", "momotaro", "images")
TARGET_WIDTH = 1280       # 16:9 繪本最佳解析度
WEBP_QUALITY = 80         # 畫質與檔案大小（約 50~80KB）最佳平衡點

os.makedirs(OUTPUT_DIR, exist_ok=True)

for filename in os.listdir(INPUT_DIR):
    if filename.lower().endswith((".png", ".jpg", ".jpeg")):
        in_path = os.path.join(INPUT_DIR, filename)
        base_name = os.path.splitext(filename)[0]
        out_path = os.path.join(OUTPUT_DIR, f"{base_name}.webp")

        with Image.open(in_path) as img:
            img = img.convert("RGB")
            ratio = TARGET_WIDTH / img.width
            new_height = int(img.height * ratio)
            img = img.resize((TARGET_WIDTH, new_height), Image.Resampling.LANCZOS)
            img.save(out_path, "WEBP", quality=WEBP_QUALITY, method=6)
            size_kb = os.path.getsize(out_path) / 1024
            print(f"✅ {base_name}.webp ({size_kb:.1f} KB)")