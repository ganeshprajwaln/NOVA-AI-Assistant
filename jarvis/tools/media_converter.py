from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import List

from PIL import Image

from jarvis.tools.power_ops import _resolve_path


def convert_image(source: str, target_format: str) -> str:
    src = _resolve_path(source)
    if not src.exists() or not src.is_file():
        return f"Image not found: {src.name}."
    fmt = (target_format or "png").strip().lower().lstrip(".")
    if fmt == "jpg":
        fmt = "jpeg"
    if fmt not in {"png", "jpeg", "webp", "bmp", "ico"}:
        return f"Unsupported format '{target_format}'. Try png, jpg, webp, bmp, or ico."
    ext = "jpg" if fmt == "jpeg" else fmt
    out = src.with_suffix(f".{ext}")
    if out.resolve() == src.resolve():
        out = src.with_name(f"{src.stem}_converted.{ext}")
    try:
        with Image.open(src) as img:
            if fmt == "jpeg":
                img = img.convert("RGB")
            img.save(out, format=fmt.upper())
        return f"Converted '{src.name}' to '{out.name}'."
    except Exception as exc:
        return f"Image conversion failed: {exc}"


def merge_pdfs(sources: List[str], output_name: str = "merged.pdf") -> str:
    if not sources or len(sources) < 2:
        return "Provide at least two PDF paths to merge."
    try:
        from pypdf import PdfWriter

        writer = PdfWriter()
        first_dir = None
        added = 0
        for raw in sources:
            p = _resolve_path(raw)
            if p.exists() and p.suffix.lower() == ".pdf":
                if first_dir is None:
                    first_dir = p.parent
                writer.append(str(p))
                added += 1
        if added < 2 or first_dir is None:
            return "Couldn't find at least two valid PDF files to merge."
        out_path = _resolve_path(output_name)
        if not out_path.is_absolute():
            out_path = first_dir / (output_name if output_name.lower().endswith(".pdf") else f"{output_name}.pdf")
        with open(out_path, "wb") as f:
            writer.write(f)
        writer.close()
        return f"Merged {added} PDFs into '{out_path.name}'."
    except Exception as exc:
        return f"PDF merge failed: {exc}"


def split_pdf(source: str, start_page: int, end_page: int) -> str:
    src = _resolve_path(source)
    if not src.exists() or src.suffix.lower() != ".pdf":
        return f"PDF not found: {src.name}."
    try:
        from pypdf import PdfReader, PdfWriter

        reader = PdfReader(str(src))
        total = len(reader.pages)
        s = max(1, min(total, int(start_page)))
        e = max(s, min(total, int(end_page)))
        writer = PdfWriter()
        for idx in range(s - 1, e):
            writer.add_page(reader.pages[idx])
        out = src.with_name(f"{src.stem}_p{s}-{e}.pdf")
        with open(out, "wb") as f:
            writer.write(f)
        return f"Extracted pages {s}-{e} into '{out.name}'."
    except Exception as exc:
        return f"PDF split failed: {exc}"


def _ffmpeg_bin() -> str | None:
    return shutil.which("ffmpeg")


def extract_audio(source: str) -> str:
    ff = _ffmpeg_bin()
    if not ff:
        return "FFmpeg isn't installed yet. Install it via 'winget install Gyan.FFmpeg' to extract audio."
    src = _resolve_path(source)
    if not src.exists():
        return f"Video not found: {src.name}."
    out = src.with_suffix(".mp3")
    try:
        res = subprocess.run(
            [ff, "-y", "-i", str(src), "-vn", "-ab", "192k", str(out)],
            capture_output=True,
            timeout=120,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if res.returncode != 0:
            return "Audio extraction failed."
        return f"Extracted audio to '{out.name}'."
    except Exception as exc:
        return f"Audio extraction failed: {exc}"


def compress_video_for_discord(source: str, target_mb: int = 9) -> str:
    ff = _ffmpeg_bin()
    if not ff:
        return "FFmpeg isn't installed yet. Install it via 'winget install Gyan.FFmpeg' to compress videos."
    src = _resolve_path(source)
    if not src.exists():
        return f"Video not found: {src.name}."
    out = src.with_name(f"{src.stem}_discord.mp4")
    try:
        # Clean H.264 720p fast compress tuned for quick Discord sharing
        res = subprocess.run(
            [
                ff, "-y", "-i", str(src),
                "-vf", "scale='min(1280,iw)':-2",
                "-c:v", "libx264", "-crf", "28", "-preset", "veryfast",
                "-c:a", "aac", "-b:a", "96k",
                str(out),
            ],
            capture_output=True,
            timeout=180,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if res.returncode != 0 or not out.exists():
            return "Video compression failed."
        mb = out.stat().st_size / (1024 * 1024)
        return f"Compressed '{src.name}' to '{out.name}' ({mb:.1f} MB)."
    except Exception as exc:
        return f"Video compression failed: {exc}"
