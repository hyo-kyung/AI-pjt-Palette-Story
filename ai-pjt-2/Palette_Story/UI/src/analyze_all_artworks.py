from pathlib import Path

from artwork_colors import analyze, save_result

IMAGE_DIR = Path("data/images")


def main():
    images = sorted(IMAGE_DIR.glob("*.jpg"))

    print(f"이미지 파일 {len(images)}개 발견")

    for index, image_path in enumerate(images, start=1):
        artwork_id = image_path.stem

        try:
            result = analyze(artwork_id)
            save_result(result)

            print(
                f"[{index}/{len(images)}] "
                f"{artwork_id}: 분석 및 저장 완료"
            )

        except Exception as error:
            print(
                f"[{index}/{len(images)}] "
                f"{artwork_id}: 오류 - {error}"
            )

    print("색채 분석 작업 종료")


if __name__ == "__main__":
    main()