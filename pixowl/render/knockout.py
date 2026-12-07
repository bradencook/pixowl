"""Turn a solid image background into black (LEDs off)."""
from PIL import Image, ImageDraw


def knockout_bg(img: Image.Image, thresh=48) -> Image.Image:
    """Find the colour that dominates the border; unless it's already near-black, flood-fill
    from border pixels of that colour. Enclosed pockets of the exact background colour are
    removed too, except for near-white backgrounds (a white subject would vanish)."""
    img = img.copy()
    w, h = img.size
    px = img.load()
    border = [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]
    counts: dict = {}
    for p in border:
        c = tuple(v // 16 for v in px[p])
        counts[c] = counts.get(c, 0) + 1
    dom, n = max(counts.items(), key=lambda kv: kv[1])
    if n < 0.4 * len(border) or sum(dom) * 16 < 60:
        return img
    exact: dict = {}
    for p in border:
        if tuple(v // 16 for v in px[p]) == dom:
            exact[px[p]] = exact.get(px[p], 0) + 1
    bg = max(exact, key=exact.get)
    for p in border[:: max(1, len(border) // 64)]:
        if tuple(v // 16 for v in px[p]) == dom:
            ImageDraw.floodfill(img, p, (0, 0, 0), thresh=thresh)
    if min(bg) < 230:
        for x in range(w):
            for y in range(h):
                c = px[x, y]
                if abs(c[0] - bg[0]) + abs(c[1] - bg[1]) + abs(c[2] - bg[2]) <= 24:
                    px[x, y] = (0, 0, 0)
    return img
