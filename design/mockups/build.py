"""Builds the three standalone glass mockups from shared-body.html and one CSS file per look.

Run: python3 design/mockups/build.py   (writes look-*.html next to this file; no dependencies)
"""

from pathlib import Path

HERE = Path(__file__).resolve().parent
LOOKS = {
    "look-a-smoked-gold": "Look A: Smoked Glass (dark, gold)",
    "look-b-aurora": "Look B: Aurora Glass (indigo, moving colour)",
    "look-c-daylight-crystal": "Look C: Daylight Crystal (light, frosted)",
}


def build() -> list[Path]:
    body = (HERE / "shared-body.html").read_text(encoding="utf-8")
    outputs = []
    for slug, title in LOOKS.items():
        css = (HERE / f"{slug}.css").read_text(encoding="utf-8")
        blobs = '<div class="blob b1"></div><div class="blob b2"></div><div class="blob b3"></div>' if "aurora" in slug else ""
        html = (
            "<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">\n"
            f"<title>Grabbit mockup: {title}</title>\n<meta name=\"claude:search\" content=\"Three static glass-style mockups of the Grabbit desktop download manager window, showing dark, animated aurora and light frosted-glass looks of the download list, sidebar and media popup.\">\n<style>\n{css}</style>\n</head>\n<body>\n"
            f"{blobs}\n{body}</body>\n</html>\n"
        )
        out = HERE / f"{slug}.html"
        out.write_text(html, encoding="utf-8")
        outputs.append(out)
    return outputs


if __name__ == "__main__":
    for path in build():
        print(path)
