# Video Enhancer

Скрипт `video_enhancer.py` улучшает видео: **апскейл**, **осветление** и **шумоподавление**.

## Установка
Нужны Python 3 и FFmpeg (`sudo apt install ffmpeg` / `brew install ffmpeg` / `winget install ffmpeg`).
Для нейросетевого апскейла (необязательно) — [realesrgan-ncnn-vulkan](https://github.com/xinntao/Real-ESRGAN-ncnn-vulkan/releases) в PATH.

## Использование
```bash
python3 video_enhancer.py video.mp4                        # x2, авто-осветление, шумодав
python3 video_enhancer.py video.mp4 --height 1080          # до Full HD
python3 video_enhancer.py video.mp4 --denoise hq --sharpen medium --preset slow
python3 video_enhancer.py video.mp4 --brightness 0.05 --gamma 1.4   # ручная яркость
python3 video_enhancer.py video.mp4 --ai --scale 4         # апскейл нейросетью Real-ESRGAN
```

| Параметр | Что делает |
|---|---|
| `--scale` / `--height` | во сколько раз увеличить / до какой высоты |
| `--denoise off/light/medium/strong/hq` | шумоподавление (`hq` = nlmeans, медленно, но лучше) |
| `--sharpen off/light/medium/strong` | резкость |
| `--brightness`, `--gamma`, `--contrast`, `--saturation` | цветокоррекция |
| `--no-auto-light` | отключить автоосветление (по умолчанию тёмное видео осветляется само) |
| `--crf`, `--preset`, `--codec` | качество кодирования |

Порядок обработки: шумодав → апскейл → яркость/контраст → резкость.
