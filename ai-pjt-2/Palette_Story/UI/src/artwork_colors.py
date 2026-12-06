
"""작품 이미지의 대표 색상과 명도 분석."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from sklearn.cluster import KMeans

BASE_DIR = Path(__file__).resolve().parent.parent
IMAGE_DIR = BASE_DIR / "data" / "images"
OUTPUT_PATH = BASE_DIR / "data" / "artwork_colors.json"


def find_image(artwork_id: str) -> Path | None:
    """작품 ID에 해당하는 로컬 이미지 찾기."""

    for extension in (".jpg", ".jpeg", ".png", ".webp"):
        path = IMAGE_DIR / f"{artwork_id}{extension}"

        if path.is_file():
            return path

    return None


def rgb_to_hex(rgb) -> str:
    """RGB 값을 HEX 색상 코드로 변환."""

    r, g, b = [int(round(x)) for x in rgb]

    return f"#{r:02X}{g:02X}{b:02X}"


def analyze(artwork_id: str, n_colors: int = 5) -> dict:
    """작품 이미지의 색채 정보 분석."""

    image_path = find_image(str(artwork_id))

    if image_path is None:
        raise FileNotFoundError(
            f"작품 이미지가 없습니다: {artwork_id}"
        )

    # 1. 이미지 읽기 및 크기 축소
    with Image.open(image_path) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
        image.thumbnail((300, 300))

        pixels = np.asarray(image, dtype=np.uint8).reshape(-1, 3)

    # 2. K-Means를 이용해 대표 색상 추출
    model = KMeans(
        n_clusters=n_colors,
        random_state=42,
        n_init=10,
    )

    labels = model.fit_predict(pixels)
    centers = model.cluster_centers_

    # 3. 대표 색상별 픽셀 비율 계산
    counts = np.bincount(labels, minlength=n_colors)
    ratios = counts / counts.sum()

    order = np.argsort(ratios)[::-1]

    palette = []

    for index in order:
        palette.append(
            {
                "hex": rgb_to_hex(centers[index]),
                "ratio": round(float(ratios[index]) * 100, 2),
            }
        )

    # 4. 명도 계산 (Rec. 709 계수 기반 근사값)
    rgb = pixels.astype(np.float32)

    brightness = (
        0.2126 * rgb[:, 0]
        + 0.7152 * rgb[:, 1]
        + 0.0722 * rgb[:, 2]
    )

    average_brightness = float(np.mean(brightness))

    # 5. 명도 대비: 밝기 분포의 90백분위 - 10백분위
    contrast = float(
        np.percentile(brightness, 90)
        - np.percentile(brightness, 10)
    )

    return {
        "artwork_id": str(artwork_id),
        "image_file": image_path.name,
        "palette": palette,
        "average_brightness": round(average_brightness, 2),
        "brightness_contrast": round(contrast, 2),
        "method": "KMeans RGB clustering (5 colors)",
    }


def save_result(result: dict) -> None:
    """작품별 색채 분석 결과를 JSON으로 저장."""

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    if OUTPUT_PATH.exists():
        with OUTPUT_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = {}

    data[result["artwork_id"]] = result

    with OUTPUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_result(artwork_id: str) -> dict | None:
    """저장된 색채 분석 결과 불러오기."""

    if not OUTPUT_PATH.exists():
        return None

    with OUTPUT_PATH.open("r", encoding="utf-8") as f:
        data = json.load(f)

    return data.get(str(artwork_id))


if __name__ == "__main__":
    result = analyze("80567")

    save_result(result)

    print(json.dumps(result, ensure_ascii=False, indent=2))
