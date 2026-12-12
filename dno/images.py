def convert(files, out, kind, dpi=150, width=0, quality=90, angle=0, **kwargs):
    from PIL import Image, ImageOps, ImageSequence

    frames = []
    for p in files:
        with Image.open(p) as im:
            if kind != "pdf" and getattr(im, "n_frames", 1) > 1:
                raise ValueError("Много кадров — выберите PDF")
            for frame in ImageSequence.Iterator(im):
                img = ImageOps.exif_transpose(frame).convert("RGBA")
                if angle:
                    img = img.rotate(-angle, expand=True)
                if width and img.width > width:
                    img.thumbnail((width, img.height), Image.Resampling.LANCZOS)
                if kind not in ("png", "webp", "tif"):
                    bg = Image.new("RGB", img.size, "white")
                    bg.paste(img, mask=img.getchannel("A"))
                    img = bg
                frames.append(img)
    if kind == "pdf":
        frames[0].save(
            out,
            save_all=True,
            append_images=frames[1:],
            resolution=float(dpi),
            quality=quality,
        )
    else:
        frames[0].save(out, quality=quality)
        with Image.open(out) as check:
            check.verify()
