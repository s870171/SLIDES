"""Generate a 3-slide test_deck.pptx for the Stage 1 test case."""
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt


def main() -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    titles = [
        ("Slide One", "Intro to the test deck."),
        ("Slide Two", "Mid-deck content with a mid-chunk pause."),
        ("Slide Three", "Closing slide."),
    ]
    blank = prs.slide_layouts[5]
    for title, body in titles:
        slide = prs.slides.add_slide(blank)
        tf = slide.shapes.title.text_frame
        tf.text = title
        box = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(11), Inches(2))
        box.text_frame.text = body
        for para in box.text_frame.paragraphs:
            for run in para.runs:
                run.font.size = Pt(24)
    out = Path(__file__).resolve().parent / "test_deck.pptx"
    prs.save(str(out))
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
