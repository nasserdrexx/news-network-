from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "assets" / "entertainment-pulse-logo.png"
WATERMARK_OUTPUT = (
    ROOT / "assets" / "entertainment-pulse-watermark.png"
)


def font(size, bold=False):
    font_names = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
    ]

    if not bold:
        font_names = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        ] + font_names

    for font_name in font_names:
        try:
            return ImageFont.truetype(font_name, size)
        except OSError:
            continue

    return ImageFont.load_default()


def generate_logo():
    size = 512
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    draw.rounded_rectangle(
        (16, 16, 496, 496),
        radius=92,
        fill=(20, 12, 45, 255)
    )
    draw.rounded_rectangle(
        (36, 36, 476, 476),
        radius=74,
        outline=(255, 191, 72, 255),
        width=5
    )

    draw.polygon(
        [(256, 76), (281, 132), (341, 139),
         (296, 181), (307, 241), (256, 211),
         (205, 241), (216, 181), (171, 139),
         (231, 132)],
        fill=(255, 191, 72, 255)
    )
    draw.polygon(
        [(196, 154), (332, 210), (196, 266)],
        fill=(255, 77, 124, 255)
    )
    draw.arc(
        (116, 113, 396, 393),
        start=190,
        end=350,
        fill=(69, 214, 255, 255),
        width=12
    )

    name_font = font(45, bold=True)
    name = "ENTERTAINMENT"
    name_box = draw.textbbox((0, 0), name, font=name_font)
    name_width = name_box[2] - name_box[0]
    draw.text(
        ((size - name_width) / 2, 365),
        name,
        fill=(255, 255, 255, 255),
        font=name_font
    )

    pulse_font = font(34, bold=True)
    pulse = "PULSE"
    pulse_box = draw.textbbox((0, 0), pulse, font=pulse_font)
    pulse_width = pulse_box[2] - pulse_box[0]
    draw.text(
        ((size - pulse_width) / 2, 420),
        pulse,
        fill=(255, 191, 72, 255),
        font=pulse_font
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT, format="PNG", optimize=True)


def generate_watermark():
    size = 512
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    draw.rounded_rectangle(
        (56, 56, 456, 456),
        radius=92,
        fill=(20, 12, 45, 210)
    )
    draw.polygon(
        [(256, 112), (282, 171), (346, 179),
         (298, 224), (309, 288), (256, 257),
         (203, 288), (214, 224), (166, 179),
         (230, 171)],
        fill=(255, 191, 72, 255)
    )
    draw.polygon(
        [(205, 191), (329, 242), (205, 293)],
        fill=(255, 77, 124, 255)
    )
    draw.arc(
        (111, 112, 401, 402),
        start=190,
        end=350,
        fill=(69, 214, 255, 255),
        width=14
    )

    WATERMARK_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(WATERMARK_OUTPUT, format="PNG", optimize=True)


if __name__ == "__main__":
    generate_logo()
    generate_watermark()
