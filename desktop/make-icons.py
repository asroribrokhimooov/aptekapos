"""Ubox POS logotipidan (loyiha ildizidagi logo.PNG) barcha ikonka va rasmlarni yasaydi.

Ishga tushirish (Pillow backend muhitida bor):
    backend\\.venv\\Scripts\\python.exe desktop\\make-icons.py
"""

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
ICO_SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]


def cut(src: Path) -> Image.Image:
    """Oq fonni shaffof qiladi va chetlarini kesadi.

    Logotip ko'k tuslarda — qizil kanali nolga yaqin, fonda esa 255 ga yaqin. Shuning uchun qizil kanal aynan
    qoplanish darajasini beradi: chetlaridagi silliq (yarim shaffof) piksellar ham to'g'ri chiqadi.
    """
    im = Image.open(src).convert("RGB")
    r, g, b = im.split()
    alpha = r.point(lambda v: 0 if v >= 246 else 255 if v <= 10 else round((246 - v) * 255 / 236))

    def unmix(ch: Image.Image) -> Image.Image:
        # c = a*logo + (1-a)*oq  =>  logo = (c - (1-a)*255) / a
        pairs = zip(ch.tobytes(), alpha.tobytes(), strict=True)
        values = bytes(0 if a == 0 else max(0, min(255, round((c - (255 - a)) * 255 / a))) for c, a in pairs)
        return Image.frombytes("L", ch.size, values)

    out = Image.merge("RGBA", (unmix(r), unmix(g), unmix(b), alpha))
    box = alpha.point(lambda v: 255 if v > 24 else 0).getbbox()
    return out.crop(box)


def square(mark: Image.Image, size: int, pad: float) -> Image.Image:
    """Kvadrat, shaffof fonli."""
    inner = round(size * (1 - 2 * pad))
    k = inner / max(mark.size)
    m = mark.resize((max(1, round(mark.width * k)), max(1, round(mark.height * k))), Image.Resampling.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.alpha_composite(m, ((size - m.width) // 2, (size - m.height) // 2))
    return out


def tile(mark: Image.Image, size: int, pad: float = 0.1, radius: float = 0.22) -> Image.Image:
    """Oq, burchaklari yumaloq plitka ustida — qorong'i vazifalar panelida ham aniq ko'rinadi."""
    s = size * 4
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, s - 1, s - 1), round(s * radius), fill=255)
    mask = mask.resize((size, size), Image.Resampling.LANCZOS)
    bg = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    bg.putalpha(mask)
    bg.alpha_composite(square(mark, size, pad))
    bg.putalpha(ImageChops.multiply(bg.getchannel("A"), mask))
    return bg


def save(im: Image.Image, rel: str) -> None:
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    im.save(p, optimize=True)
    print(f"{rel}: {im.size[0]}x{im.size[1]}, {p.stat().st_size // 1024} KB")


def save_ico(mark: Image.Image, rel: str) -> None:
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    frames = [tile(mark, n, pad=0.04 if n <= 24 else 0.08, radius=0.18) for n in ICO_SIZES]
    frames[-1].save(p, format="ICO", sizes=[(n, n) for n in ICO_SIZES], append_images=frames[:-1])
    print(f"{rel}: {len(frames)} o'lcham, {p.stat().st_size // 1024} KB")


def main() -> None:
    mark = cut(ROOT / "logo.PNG")
    save(square(mark, 256, 0.0), "backend/app/assets/logo.png")  # PDF va Excel hisobotlar
    save(square(mark, 256, 0.0), "web/public/logo.png")  # panel (yon menyu, kirish, chek)
    save(tile(mark, 256), "web/src/app/icon.png")
    save(tile(mark, 180, radius=0.0), "web/src/app/apple-icon.png")
    save_ico(mark, "web/src/app/favicon.ico")
    save(tile(mark, 512), "desktop/build/icon.png")
    save_ico(mark, "desktop/build/icon.ico")
    save(square(mark, 256, 0.0), "desktop/logo.png")  # yuklanish oynasi


if __name__ == "__main__":
    main()
