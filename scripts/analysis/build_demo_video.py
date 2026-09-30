#!/usr/bin/env python3
"""Render a narrated Ocean-Eye product demo from checked-in project visuals.

Uses macOS `say` (Aman, Indian English) for local narration and ffmpeg for MP4.
The frames use slow Ken Burns camera moves and crossfades; no scientific image
or metric is synthesized by this presentation script.
"""
from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "media" / "cycloraai-demo.mp4"
W, H, FPS = 1280, 720, 24
BG = (4, 16, 24)
MINT = (102, 211, 190)
WHITE = (238, 246, 243)
MUTED = (167, 190, 190)

SCENES = [
    {
        "image": "docs/figures/cycloraai-earth-explorer.png",
        "focus": (0.57, 0.52),
        "kicker": "CYLORAAI  /  NORTH INDIAN OCEAN",
        "title": "Observe. Analyze. Forecast.",
        "sub": "A research workspace for historical cyclones and current observations.",
        "voice": "Welcome to Ocean-Eye, a research system for exploring tropical cyclones in the North Indian Ocean.",
    },
    {
        "image": "frontend/public/assets/cyclone-reference-atlas.webp",
        "focus": (0.5, 0.5),
        "kicker": "SATELLITE MOTION  /  VISUAL REFERENCE",
        "title": "Follow the storm structure",
        "sub": "A cinematic satellite reference; the globe's CGI markers are illustrative.",
        "voice": "Start on Earth Explorer, then open a historical case. The globe gives geographic context; its stylized cyclone markers are illustrative, not live satellite observations.",
    },
    {
        "image": "data/metadata/diagnostics/2014279N11096_20141007T2100Z.png",
        "focus": (0.5, 0.5),
        "kicker": "HUDHUD  /  7 OCTOBER 2014",
        "title": "Source data stays visible",
        "sub": "HURSAT IR, water vapour and visible channels with SST and environmental context.",
        "voice": "Historical analysis aligns HURSAT infrared, water-vapour and visible imagery with IBTrACS tracks, daily sea-surface temperature and coarse environmental fields. Native source grids and timestamps are preserved.",
    },
    {
        "image": "docs/figures/readme-forecast-metrics.png",
        "focus": (0.5, 0.53),
        "kicker": "EVALUATION  /  THREE CONFIRMATION STORMS",
        "title": "Compare against simple baselines",
        "sub": "Track error in kilometres  •  wind error in knots  •  +6 / +12 / +24 hours",
        "voice": "The project does use machine learning. We compare GRU models against constant-velocity track guidance and tabular ridge intensity baselines. On three confirmation storms, the neural models did not consistently improve on those simpler references.",
    },
    {
        "image": "docs/figures/readme-training-curves.png",
        "focus": (0.51, 0.50),
        "kicker": "MODEL TRAINING  /  THREE RANDOM SEEDS",
        "title": "Train carefully. Report honestly.",
        "sub": "Four satellite/track frames  •  train-only normalization  •  validation early stopping",
        "voice": "The multimodal experiments use four six-hourly input frames, training-only normalization, AdamW, and validation early stopping across three seeds. Their training curves are diagnostic; they do not prove generalization.",
    },
    {
        "image": "docs/figures/readme-proxy-confirmation.png",
        "focus": (0.5, 0.52),
        "kicker": "SEPARATE EXPERIMENT  /  ARCHER-DERIVED TARGET",
        "title": "A proxy is not physical eye truth",
        "sub": "Small confirmation set; storm-to-storm performance varies.",
        "voice": "A separate image classifier predicts a narrow ARCHER-derived eye-signal proxy. It is not an independent physical eye detector, and the results vary between storms.",
    },
    {
        "image": "docs/figures/cycloraai-near-real-time.png",
        "focus": (0.52, 0.50),
        "kicker": "NEAR-REAL-TIME  /  OBSERVATIONS, NOT A LIVE AI FORECAST",
        "title": "Keep sources and times distinct",
        "sub": "Official bulletins  •  satellite imagery  •  SST  •  model guidance",
        "voice": "Near-real-time monitoring is a separate provider pipeline. Official bulletins, satellite imagery and model guidance retain their own source and timestamps. Ocean-Eye does not currently provide a validated live forecast.",
    },
    {
        "image": "docs/figures/cycloraai-earth-explorer.png",
        "focus": (0.55, 0.52),
        "kicker": "CYLORAAI  /  RESEARCH DEMO",
        "title": "Explore the evidence",
        "sub": "Historical replay and experimental monitoring, with limitations in view.",
        "voice": "Ocean-Eye is a research and visualization project. Explore the data, inspect the evidence, and treat every forecast result within its stated limits.",
    },
]


def run(args: list[str]) -> None:
    subprocess.run(args, check=True)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    choices = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/SFNS.ttf",
    ]
    for candidate in choices:
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def cover(path: Path, seconds: float, focus: tuple[float, float], progress: float) -> Image.Image:
    source = Image.open(path).convert("RGB")
    sw, sh = source.size
    aspect = W / H
    if sw / sh > aspect:
        base_h = sh
        base_w = int(sh * aspect)
    else:
        base_w = sw
        base_h = int(sw / aspect)
    # Slow, restrained zoom toward a scene-specific focal point.
    zoom = 1.0 + 0.095 * progress
    crop_w = max(1, int(base_w / zoom))
    crop_h = max(1, int(base_h / zoom))
    cx = sw * focus[0]
    cy = sh * focus[1]
    left = min(max(0, int(cx - crop_w / 2)), sw - crop_w)
    top = min(max(0, int(cy - crop_h / 2)), sh - crop_h)
    crop = source.crop((left, top, left + crop_w, top + crop_h)).resize((W, H), Image.Resampling.LANCZOS)
    return crop


def overlay(frame: Image.Image, scene: dict, number: int, progress: float) -> Image.Image:
    frame = frame.convert("RGBA")
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    # Gradient lower third for readable narration titles.
    for y in range(430, H):
        alpha = int(18 + 190 * ((y - 430) / (H - 430)) ** 1.4)
        sd.line((0, y, W, y), fill=(3, 13, 20, alpha))
    frame = Image.alpha_composite(frame, shade)
    draw = ImageDraw.Draw(frame)
    draw.rounded_rectangle((48, 38, 346, 78), radius=18, fill=(5, 23, 32, 220), outline=(53, 111, 107, 230), width=1)
    draw.ellipse((64, 53, 74, 63), fill=MINT)
    draw.text((88, 50), scene["kicker"], font=font(14, True), fill=(190, 224, 215))
    draw.text((64, 500), scene["title"], font=font(38, True), fill=WHITE, stroke_width=0)
    draw.text((66, 556), scene["sub"], font=font(18), fill=MUTED)
    draw.text((W - 86, 48), f"{number:02d} / {len(SCENES):02d}", font=font(15, True), fill=(202, 220, 218))
    draw.rounded_rectangle((64, 646, W - 64, 650), radius=2, fill=(70, 91, 98, 200))
    draw.rounded_rectangle((64, 646, 64 + int((W - 128) * progress), 650), radius=2, fill=MINT)
    return frame.convert("RGB")


def main() -> None:
    if not shutil.which("say") or not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise SystemExit("This builder needs macOS `say`, ffmpeg and ffprobe.")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cycloraai-demo-") as temp_dir:
        temp = Path(temp_dir)
        audio_files: list[Path] = []
        durations: list[float] = []
        for i, scene in enumerate(SCENES):
            audio = temp / f"voice-{i:02d}.aiff"
            run(["say", "-v", "Aman", "-r", "172", "-o", str(audio), scene["voice"]])
            audio_files.append(audio)
            probe = subprocess.check_output([
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(audio),
            ], text=True)
            durations.append(float(probe.strip()) + 0.28)

        concat_file = temp / "audio.txt"
        concat_file.write_text("\n".join(f"file '{p}'" for p in audio_files) + "\n")
        audio_wav = temp / "narration.wav"
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c:a", "pcm_s16le", str(audio_wav)])

        frames_dir = temp / "frames"
        frames_dir.mkdir()
        frame_id = 0
        for scene_index, (scene, duration) in enumerate(zip(SCENES, durations)):
            source_path = ROOT / scene["image"]
            if not source_path.exists():
                raise FileNotFoundError(source_path)
            count = max(1, round(duration * FPS))
            for local in range(count):
                p = local / max(1, count - 1)
                image = cover(source_path, duration, scene["focus"], p)
                image = overlay(image, scene, scene_index + 1, p)
                image.save(frames_dir / f"frame-{frame_id:06d}.jpg", quality=91, optimize=True)
                frame_id += 1

        frame_pattern = str(frames_dir / "frame-%06d.jpg")
        total = sum(durations)
        run([
            "ffmpeg", "-y", "-v", "warning", "-framerate", str(FPS), "-i", frame_pattern,
            "-i", str(audio_wav), "-vf", f"fade=t=in:st=0:d=0.5,fade=t=out:st={max(0,total-0.6):.2f}:d=0.6",
            "-af", f"afade=t=out:st={max(0,total-0.6):.2f}:d=0.6",
            "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest", str(OUT),
        ])
    print(f"Created {OUT}")
    print(f"Duration about {sum(durations):.1f}s; narration: macOS Aman (Indian English)")


if __name__ == "__main__":
    main()
