from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "assets" / "news-network-logo.png"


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
        fill=(7, 26, 51, 255)
    )

    draw.ellipse(
        (130, 88, 382, 340),
        fill=(22, 136, 219, 255),
        outline=(234, 252, 255, 255),
        width=10
    )

    draw.arc(
        (130, 88, 382, 340),
        start=95,
        end=265,
        fill=(234, 252, 255, 255),
        width=10
    )
    draw.arc(
        (130, 88, 382, 340),
        start=275,
        end=445,
        fill=(234, 252, 255, 255),
        width=10
    )

    draw.line(
        (130, 214, 382, 214),
        fill=(234, 252, 255, 255),
        width=10
    )
    draw.arc(
        (190, 88, 322, 340),
        start=80,
        end=280,
        fill=(234, 252, 255, 255),
        width=10
    )
    draw.arc(
        (190, 88, 322, 340),
        start=260,
        end=460,
        fill=(234, 252, 255, 255),
        width=10
    )

    draw.arc(
        (373, 90, 448, 224),
        start=285,
        end=65,
        fill=(255, 77, 103, 255),
        width=14
    )
    draw.arc(
        (398, 69, 487, 234),
        start=285,
        end=65,
        fill=(255, 77, 103, 255),
        width=14
    )
    draw.ellipse(
        (364, 88, 396, 120),
        fill=(255, 77, 103, 255)
    )

    name_font = font(52, bold=True)
    name = "NEWS NETWORK"
    name_box = draw.textbbox((0, 0), name, font=name_font)
    name_width = name_box[2] - name_box[0]
    draw.text(
        ((size - name_width) / 2, 375),
        name,
        fill=(255, 255, 255, 255),
        font=name_font
    )
    draw.rounded_rectangle(
        (126, 436, 386, 444),
        radius=4,
        fill=(69, 215, 255, 255)
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT, format="PNG", optimize=True)


if __name__ == "__main__":
    generate_logo()
