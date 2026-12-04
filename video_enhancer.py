#!/usr/bin/env python3
"""
Video Enhancer — апскейл, осветление и шумоподавление видео.

Работает на базе FFmpeg. Опционально использует нейросеть Real-ESRGAN
(realesrgan-ncnn-vulkan) для более качественного апскейла.

Примеры:
    python3 video_enhancer.py input.mp4
    python3 video_enhancer.py input.mp4 -o out.mp4 --scale 2 --denoise strong
    python3 video_enhancer.py input.mp4 --height 1080 --brightness 0.08
    python3 video_enhancer.py input.mp4 --ai   # апскейл нейросетью Real-ESRGAN
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DENOISE_PRESETS = {
    # hqdn3d: luma_spatial:chroma_spatial:luma_tmp:chroma_tmp — быстрый
    "off": None,
    "light": "hqdn3d=2:1.5:3:2.5",
    "medium": "hqdn3d=4:3:6:4.5",
    "strong": "hqdn3d=6:4.5:9:7",
    # nlmeans — медленнее, но бережнее к деталям
    "hq": "nlmeans=s=3.0:p=7:r=15",
}

SHARPEN_PRESETS = {
    "off": None,
    "light": "unsharp=5:5:0.5:5:5:0.0",
    "medium": "unsharp=5:5:0.9:5:5:0.0",
    "strong": "unsharp=5:5:1.4:5:5:0.0",
}

TARGET_LUMA = 0.45  # целевая средняя яркость (0..1) для авто-осветления


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def require(binary):
    if not shutil.which(binary):
        sys.exit(f"Ошибка: не найден '{binary}'. Установите его и повторите.")


def probe(path):
    out = run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_streams", "-show_format", str(path)],
        capture_output=True, text=True,
    ).stdout
    info = json.loads(out)
    video = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if video is None:
        sys.exit("Ошибка: во входном файле нет видеодорожки.")
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    num, den = (video.get("avg_frame_rate") or "30/1").split("/")
    fps = float(num) / float(den) if float(den) else 30.0
    duration = float(info["format"].get("duration") or 0)
    return int(video["width"]), int(video["height"]), fps, duration, has_audio


def measure_brightness(path, duration):
    """Средняя яркость (0..1) по ~20 кадрам, равномерно взятым из видео."""
    step = max(duration / 20, 0.5) if duration else 1
    res = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
         "-vf", f"fps=1/{step:.3f},scale=320:-2,signalstats,"
                "metadata=print:key=lavfi.signalstats.YAVG",
         "-an", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    values = [float(v) for v in re.findall(r"YAVG=([\d.]+)", res.stderr)]
    if not values:
        return None
    return sum(values) / len(values) / 255.0


def auto_gamma(avg):
    """Подобрать гамму, которая поднимает среднюю яркость к TARGET_LUMA."""
    import math
    if avg is None or avg <= 0.01 or avg >= TARGET_LUMA:
        return 1.0
    # out = in^(1/g)  =>  g = ln(in) / ln(target)
    g = math.log(avg) / math.log(TARGET_LUMA)
    return round(min(max(g, 1.0), 2.2), 3)


def even(n):
    return int(n) // 2 * 2


def build_filters(args, gamma, size, denoise=True):
    f = []
    # 1. Шумоподавление — до апскейла, чтобы не увеличивать шум
    if denoise and DENOISE_PRESETS[args.denoise]:
        f.append(DENOISE_PRESETS[args.denoise])

    # 2. Апскейл (size — строка "W:H" или None)
    if size:
        f.append(f"scale={size}:flags=lanczos+accurate_rnd+full_chroma_int")

    # 3. Яркость / контраст / насыщенность / гамма
    eq = [f"brightness={args.brightness}", f"contrast={args.contrast}",
          f"saturation={args.saturation}", f"gamma={gamma}"]
    f.append("eq=" + ":".join(eq))

    # 4. Резкость — после апскейла
    if SHARPEN_PRESETS[args.sharpen]:
        f.append(SHARPEN_PRESETS[args.sharpen])

    f.append("format=yuv420p")
    return ",".join(f)


def encode_args(args, has_audio):
    a = ["-c:v", args.codec, "-crf", str(args.crf), "-preset", args.preset]
    a += ["-c:a", "aac", "-b:a", "192k"] if has_audio else ["-an"]
    a += ["-movflags", "+faststart"]
    return a


def ai_upscale(args, src, fps, has_audio, vf_pre, vf_post):
    """Апскейл через Real-ESRGAN: кадры -> нейросеть -> сборка видео."""
    require("realesrgan-ncnn-vulkan")
    scale = int(args.scale) if args.scale in (2, 3, 4) else 4
    with tempfile.TemporaryDirectory(prefix="enhance_") as tmp:
        frames_in, frames_out = Path(tmp, "in"), Path(tmp, "out")
        frames_in.mkdir(); frames_out.mkdir()
        print("[1/3] Извлечение кадров...")
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", str(src),
             *(["-vf", vf_pre] if vf_pre else []),
             str(frames_in / "%08d.png")])
        print(f"[2/3] Апскейл нейросетью x{scale} (может занять долго)...")
        run(["realesrgan-ncnn-vulkan", "-i", str(frames_in), "-o", str(frames_out),
             "-n", args.ai_model, "-s", str(scale), "-f", "png"])
        print("[3/3] Сборка видео...")
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-stats", "-y",
               "-framerate", f"{fps}", "-i", str(frames_out / "%08d.png")]
        if has_audio:
            cmd += ["-i", str(src), "-map", "0:v", "-map", "1:a", "-shortest"]
        cmd += ["-vf", vf_post, *encode_args(args, has_audio), str(args.output)]
        run(cmd)


def main():
    p = argparse.ArgumentParser(
        description="Апскейл, осветление и шумоподавление видео.")
    p.add_argument("input", type=Path, help="входное видео")
    p.add_argument("-o", "--output", type=Path,
                   help="выходной файл (по умолчанию <имя>_enhanced.mp4)")
    p.add_argument("--scale", type=float, default=2,
                   help="во сколько раз увеличить (по умолчанию 2; 1 — без апскейла)")
    p.add_argument("--height", type=int,
                   help="целевая высота, напр. 1080 или 2160 (вместо --scale)")
    p.add_argument("--denoise", choices=DENOISE_PRESETS, default="medium",
                   help="сила шумоподавления (hq — медленный и качественный)")
    p.add_argument("--sharpen", choices=SHARPEN_PRESETS, default="light",
                   help="повышение резкости")
    p.add_argument("--brightness", type=float, default=0.0,
                   help="добавить яркость, -1..1 (напр. 0.05)")
    p.add_argument("--gamma", type=float,
                   help="гамма вручную (>1 — светлее). По умолчанию подбирается автоматически")
    p.add_argument("--no-auto-light", action="store_true",
                   help="не осветлять автоматически")
    p.add_argument("--contrast", type=float, default=1.05, help="контраст (1 — без изменений)")
    p.add_argument("--saturation", type=float, default=1.1, help="насыщенность (1 — без изменений)")
    p.add_argument("--crf", type=int, default=18, help="качество кодирования (меньше — лучше)")
    p.add_argument("--preset", default="medium", help="пресет x264/x265 (slow — качественнее)")
    p.add_argument("--codec", default="libx264", help="видеокодек: libx264 или libx265")
    p.add_argument("--ai", action="store_true",
                   help="апскейл нейросетью Real-ESRGAN (нужен realesrgan-ncnn-vulkan)")
    p.add_argument("--ai-model", default="realesr-animevideov3",
                   help="модель Real-ESRGAN (realesr-animevideov3, realesrgan-x4plus, ...)")
    args = p.parse_args()

    require("ffmpeg"); require("ffprobe")
    if not args.input.is_file():
        sys.exit(f"Ошибка: файл не найден: {args.input}")
    args.output = args.output or args.input.with_name(args.input.stem + "_enhanced.mp4")

    w, h, fps, duration, has_audio = probe(args.input)
    print(f"Вход: {w}x{h}, {fps:.2f} fps, {duration:.1f} c, аудио: {'да' if has_audio else 'нет'}")

    if args.gamma is not None:
        gamma = args.gamma
    elif args.no_auto_light:
        gamma = 1.0
    else:
        avg = measure_brightness(args.input, duration)
        gamma = auto_gamma(avg)
        if avg is not None:
            print(f"Средняя яркость: {avg:.2f} -> гамма {gamma}")

    if args.ai:
        pre = DENOISE_PRESETS[args.denoise] or ""
        # после нейросети при --height подгоняем точную высоту
        size = f"-2:{even(args.height)}" if args.height else None
        post = build_filters(args, gamma, size, denoise=False)
        ai_upscale(args, args.input, fps, has_audio, pre, post)
    else:
        if args.height:
            size = f"{even(w * args.height / h)}:{even(args.height)}"
        elif args.scale != 1:
            size = f"{even(w * args.scale)}:{even(h * args.scale)}"
        else:
            size = None
        vf = build_filters(args, gamma, size)
        print(f"Фильтры: {vf}")
        run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-stats", "-y",
             "-i", str(args.input), "-vf", vf, *encode_args(args, has_audio),
             str(args.output)])

    ow, oh, *_ = probe(args.output)
    print(f"Готово: {args.output} ({ow}x{oh})")


if __name__ == "__main__":
    main()
