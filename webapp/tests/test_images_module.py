"""images.py: one orientation and encoding path for every picture."""

import io

from PIL import Image

from src import images


def _jpeg_on_its_side() -> bytes:
    img = Image.new("RGB", (200, 100), "red")
    exif = Image.Exif()
    exif[0x0112] = 6  # stored lying down, shown rotated a quarter turn
    out = io.BytesIO()
    img.save(out, format="JPEG", exif=exif)
    return out.getvalue()


def test_render_turns_the_picture_upright_and_fits_the_box():
    data = images.render(_jpeg_on_its_side(), 50, "jpeg")
    with Image.open(io.BytesIO(data)) as out:
        assert out.size == (25, 50)


def test_renditions_carry_no_metadata():
    for fmt in ("webp", "jpeg", "png"):
        with Image.open(io.BytesIO(images.render(_jpeg_on_its_side(), 80, fmt))) as out:
            assert not out.getexif()


def test_transparency_is_kept_unless_jpeg():
    source = io.BytesIO()
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(source, format="PNG")
    with Image.open(io.BytesIO(images.render(source.getvalue(), 10, "png"))) as out:
        assert out.mode == "RGBA"
    with Image.open(io.BytesIO(images.render(source.getvalue(), 10, "jpeg"))) as out:
        assert out.mode == "RGB"
