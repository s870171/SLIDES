"""Stage 1 — Split narration.txt into per-slide chunks.

Splits on `<break time="2s"/>` appearing on its own line. Strips boundary
break tags but preserves mid-chunk breaks (those become intentional pauses
in ElevenLabs output). Validates chunk count against slide count in the
deck and fails loudly with actionable context on mismatch.
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

from pptx import Presentation

BOUNDARY_PATTERN = re.compile(r'\n\s*<break\s+time="2s"\s*/>\s*\n')
BOUNDARY_BREAK_TAG = re.compile(r'<break\s+time="2s"\s*/>')

log = logging.getLogger(__name__)


def count_slides(deck_path: Path) -> int:
    prs = Presentation(str(deck_path))
    return len(prs.slides)


def split_narration(narration_path: Path) -> list[str]:
    """Split narration text on boundary break tags.

    A boundary break is a `<break time="2s"/>` that sits alone on a line.
    Leading/trailing boundary break tags within a chunk are stripped; breaks
    that remain embedded mid-chunk are preserved for ElevenLabs to voice.
    """
    raw = narration_path.read_text(encoding="utf-8")
    # Normalize line endings so the boundary regex behaves consistently.
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    # Pad with newlines so a break tag on the first or last line still matches.
    padded = "\n" + raw.strip() + "\n"

    parts = BOUNDARY_PATTERN.split(padded)
    chunks: list[str] = []
    for part in parts:
        cleaned = part.strip()
        # Strip any stray boundary-style break tags that ended up at the edges
        # of a chunk because the regex was too strict.
        while True:
            stripped = BOUNDARY_BREAK_TAG.sub("", cleaned, count=1).strip() if cleaned.startswith("<break") else cleaned
            if stripped == cleaned:
                break
            cleaned = stripped
        while cleaned.endswith("/>") and cleaned.rstrip().endswith("/>"):
            tail_match = re.search(r'<break\s+time="2s"\s*/>\s*$', cleaned)
            if not tail_match:
                break
            cleaned = cleaned[: tail_match.start()].rstrip()
        if cleaned:
            chunks.append(cleaned)
    return chunks


def _find_near_boundaries(narration_path: Path, chunks: list[str], expected: int) -> list[int]:
    """Heuristic: return 1-based chunk indices flagged as suspiciously short
    or long compared to the median, so the operator knows where to look."""
    if not chunks:
        return []
    lengths = [len(c) for c in chunks]
    sorted_lengths = sorted(lengths)
    median = sorted_lengths[len(sorted_lengths) // 2] or 1
    suspects: list[tuple[int, int]] = []
    for i, length in enumerate(lengths, start=1):
        ratio = length / median
        if ratio < 0.25 or ratio > 4.0:
            suspects.append((i, length))
    suspects.sort(key=lambda pair: abs(pair[1] - median), reverse=True)
    return [idx for idx, _ in suspects[:5]]


def write_chunks(chunks: list[str], out_dir: Path, force: bool) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    width = max(3, len(str(len(chunks))))
    written: list[Path] = []
    for i, chunk in enumerate(chunks, start=1):
        path = out_dir / f"slide_{i:0{width}d}.txt"
        if path.exists() and not force:
            existing = path.read_text(encoding="utf-8")
            if existing == chunk:
                written.append(path)
                continue
        path.write_text(chunk, encoding="utf-8")
        written.append(path)
    return written


def run(
    narration_path: Path,
    deck_path: Path,
    out_dir: Path,
    force: bool = False,
) -> list[Path]:
    if not narration_path.exists():
        raise FileNotFoundError(f"Narration file not found: {narration_path}")
    if not deck_path.exists():
        raise FileNotFoundError(f"Deck file not found: {deck_path}")

    expected = count_slides(deck_path)
    chunks = split_narration(narration_path)
    log.info("Split narration into %d chunks (deck has %d slides)", len(chunks), expected)

    if len(chunks) != expected:
        suspects = _find_near_boundaries(narration_path, chunks, expected)
        suspect_str = ", ".join(str(s) for s in suspects) if suspects else "no obvious outliers"
        raise ValueError(
            f"Expected {expected} chunks, got {len(chunks)}. "
            f"Check boundaries near chunks {suspect_str}."
        )

    written = write_chunks(chunks, out_dir, force=force)
    log.info("Wrote %d chunk files to %s", len(written), out_dir)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 1 — split narration into per-slide chunks")
    parser.add_argument("--narration", type=Path, default=Path("narration.txt"))
    parser.add_argument("--deck", type=Path, default=Path("deck.pptx"))
    parser.add_argument("--out-dir", type=Path, default=Path("build/chunks"))
    parser.add_argument("--force", action="store_true", help="Overwrite existing chunk files")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    try:
        run(args.narration, args.deck, args.out_dir, force=args.force)
    except (FileNotFoundError, ValueError) as exc:
        log.error("Stage 1 failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
