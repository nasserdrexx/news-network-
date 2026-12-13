from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"

NAVY = (7, 11, 30, 255)
NAVY_LIGHT = (15, 22, 49, 255)
GOLD = (255, 190, 72, 255)
CYAN = (70, 216, 255, 255)
CORAL = (255, 92, 122, 255)
WHITE = (247, 250, 255, 255)


def font(size, bold=True):
    names = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
    ]
    if not bold:
        names = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
        ] + names

    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue

    return ImageFont.load_default()


def gradient(size, top=NAVY, bottom=NAVY_LIGHT):
    width, height = size
    image = Image.new("RGBA", size, top)
    pixels = image.load()

    for y in range(height):
        ratio = y / max(height - 1, 1)
        color = tuple(
            int(top[index] * (1 - ratio) + bottom[index] * ratio)
            for index in range(4)
        )
        for x in range(width):
            pixels[x, y] = color

    return image


def draw_mark(image, center, radius, alpha=255):
    draw = ImageDraw.Draw(image)
    cx, cy = center
    scale = radius / 100

    ring = (
        cx - radius,
        cy - radius,
        cx + radius,
        cy + radius,
    )
    draw.ellipse(ring, outline=(GOLD[0], GOLD[1], GOLD[2], alpha), width=max(2, int(7 * scale)))

    # A global ring and a pulse line make the mark read as music and reach.
    for offset in (-34, 34):
        draw.arc(
            (
                cx - radius + int(offset * scale),
                cy - radius,
                cx + radius + int(offset * scale),
                cy + radius,
            ),
            start=76,
            end=284,
            fill=(CYAN[0], CYAN[1], CYAN[2], alpha),
            width=max(2, int(5 * scale)),
        )

    points = [
        (cx - int(62 * scale), cy),
        (cx - int(42 * scale), cy),
        (cx - int(28 * scale), cy - int(24 * scale)),
        (cx - int(10 * scale), cy + int(34 * scale)),
        (cx + int(8 * scale), cy - int(48 * scale)),
        (cx + int(25 * scale), cy + int(24 * scale)),
        (cx + int(42 * scale), cy),
        (cx + int(62 * scale), cy),
    ]
    draw.line(
        points,
        fill=(CORAL[0], CORAL[1], CORAL[2], alpha),
        width=max(2, int(8 * scale)),
        joint="curve",
    )

    play = [
        (cx - int(10 * scale), cy - int(17 * scale)),
        (cx + int(18 * scale), cy),
        (cx - int(10 * scale), cy + int(17 * scale)),
    ]
    draw.polygon(
        play,
        fill=(WHITE[0], WHITE[1], WHITE[2], alpha),
    )


def add_wordmark(image, x, y, width=None):
    draw = ImageDraw.Draw(image)
    title_font = font(38)
    pulse_font = font(50)
    draw.text((x, y), "ENTERTAINMENT", fill=WHITE, font=title_font)
    draw.text((x, y + 50), "PULSE", fill=GOLD, font=pulse_font)


def generate_logo():
    image = gradient((512, 512))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle(
        (14, 14, 498, 498),
        radius=96,
        outline=GOLD,
        width=4,
    )
    draw_mark(image, (112, 256), 82)

    title_font = font(26)
    pulse_font = font(45)
    draw.text((205, 207), "ENTERTAINMENT", fill=WHITE, font=title_font)
    draw.text((205, 247), "PULSE", fill=GOLD, font=pulse_font)
    draw.line((205, 309, 430, 309), fill=CYAN, width=3)

    image.save(ASSETS / "entertainment-pulse-logo.png", optimize=True)


def generate_avatar():
    image = gradient((512, 512))
    draw = ImageDraw.Draw(image)
    draw.ellipse((38, 38, 474, 474), outline=GOLD, width=5)
    draw_mark(image, (256, 256), 158)
    draw.text(
        (256, 429),
        "EP",
        anchor="mm",
        fill=WHITE,
        font=font(34),
    )
    image.save(ASSETS / "entertainment-pulse-avatar.png", optimize=True)


def generate_banner():
    image = gradient((1500, 500), (7, 11, 30, 255), (23, 31, 67, 255))
    draw = ImageDraw.Draw(image)
    draw_mark(image, (260, 250), 150)
    draw.line((470, 88, 470, 412), fill=(255, 190, 72, 120), width=3)
    draw.text((540, 120), "ENTERTAINMENT", fill=WHITE, font=font(58))
    draw.text((540, 196), "PULSE", fill=GOLD, font=font(82))
    draw.text(
        (545, 305),
        "THE WORLD OF MUSIC, IN ONE PULSE.",
        fill=CYAN,
        font=font(30),
    )
    draw.text(
        (545, 370),
        "UGANDA  ·  AFRICA  ·  INTERNATIONAL",
        fill=WHITE,
        font=font(22),
    )
    image.save(ASSETS / "entertainment-pulse-banner.png", optimize=True)


def generate_watermark():
    image = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse(
        (28, 28, 484, 484),
        fill=(7, 11, 30, 185),
        outline=(255, 190, 72, 235),
        width=5,
    )
    draw_mark(image, (256, 256), 178, alpha=235)
    image.save(ASSETS / "entertainment-pulse-watermark.png", optimize=True)


def main():
    ASSETS.mkdir(parents=True, exist_ok=True)
    generate_logo()
    generate_avatar()
    generate_banner()
    generate_watermark()


if __name__ == "__main__":
    main()
