"""Prepare the project-card sources that ChatGPT drew, so build.py can draw the cards in the hero's style.

    python scripts/cut_cards.py shapes SHEET.png       six black die-cut silhouettes on white, 3x2, reading order
    python scripts/cut_cards.py object SLUG PHOTO.png  one object photographed on flat white

shapes -> assets/cards/shapes.json: per card, an SVG path of its outline in a 0..1000-wide box, the box height, and
          where its top bump (the pip) and two bottom bumps (the coins) sit.
object -> assets/cards/obj-<slug>.png: the object in greyscale with the white background made transparent,
          cropped to the object. build.py turns it into characters, like the portrait.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "cards"
SLUGS = ["21st", "agentdesk", "thesisflow", "quantumpdf", "chess", "portfolio"]  # the sheet's order (slot 2 was drawn for an earlier project)


def components(mask, min_area):
    lab, n = ndimage.label(mask)
    sizes = ndimage.sum(mask, lab, range(1, n + 1))
    return lab, [(int(s), sl, k) for k, (s, sl) in enumerate(zip(sizes, ndimage.find_objects(lab)), 1) if s >= min_area]


def bump(mask, rows, side):
    """Centre and radius of the round bump in `rows` (a slice), on the left, right or middle."""
    h, w = mask.shape
    band = np.zeros_like(mask)
    band[rows] = mask[rows]
    lab, found = components(band, 30)
    xc = lambda t: (t[1][1].start + t[1][1].stop) / 2
    pick = {"left": min, "right": max}.get(side)
    t = pick(found, key=xc) if pick else min(found, key=lambda t: abs(xc(t) - w / 2))
    ys, xs = t[1]
    r = (xs.stop - xs.start) / 2
    cy = ys.stop - r if rows.start and rows.start > h / 2 else ys.start + r
    return [round(xc(t)), round(cy), round(r)]


def shapes(sheet):
    im = np.asarray(Image.open(sheet).convert("L"))
    ink = im < 128
    lab, found = components(ink, ink.size * .02)
    assert len(found) == 6, f"expected 6 silhouettes, found {len(found)}"
    found.sort(key=lambda t: (round((t[1][0].start + t[1][0].stop) / 2 / (im.shape[0] / 2.5)), t[1][1].start))
    meta = {}
    for slug, (_, sl, k) in zip(SLUGS, found):
        m = ndimage.binary_fill_holes(lab[sl] == k)  # the main piece only: loose curls beside it are dropped
        h, w = m.shape
        s = 1000 / w
        up = cv2.resize(m.astype(np.uint8) * 255, (1000, round(h * s)), interpolation=cv2.INTER_CUBIC)
        up = (cv2.GaussianBlur(up, (5, 5), 0) > 127).astype(np.uint8)
        cs, _ = cv2.findContours(up, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        assert len(cs) == 1, f"{slug}: {len(cs)} outlines"
        poly = cv2.approxPolyDP(cs[0], 1.2, True)[:, 0]
        d = "M" + "L".join(f"{x} {y}" for x, y in poly) + "Z"
        H = up.shape[0]
        mm = up.astype(bool)
        width = mm.sum(1)
        top = int(np.argmax(width > 220))                    # above this only the pip's bump is cut
        bottom = int(len(width) - np.argmax(width[::-1] > 550))  # below this only the two coin bumps are
        meta[slug] = dict(h=H, d=d, pip=bump(mm, slice(0, top), "mid"),
                          coins=[bump(mm, slice(bottom, H), "left"), bump(mm, slice(bottom, H), "right")])
        print(f"{slug:11s} 1000x{H}  {len(poly)} points  pip={meta[slug]['pip']} coins={meta[slug]['coins']}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "shapes.json").write_text(json.dumps(meta, indent=1) + "\n")


def obj(slug, photo, keep_parts=False, open_gaps=False):
    """keep_parts: keep every sizeable piece of the photo (a trophy's loose rays), not only the largest. Safe for one
    object per photo; never for a sheet, where it would pull in shards of the neighbours.
    open_gaps: white areas enclosed by the object (between a wreath and its cup) stay background, when they're big
    enough not to be a highlight on the metal."""
    im = Image.open(photo).convert("L")
    g = np.asarray(im).astype(np.int16)
    w, h = im.size
    # background: near-white and connected to the border (highlights inside the object stay)
    bg_cand = ndimage.uniform_filter(g.astype(np.float32), 5) > 236
    lab, _ = ndimage.label(bg_cand)
    edge = set(np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])) - {0}
    bg = np.isin(lab, list(edge))
    fg = ndimage.binary_opening(~bg, iterations=2)
    lab, found = components(fg, fg.size * .01)
    keep = [k for size, _, k in found if keep_parts or k == max(found)[2]]
    fg = ndimage.binary_fill_holes(np.isin(lab, keep))
    if open_gaps:
        hl, _ = ndimage.label(bg_cand & fg)
        sizes = np.bincount(hl.ravel())
        fg &= ~np.isin(hl, np.flatnonzero(sizes > fg.size * .0015)[1:])
    ys, xs = np.where(fg)
    box = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    a = Image.fromarray((fg * 255).astype(np.uint8)).crop(box)
    out = Image.merge("LA", (im.crop(box), a))
    out.thumbnail((360, 360), Image.LANCZOS)
    OUT.mkdir(parents=True, exist_ok=True)
    out.save(OUT / f"obj-{slug}.png", optimize=True)
    print(f"obj-{slug}.png {out.size}")
    return box


if __name__ == "__main__":
    if sys.argv[1] == "shapes":
        shapes(sys.argv[2])
    else:
        obj(sys.argv[2], sys.argv[3], "--keep-parts" in sys.argv)
