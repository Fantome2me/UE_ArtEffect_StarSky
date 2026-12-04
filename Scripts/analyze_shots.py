"""按区域统计 PIE 截图，检查「默认天空 → 星空」的擦除形状。

对每张图输出：
  · 整图均值
  · 左 / 中 / 右三条竖带在天空区域（上半屏）的均值 —— 擦除是「从中间向两侧」，
    所以过渡中应该看到 中带 先变（变暗=星空），两侧后变。
"""

import os
import sys

import numpy as np
from PIL import Image

SHOT_DIR = r"E:\UE_ArtEffect_StarSky\Saved\Screenshots\WindowsEditor"


def analyse(path):
    img = Image.open(path).convert("RGB")
    a = np.asarray(img).astype(np.float32) / 255.0
    h, w, _ = a.shape
    lum = a[..., 0] * 0.2126 + a[..., 1] * 0.7152 + a[..., 2] * 0.0722

    # 天空区域：上半屏，且避开最上面的黑边（HUD/letterbox 可能性）
    sky = lum[int(h * 0.05):int(h * 0.45), :]
    third = w // 3
    bands = [
        sky[:, :third].mean(),
        sky[:, third:2 * third].mean(),
        sky[:, 2 * third:].mean(),
    ]
    return {
        "name": os.path.basename(path),
        "mean": float(lum.mean()),
        "max": float(lum.max()),
        "sky": float(sky.mean()),
        "left": float(bands[0]),
        "centre": float(bands[1]),
        "right": float(bands[2]),
        "p99": float(np.percentile(lum, 99)),
    }


def main():
    files = sorted(
        (os.path.join(SHOT_DIR, n) for n in os.listdir(SHOT_DIR) if n.lower().endswith(".png")),
        key=os.path.getmtime,
    )
    if not files:
        print("no screenshots in", SHOT_DIR)
        return 1

    print("%-28s %7s %7s %7s %7s %7s %7s" % ("file", "mean", "sky", "left", "centre", "right", "p99"))
    for f in files:
        r = analyse(f)
        print("%-28s %7.4f %7.4f %7.4f %7.4f %7.4f %7.4f" % (
            r["name"], r["mean"], r["sky"], r["left"], r["centre"], r["right"], r["p99"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
