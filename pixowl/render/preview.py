"""Upscaled contact sheets for looking at frames without a panel."""
from PIL import Image

from pixowl.render import H, W


def contact_sheet(frames, path, scale=8, every=4) -> None:
    picks = frames[::every] or frames[:1]
    sheet = Image.new("RGB", (len(picks) * (W * scale + 4), H * scale), (30, 30, 30))
    for i, fr in enumerate(picks):
        sheet.paste(fr.resize((W * scale, H * scale), Image.Resampling.NEAREST), (i * (W * scale + 4), 0))
    sheet.save(path)
