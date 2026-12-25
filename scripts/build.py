"""Build the animated SVGs behind the profile README ("Teja, tokenized").

    python scripts/build.py            hero and project cards, wide and phone layouts (needs Pillow, run locally)
    node scripts/shots.cjs             re-take the project screenshots used as card art (needs Playwright)
    python scripts/build.py training   activity cards (stdlib only; needs GITHUB_TOKEN, run by the daily Action)
    python scripts/build.py training --cached   redraw the activity cards from assets/training.json, no network

Each asset is written as assets/<name>-dark.svg and assets/<name>-light.svg for <picture>.
Animations only use "from" keyframes, so the static style is the final frame and
prefers-reduced-motion just switches them off.
"""
import datetime as dt
import functools
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets"
USER = "GunaTeja777"

THEMES = {
    "light": dict(paper="#f2ede3", ink="#17140f", accent="#e84500", rule="#17140f",
                  chips=["#ffd6c2", "#c9e4ff", "#d9f5c8", "#f6d3f2", "#fff1b8", "#e5e0d6"],
                  ramp="@%#&8BWMhkbdpqwmZO0QLCJUYXzcvunxrjft/|()1{}[]?-_+~<>i!lI;:,^'. "),
    "dark": dict(paper="#12100d", ink="#ece5d6", accent="#ff6a2b", rule="#ece5d6",
                 chips=["#5a2e1f", "#1f3a55", "#2b4a22", "#4d2a49", "#544a1c", "#2f2b25"],
                 ramp=" .'^,:;Il!i><~+_-?][}{1)(|/tfjrxnuvczXYUJCLQ0OZmwqpdbkhMW8B&#%@"),
}
MONO = "ui-monospace,'SF Mono','Cascadia Code',Consolas,Menlo,monospace"
EASE = "cubic-bezier(.2,.8,.2,1)"

# Hand-drawn letters on a 60x100 grid, so the name never depends on the viewer's fonts.
LETTERS = {
    "K": ["M0 0V100", "M58 0L4 54", "M22 36L60 100"],
    "E": ["M60 0H0V100H60", "M0 50H46"],
    "D": ["M0 0V100H28C50 100 60 84 60 64V36C60 16 50 0 28 0Z"],
    "H": ["M0 0V100", "M60 0V100", "M0 50H60"],
    "A": ["M0 100L30 0L60 100", "M11 64H49"],
    "R": ["M0 100V0H36C52 0 60 11 60 25S52 50 36 50H0", "M30 50L60 100"],
}

BIO = ["AI", " &", " ML", " engineer", ".", " Computer", " vision", ",", " RAG", " &", " MCP", ".",
       " builds", " agents", " that", " ship", "."]


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def svg(w, h, title, desc, css, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'role="img" aria-labelledby="t d"><title id="t">{esc(title)}</title><desc id="d">{esc(desc)}</desc>'
            f'<style>text{{font-family:{MONO}}}{css}'
            f'@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}</style>{body}</svg>\n')


def paper_tab(w, h, fill, top=False, left=False, right=False, r=6):
    """A paper rectangle rounded only where asked: the hero's top corners, the links row's two bottom corners,
    so the two images meet with square edges and read as one card."""
    tl, tr = (r if top else 0), (r if top else 0)
    bl, br = (r if left else 0), (r if right else 0)
    return (f'<path d="M{tl} 0H{w - tr}a{tr} {tr} 0 0 1 {tr} {tr}V{h - br}a{br} {br} 0 0 1 -{br} {br}H{bl}'
            f'a{bl} {bl} 0 0 1 -{bl} -{bl}V{tl}a{tl} {tl} 0 0 1 {tl} -{tl}Z" fill="{fill}"/>')


def frame(t, w, h, left, right, m=48):
    return (f'<rect width="{w}" height="{h}" rx="6" fill="{t["paper"]}"/>'
            f'<text x="{m}" y="50" font-size="14" fill="{t["ink"]}" fill-opacity=".6">{esc(left)}</text>'
            f'<text x="{w - m}" y="50" text-anchor="end" font-size="14" fill="{t["ink"]}" fill-opacity=".6">{esc(right)}</text>'
            f'<line x1="{m}" y1="66" x2="{w - m}" y2="66" stroke="{t["rule"]}" stroke-opacity=".2"/>')


def token_id(tok):
    # decorative ids, stable per token
    return int(hashlib.md5(tok.encode()).hexdigest(), 16) % 50000


CROP = (135, 405, 645, 880)  # head, raised hand and upper body (Assests/me.png, excluding letterbox bars and door grooves)
def crop_rows(cols, cw=5, chh=8.2):
    """Rows that keep the crop's own proportions at this many columns."""
    return round(cols * cw * (CROP[3] - CROP[1]) / (CROP[2] - CROP[0]) / chh)


@functools.lru_cache(None)
def backdrop():
    """Mask of the wall/window backdrop (255 = backdrop) via border flood-fill."""
    from PIL import Image, ImageFilter
    im = Image.open(ROOT / "Assests" / "me.png").convert("RGB").crop(CROP)
    w, h = im.size
    px = im.filter(ImageFilter.BoxBlur(1)).load()

    def is_bg(r, g, b):
        bright = r > 205 and g > 195 and b > 180
        wood = r > 145 and (r - g) > 65 and abs(g - b) <= 6
        return bright or wood

    cand = [[is_bg(*px[x, y]) for x in range(w)] for y in range(h)]
    mask = Image.new("L", (w, h), 0)
    out = mask.load()
    todo = [(x, 0) for x in range(w)] + [(0, y) for y in range(h)] + [(w - 1, y) for y in range(h)]
    while todo:
        x, y = todo.pop()
        if 0 <= x < w and 0 <= y < h and cand[y][x] and not out[x, y]:
            out[x, y] = 255
            todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    return mask


def portrait(t, cols, rows):
    """Line-art & contour ascii portrait, spaces where the backdrop was."""
    import cv2
    import numpy as np
    x0, y0, x1, y1 = CROP
    img = cv2.imread(str(ROOT / "Assests" / "me.png"))[y0:y1, x0:x1]
    h, w = img.shape[:2]
    m = np.zeros((h, w), np.uint8)
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    cv2.grabCut(img, m, (30, 15, w - 50, h - 15), bgd, fgd, 5, cv2.GC_INIT_WITH_RECT)
    mask_fg = np.where((m == 2) | (m == 0), 0, 1).astype(np.uint8)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(
        cv2.cvtColor(cv2.bilateralFilter(img, 9, 55, 55), cv2.COLOR_BGR2GRAY))
    g = cv2.resize(gray, (cols, rows), interpolation=cv2.INTER_AREA).astype(np.float32)
    m_s = cv2.resize(mask_fg, (cols, rows), interpolation=cv2.INTER_NEAREST)
    gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    mag, ang = np.hypot(gx, gy), (np.degrees(np.arctan2(gy, gx)) + 180) % 180
    lo, hi = np.percentile(g[m_s > 0], [5, 95])
    lum = np.clip((g - lo) / max(1, hi - lo), 0, 1)
    edge_thr = np.percentile(mag[m_s > 0], 72)

    def char_for(r, c):
        if not m_s[r, c]:
            return " "
        if mag[r, c] > edge_thr:
            a = ang[r, c]
            return "|" if (a < 22.5 or a >= 157.5) else "/" if a < 67.5 else "-" if a < 112.5 else "\\"
        v = lum[r, c]
        return "#" if v < 0.20 else "%" if v < 0.32 else "+" if v < 0.44 else ":" if v < 0.60 else "."

    return ["".join(char_for(r, c) for c in range(cols)).rstrip() for r in range(rows)]


PORTRAIT_CSS = (
    # noise: three scrambled frames take turns until the scan line reaches their row
    ".nz{opacity:0;animation:nz .36s steps(1) infinite,gone .2s linear forwards}"
    "@keyframes nz{0%{opacity:1}33.3%{opacity:0}}@keyframes gone{to{opacity:0}}"
    # the real row lands as the line crosses it, lit in the accent colour for a moment. Keep these steps
    # visibly long: Chrome skips repainting an SVG <img> for a change that starts and ends between two frames
    ".row{animation:land .25s ease-out both,lit .8s ease-out both}"
    "@keyframes land{from{opacity:0}}@keyframes lit{from{fill:var(--accent)}}"
    ".scan{opacity:0}")


def portrait_svg(t, lines, px, py, cw, chh, fs, start, sweep, key=None):
    """Rows of noise that a scan line sweeps once, top to bottom, resolving each row into the face as it passes.

    The resting state is the finished face with no noise and no line, so reduced motion just shows the face.
    `key` keeps ids and keyframes apart when several of these share an SVG.
    """
    ink, accent, junk = t["ink"], t["accent"], "!<>[]{}/\\|=+*^?#_01ksxz"
    k = key or int(px)
    top, bottom = py - 6, py + 20 + (len(lines) - 1) * chh + 10  # line travel, past the first and last rows
    width = max(map(len, lines)) * cw
    seed, body = 7, []
    for r, row in enumerate(lines):
        if not row.strip():
            continue
        y = py + 20 + r * chh
        at = start + sweep * (y - fs * .35 - top) / (bottom - top)  # when the line crosses the row's middle
        tl = f'textLength="{len(row) * cw:.1f}" lengthAdjust="spacingAndGlyphs"'
        for f in range(3):
            noise = ""
            for ch in row:
                seed = (seed * 1103515245 + 12345) % 2 ** 31
                noise += " " if ch == " " else junk[(seed >> 8) % len(junk)]
            body.append(f'<text class="nz" x="{px}" y="{y:.1f}" font-size="{fs}" fill="{ink}" fill-opacity=".42" '
                        f'xml:space="preserve" {tl} style="animation-delay:{-.12 * f:.2f}s,{at:.2f}s">{esc(noise)}</text>')
        body.append(f'<text class="row" x="{px}" y="{y:.1f}" font-size="{fs}" fill="{ink}" xml:space="preserve" {tl} '
                    f'style="animation-delay:{at:.2f}s">{esc(row)}</text>')
    trail = f"trail{k}"
    body.append(f'<defs><linearGradient id="{trail}" x1="0" y1="1" x2="0" y2="0">'
                f'<stop offset="0" stop-color="{accent}" stop-opacity=".35"/><stop offset="1" stop-color="{accent}" stop-opacity="0"/></linearGradient>'
                f'<clipPath id="clip{k}"><rect x="{px - 8}" y="{py}" width="{width + 16:.0f}" height="{bottom - py:.0f}"/></clipPath></defs>'
                f'<g clip-path="url(#clip{k})"><g class="scan" style="animation:scan{k} {sweep}s linear {start}s both">'
                f'<rect x="{px - 8}" y="-44" width="{width + 16:.0f}" height="44" fill="url(#{trail})"/>'
                f'<rect x="{px - 8}" y="-1.5" width="{width + 16:.0f}" height="3" fill="{accent}"/></g></g>')
    css = (f"@keyframes scan{k}{{0%{{transform:translateY({top:.0f}px);opacity:1}}"
           f"90%{{opacity:1}}100%{{transform:translateY({bottom:.0f}px);opacity:0}}}}")
    return "".join(body), css


def portrait_loop_svg(t, lines, px, py, cw, chh, fs, delay, sweep, period, key):
    """portrait_svg's scan, repeating: every `period` seconds, `delay` into the cycle, a line sweeps down over `sweep`
    seconds and the noise above it becomes the picture. GitHub starts every image's animation at page load, so a
    one-time reveal below the fold is over before anyone scrolls to it; repeating it means it's seen.
    Done with two moving clip rects (picture above the line, noise below), so one keyframe set drives every row."""
    ink, accent, junk = t["ink"], t["accent"], "!<>[]{}/\\|=+*^?#_01ksxz"
    top, bottom = py - 6, py + 20 + (len(lines) - 1) * chh + 10
    H = bottom - top
    width = max(map(len, lines)) * cw
    seed, noise, real = 11, [], []
    for r, row in enumerate(lines):
        if not row.strip():
            continue
        y = py + 20 + r * chh
        tl = f'textLength="{len(row) * cw:.1f}" lengthAdjust="spacingAndGlyphs"'
        for f in range(3):
            nz = ""
            for ch in row:
                seed = (seed * 1103515245 + 12345) % 2 ** 31
                nz += " " if ch == " " else junk[(seed >> 8) % len(junk)]
            noise.append(f'<text class="nzl" x="{px}" y="{y:.1f}" font-size="{fs}" fill="{ink}" fill-opacity=".42" '
                         f'xml:space="preserve" {tl} style="animation-delay:{-.12 * f:.2f}s">{esc(nz)}</text>')
        real.append(f'<text x="{px}" y="{y:.1f}" font-size="{fs}" fill="{ink}" xml:space="preserve" {tl}>{esc(row)}</text>')
    d, e = 100 * delay / period, 100 * (delay + sweep) / period
    x0, w = px - 8, width + 16
    # the picture rests in place; .6s before its turn it scrambles into noise, then the line sweeps it back
    pre = 100 * .6 / period
    css = (f"@keyframes rv{key}{{0%,{max(0, d - pre - .05):.2f}%{{transform:translateY({H:.0f}px)}}"
           f"{max(.05, d - pre):.2f}%,{d:.2f}%{{transform:translateY(0)}}{e:.2f}%,100%{{transform:translateY({H:.0f}px)}}}}"
           f".rv{key}{{animation:rv{key} {period}s linear infinite}}"
           f"@keyframes sl{key}{{0%,{d:.2f}%{{transform:translateY({top:.0f}px);opacity:0}}{d + .2:.2f}%{{opacity:1}}"
           f"{e:.2f}%{{transform:translateY({bottom:.0f}px);opacity:1}}{e + 1.5:.2f}%,100%{{transform:translateY({bottom:.0f}px);opacity:0}}}}"
           f".sl{key}{{animation:sl{key} {period}s linear infinite}}")
    body = (f'<defs><clipPath id="pic{key}"><rect class="rv{key}" x="{x0}" y="{top - H:.1f}" width="{w:.0f}" height="{H:.0f}"/></clipPath>'
            f'<clipPath id="nzc{key}"><rect class="rv{key}" x="{x0}" y="{top:.1f}" width="{w:.0f}" height="{H:.0f}"/></clipPath>'
            f'<linearGradient id="tr{key}" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="{accent}" stop-opacity=".35"/>'
            f'<stop offset="1" stop-color="{accent}" stop-opacity="0"/></linearGradient>'
            f'<clipPath id="box{key}"><rect x="{x0}" y="{py}" width="{w:.0f}" height="{bottom - py:.0f}"/></clipPath></defs>'
            f'<g clip-path="url(#nzc{key})">{"".join(noise)}</g><g clip-path="url(#pic{key})">{"".join(real)}</g>'
            f'<g clip-path="url(#box{key})"><g class="sl{key}"><rect x="{x0}" y="-44" width="{w:.0f}" height="44" fill="url(#tr{key})"/>'
            f'<rect x="{x0}" y="-1.5" width="{w:.0f}" height="3" fill="{accent}"/></g></g>')
    return body, css


LOOP_CSS = ".nzl{animation:nz .36s steps(1) infinite}@keyframes nz{0%{opacity:1}33.3%{opacity:0}}"


HERO_CSS = (f".chip{{animation:chip .45s {EASE} both}}@keyframes chip{{from{{opacity:0;transform:translateY(14px)}}}}"
            ".ltr{stroke-dasharray:1;animation:draw 1s ease-out both}@keyframes draw{from{stroke-dashoffset:1}}"
            # the cut-paper TEJA: each letter drops in, a little late after the one before
            ".wm{animation:drop .6s cubic-bezier(.2,.9,.3,1.2) both}@keyframes drop{from{opacity:0;transform:translateY(-18px)}}"
            ".blink{animation:blink 1s steps(1) infinite}@keyframes blink{50%{opacity:0}}")


def name_and_bio(t, x0, y0, s, gap, right):
    """The cut-paper TEJA wordmark (traced from assets/cards/wordmark.json), the tokenize() prompt, then the bio
    as chips wrapping at `right`."""
    ink, body = t["ink"], []
    wm = json.loads((CARDS / "wordmark.json").read_text(encoding="utf-8"))
    k = (right - x0) / 1000
    body.append(f'<g transform="translate({x0} {y0}) scale({k:.4f})">')
    body += [f'<g class="wm" style="animation-delay:{i * .09:.2f}s"><path d="{d}" fill="{ink}" fill-rule="evenodd"/></g>'
             for i, d in enumerate(wm["letters"])]
    body.append('</g>')
    y = y0 + wm["h"] * k + 46
    body.append(f'<text x="{x0}" y="{y:.0f}" font-size="15" fill="{ink}">&gt; tokenize(<tspan fill="{t["accent"]}">"teja"</tspan>)'
                f'<tspan class="blink">▌</tspan></text>')
    x, y, delay = x0, y + 38, .9
    for k, tok in enumerate(BIO):
        w = max(len(tok), 2) * 9.4 + 14
        if x + w > right:
            x, y = x0, y + 40
        body.append(f'<g class="chip" style="animation-delay:{delay:.2f}s">'
                    f'<rect x="{x}" y="{y:.0f}" width="{w:.0f}" height="30" rx="5" fill="{t["chips"][k % 6]}"/>'
                    f'<text x="{x + 7}" y="{y + 20:.0f}" font-size="15" fill="{ink}" xml:space="preserve">{esc(tok)}</text></g>')
        x += w + 6
        delay += .12
    return "".join(body), y + 30


HERO_TITLE = "Teja, tokenized"
HERO_DESC = ("An ASCII portrait of Teja starts as scrambled characters; a scan line sweeps down once and each row "
             "resolves into his face as it passes. Beside it the name TEJA draws itself and his bio appears as "
             "tokenizer chips: " + "".join(BIO))


def portrait_image_svg(t, px, py, w, h, start=.5, sweep=2.4):
    """Embed Assests/portrait_ascii.png tinted to t['ink'] with a single orange scan-line sweep."""
    import base64
    import io
    from PIL import Image
    im = Image.open(ROOT / "Assests" / "portrait_ascii.png").convert("RGBA")
    r, g, b = (int(t["ink"][i:i + 2], 16) for i in (1, 3, 5))
    tinted = Image.new("RGBA", im.size, (r, g, b, 0))
    tinted.putalpha(im.getchannel("A"))
    buf = io.BytesIO()
    tinted.resize((round(w * 1.5), round(h * 1.5)), Image.LANCZOS).save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    accent = t["accent"]
    body = (f'<defs><linearGradient id="trimg" x1="0" y1="1" x2="0" y2="0">'
            f'<stop offset="0" stop-color="{accent}" stop-opacity=".35"/><stop offset="1" stop-color="{accent}" stop-opacity="0"/></linearGradient>'
            f'<clipPath id="clipimg"><rect x="{px}" y="{py}" width="{w}" height="{h}"/></clipPath></defs>'
            f'<g clip-path="url(#clipimg)">'
            f'<image href="data:image/png;base64,{b64}" x="{px}" y="{py}" width="{w}" height="{h}"/>'
            f'<g class="scan" style="animation:scanimg {sweep}s linear {start}s both">'
            f'<rect x="{px}" y="-44" width="{w}" height="44" fill="url(#trimg)"/>'
            f'<rect x="{px}" y="-1.5" width="{w}" height="3" fill="{accent}"/></g></g>')
    css = (f"@keyframes scanimg{{0%{{transform:translateY({py:.0f}px);opacity:1}}"
           f"90%{{opacity:1}}100%{{transform:translateY({py + h:.0f}px);opacity:0}}}}")
    return body, css


def hero(t):
    W, H = 1200, 560
    pw, ph = 500, round(500 * 578 / 706)
    py = round((H - ph) / 2)
    css = f":root{{--accent:{t['accent']}}}" + PORTRAIT_CSS + HERO_CSS
    face, scan_css = portrait_image_svg(t, 670, py, pw, ph, start=.5, sweep=2.4)
    _, end = name_and_bio(t, 48, 0, .92, 20, 630)
    top = H - (end + 44) - 26  # name, bio and the line under them sit low, so the links row continues right under them
    bio, end = name_and_bio(t, 48, top, .92, 20, 630)
    foot = (f'<text x="48" y="{end + 44:.0f}" font-size="14" letter-spacing="1" fill="{t["ink"]}" fill-opacity=".6">'
            f'AI &amp; ML ENGINEER · VIZAG, INDIA</text>')
    return svg(W, H, HERO_TITLE, HERO_DESC, css + scan_css,
               paper_tab(W, H, t["paper"], top=True) + face + bio + foot)


def hero_narrow(t):
    """Phone layout: portrait on top, then name and bio, at a width where the text stays readable on a phone."""
    W, m = 440, 24
    pw, ph = W - 2 * m, round((W - 2 * m) * 578 / 706)
    css = f":root{{--accent:{t['accent']}}}" + PORTRAIT_CSS + HERO_CSS
    face, scan_css = portrait_image_svg(t, m, 28, pw, ph, start=.5, sweep=2.2)
    bio, y = name_and_bio(t, m, 28 + ph + 24, .8, 14, W - m)
    H = round(y + 92)
    foot = "".join(f'<text x="{m}" y="{H - 58 + 22 * i}" font-size="13" letter-spacing="1" fill="{t["ink"]}" fill-opacity=".6">{s}</text>'
                   for i, s in enumerate(["AI &amp; ML ENGINEER", "VIZAG, INDIA"]))
    return svg(W, H, HERO_TITLE, HERO_DESC, css + scan_css,
               paper_tab(W, H, t["paper"], top=True) + face + bio + foot)


# ---------------------------------------------------------------- project cards (built with the hero)

# A set of collectible cards, one per project. Only facts the README already states publicly; private repos add nothing.
# Card art is a screenshot of each project's `shot` page, kept in assets/shots/<slug>.jpg (node scripts/shots.cjs); without one,
# the art window falls back to a generated pattern.
PROJECTS = [
    dict(slug="21st", shot="https://21st.dev/@teja", name="21st.dev catalog", url="https://21st.dev/@teja", link="21st.dev/@teja", kind="live",
         type="COMPONENT LIBRARY", rarity="LEGENDARY", pitch="118 free React components, published on 21st.dev.",
         tags=["React", "Tailwind", "shadcn/ui", "Three.js"], metric=("#1", "of 1,186 authors")),
    dict(slug="agentdesk", shot="https://github.com/teja/Agent-desk", name="Agent Desk", url="https://github.com/teja/Agent-desk",
         link="github.com/teja/Agent-desk", kind="repo", type="VOICE ASSISTANT", rarity="HOLO",
         pitch="Hold Ctrl+Alt, speak, let go: a voice-first AI assistant for Windows.", tags=["Rust", "Tauri", "whisper.cpp"]),
    dict(slug="chess", shot="https://llm-chess-agentic.vercel.app/", name="LLM Agentic Chess", url="https://llm-chess-agentic.vercel.app/", link="llm-chess-agentic.vercel.app",
         kind="live", type="AI ARENA", rarity="HOLO", pitch="LLMs play validated chess matches, rated by ELO.",
         tags=["LLM agents", "ELO", "chess"]),
    dict(slug="thesisflow", shot="https://thesisflow-ai.vercel.app/", name="ThesisFlow-AI", url="https://thesisflow-ai.vercel.app/", link="thesisflow-ai.vercel.app", kind="live",
         type="RESEARCH WORKSPACE", rarity="HOLO", pitch="Cited AI chat, literature discovery and team planning.",
         tags=["cited chat", "literature", "teams"]),
    dict(slug="portfolio", shot="https://teja.pages.dev", name="teja.pages.dev", url="https://teja.pages.dev", link="teja.pages.dev", kind="live",
         type="PORTFOLIO", rarity="HOLO", pitch="Work reel, case studies and a chatbot that answers as me.",
         tags=["case studies", "chatbot"]),
    dict(slug="quantumpdf", shot="https://quantum-pdf.vercel.app", name="QuantumPDF", url="https://github.com/teja/QuantumPDF_ChatApp_VectorDB",
         link="github.com/teja", kind="repo", type="RAG CHAT", rarity="HOLO",
         pitch="Chat with documents, with hybrid search and citations.", tags=["TypeScript", "RAG", "vector DB"],
         metric=("19+", "LLM providers")),
]
SHOTS = ROOT / "assets" / "shots"
FOIL = {"HOLO": ["#ff6a2b", "#ff5fa2", "#8a6bff", "#26c6ff", "#3ddc84", "#ffd23f", "#ff6a2b"],
        "LEGENDARY": ["#a8740b", "#ffd44d", "#fff4c2", "#e0a91b", "#8f5f00", "#ffd44d", "#a8740b"]}
CARDS_CSS = (f".card{{animation:deal .6s {EASE} both}}@keyframes deal{{from{{opacity:0;transform:translateY(18px)}}}}"
             # the holo sheen: one diagonal glint crosses each card, then rests a few seconds
             ".sheen{opacity:0;animation:sheen 7s ease-in-out infinite both}"
             "@keyframes sheen{0%{opacity:1;transform:translateX(-420px)}24%{opacity:1;transform:translateX(420px)}"
             "25%,100%{opacity:0;transform:translateX(420px)}}"
             ".dot{animation:pulse 2.4s ease-in-out infinite}@keyframes pulse{50%{opacity:.25}}")


def wrap(text, width):
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line]


def card_art(slug, w, h):
    """The screenshot as a data URI (an SVG shown through <img> may not fetch anything), or None."""
    f = SHOTS / f"{slug}.jpg"
    if not f.exists():
        return None
    import base64
    return "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode()


def pattern_art(t, slug, x, y, w, h, fs):
    """Fallback art: contour rings of characters, seeded by the slug."""
    seed = int(hashlib.md5(slug.encode()).hexdigest()[:6], 16)
    import math
    cw, ch = fs * .6, fs * 1.15
    cols, rows = int(w / cw), int(h / ch)
    cx, cy, k = cols * (.3 + (seed % 40) / 100), rows * (.35 + (seed % 30) / 100), .45 + (seed % 7) / 20
    ramp, out = " .:-=+*#", []
    for r in range(rows):
        row = "".join(ramp[int((math.sin(math.hypot((c - cx) * .55, r - cy) * k + seed % 5) + 1) / 2 * (len(ramp) - .01))]
                      for c in range(cols))
        out.append(f'<text x="{x}" y="{y + (r + 1) * ch:.1f}" font-size="{fs}" fill="{t["ink"]}" fill-opacity=".35" '
                   f'xml:space="preserve" textLength="{cols * cw:.1f}">{esc(row)}</text>')
    return "".join(out)


def barcode(slug, x, y, w, h, color):
    bits = bin(int(hashlib.md5(slug.encode()).hexdigest(), 16))[2:]
    out, cx, i = [], x, 0
    while cx < x + w - 3:
        bw = 1 + int(bits[i % len(bits)]) + int(bits[(i + 1) % len(bits)])
        if i % 2 == 0:
            out.append(f'<rect x="{cx:.1f}" y="{y}" width="{bw}" height="{h}" fill="{color}"/>')
        cx, i = cx + bw, i + 1
    return "".join(out)


def card(t, i, p, x, y, compact=False):
    """One card at (x, y). Full cards carry the effect text and type chips; compact cards (phones) drop them."""
    ink, paper, accent = t["ink"], t["paper"], t["accent"]
    W, H, pad = (190, 300, 12) if compact else (360, 520, 20)
    s = 13 if compact else 0  # unused by full cards
    uid = f"{p['slug']}{'c' if compact else ''}"
    gold = p["rarity"] == "LEGENDARY"
    o = [f'<g class="card" style="animation-delay:{.15 + i * .1:.2f}s">',
         f'<defs><linearGradient id="foil{uid}" x1="0" y1="0" x2="1" y2="1">'
         + "".join(f'<stop offset="{k / 6:.3f}" stop-color="{c}"/>' for k, c in enumerate(FOIL[p["rarity"]]))
         + f'</linearGradient><linearGradient id="glint{uid}" x1="0" y1="0" x2="1" y2="0">'
         f'<stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".55"/>'
         f'<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
         f'<clipPath id="cut{uid}"><rect x="{x}" y="{y}" width="{W}" height="{H}" rx="{10 if compact else 16}"/></clipPath>']
    ax, ay, aw, ah = (x + pad, y + (56 if compact else 88), W - 2 * pad, 104 if compact else 190)
    o.append(f'<clipPath id="art{uid}"><rect x="{ax}" y="{ay}" width="{aw}" height="{ah}" rx="5"/></clipPath></defs>')
    o.append(f'<rect x="{x}" y="{y}" width="{W}" height="{H}" rx="{10 if compact else 16}" fill="{paper}" '
             f'stroke="url(#foil{uid})" stroke-width="{4 if compact else 6}"/>')
    o.append(f'<rect x="{x + pad / 2 + 2}" y="{y + pad / 2 + 2}" width="{W - pad - 4}" height="{H - pad - 4}" rx="{6 if compact else 10}" '
             f'fill="none" stroke="{ink}" stroke-opacity=".14"/>')
    fs_meta = 10 if compact else 12
    o.append(f'<text x="{x + pad}" y="{y + (28 if compact else 42)}" font-size="{fs_meta}" fill="{ink}" fill-opacity=".6">'
             f'{"" if compact else "KDR "}{i + 1:02d}/{len(PROJECTS):02d}</text>')
    o.append(f'<text x="{x + W - pad}" y="{y + (28 if compact else 42)}" text-anchor="end" font-size="{fs_meta}" letter-spacing="1" '
             f'font-weight="700" fill="{"#b07a00" if gold and t is THEMES["light"] else "#ffd44d" if gold else ink}" '
             f'fill-opacity="{1 if gold else .55}">{"★ " if gold else ""}{p["rarity"]}</text>')
    o.append(f'<text x="{x + pad}" y="{y + (46 if compact else 74)}" font-size="{11 if compact else 20}" font-weight="700" '
             f'letter-spacing="{.5 if compact else 1}" fill="{ink}">{esc(p["type"])}</text>')
    # art window: screenshot (or pattern) with a faint holo wash
    art = card_art(p["slug"], aw, ah)
    o.append(f'<rect x="{ax}" y="{ay}" width="{aw}" height="{ah}" rx="5" fill="{ink}" fill-opacity=".06"/>')
    o.append(f'<g clip-path="url(#art{uid})">' + (
        f'<image href="{art}" x="{ax}" y="{ay}" width="{aw}" height="{ah}" preserveAspectRatio="xMidYMin slice"/>' if art
        else pattern_art(t, p["slug"], ax + 6, ay + 2, aw - 12, ah - 8, 8 if compact else 10))
        + f'<rect x="{ax}" y="{ay}" width="{aw}" height="{ah}" fill="url(#foil{uid})" fill-opacity=".12"/></g>')
    o.append(f'<rect x="{ax}" y="{ay}" width="{aw}" height="{ah}" rx="5" fill="none" stroke="{ink}" stroke-opacity=".35"/>')
    if p.get("metric"):  # the headline number sits on the art's top-right corner, like a card's power
        v, label = p["metric"]
        big, small = (20, 8) if compact else (34, 10)
        bw = max(len(v) * big * .62, len(label) * small * .62) + (12 if compact else 20)
        bh = (34 if compact else 58)
        bx, by = ax + aw - bw - (6 if compact else 10), ay + (6 if compact else 10)
        o.append(f'<rect x="{bx:.0f}" y="{by}" width="{bw:.0f}" height="{bh}" rx="5" fill="{paper}" stroke="url(#foil{uid})" stroke-width="2"/>'
                 f'<text x="{bx + bw / 2:.0f}" y="{by + big * .95:.0f}" text-anchor="middle" font-size="{big}" font-weight="700" fill="{accent}">{esc(v)}</text>'
                 f'<text x="{bx + bw / 2:.0f}" y="{by + bh - (5 if compact else 9)}" text-anchor="middle" font-size="{small}" letter-spacing=".5" '
                 f'fill="{ink}" fill-opacity=".7">{esc(label.upper())}</text>')
    # name plate
    py_ = ay + ah + (10 if compact else 14)
    ph = 28 if compact else 44
    o.append(f'<rect x="{ax}" y="{py_}" width="{aw}" height="{ph}" rx="5" fill="{ink}"/>'
             f'<text x="{ax + (8 if compact else 14)}" y="{py_ + (19 if compact else 29)}" font-size="{13 if compact else 21}" font-weight="700" '
             f'fill="{paper}">{esc(p["name"])}</text>')
    o.append(f'<circle class="dot" cx="{ax + aw - (10 if compact else 16)}" cy="{py_ + ph / 2}" r="{3 if compact else 4}" '
             f'fill="{accent if p["kind"] == "live" else paper}"/>')
    ly = py_ + ph + (16 if compact else 22)
    o.append(f'<text x="{ax}" y="{ly}" font-size="{9.5 if compact else 12}" fill="{ink}" fill-opacity=".65">{esc(p["link"])} ↗</text>')
    if not compact:  # effect text and type chips
        ey = ly + 12
        o.append(f'<rect x="{ax}" y="{ey}" width="{aw}" height="76" rx="5" fill="{ink}" fill-opacity=".05" stroke="{ink}" stroke-opacity=".12"/>')
        for k, line in enumerate(wrap(p["pitch"], 34)[:3]):
            o.append(f'<text x="{ax + 12}" y="{ey + 24 + k * 21}" font-size="15" fill="{ink}" fill-opacity=".85">{esc(line)}</text>')
        cx, cy = ax, ey + 88
        for k, tag in enumerate(p["tags"]):
            w = len(tag) * 7.3 + 14
            if cx + w > ax + aw:
                break
            o.append(f'<rect x="{cx:.0f}" y="{cy}" width="{w:.0f}" height="24" rx="4" fill="{t["chips"][(k + i) % 6]}"/>'
                     f'<text x="{cx + 7:.0f}" y="{cy + 16.5}" font-size="12" fill="{ink}">{esc(tag)}</text>')
            cx += w + 5
    fy = y + H - (14 if compact else 22)
    o.append(barcode(p["slug"], x + pad, fy - (10 if compact else 14), 44 if compact else 70, 10 if compact else 14, ink))
    o.append(f'<text x="{x + W - pad}" y="{fy}" text-anchor="end" font-size="{8 if compact else 10}" letter-spacing="1" fill="{ink}" '
             f'fill-opacity=".55">KDR-{i + 1:02d} · 2026</text>')
    o.append(f'<g clip-path="url(#cut{uid})"><rect class="sheen" x="{x + W / 2 - 60}" y="{y - 40}" width="120" height="{H + 80}" '
             f'fill="url(#glint{uid})" transform="rotate(18 {x + W / 2} {y + H / 2})" style="animation-delay:{1.6 + i * .35:.2f}s;'
             f'mix-blend-mode:{"overlay" if t is THEMES["light"] else "soft-light"}"/></g>')
    o.append("</g>")
    return "".join(o)


def cards(t, compact=False):
    W, m, cols, (cw, chh, gap) = (440, 24, 2, (190, 300, 12)) if compact else (1200, 36, 3, (360, 520, 24))
    rows = -(-len(PROJECTS) // cols)
    H = 72 + rows * chh + (rows - 1) * gap + 28
    body = [frame(t, W, H, "SET 01 · PROJECTS", f"{len(PROJECTS)} CARDS", m)]
    for i, p in enumerate(PROJECTS):
        body.append(card(t, i, p, m + (i % cols) * (cw + gap), 84 + (i // cols) * (chh + gap), compact))
    desc = " ".join(f'Card {i + 1}, {p["name"]} ({p["type"].lower()}): {p["pitch"]}' +
                    (f' {p["metric"][0]} {p["metric"][1]}.' if p.get("metric") else "") for i, p in enumerate(PROJECTS))
    return svg(W, H, "Projects, as a set of cards", desc, CARDS_CSS, "".join(body))


def write_projects():
    write("projects", cards)
    write("projects-narrow", lambda t: cards(t, compact=True))


# ---------------------------------------------------------------- sticker cards (die-cut, in the hero's style)

# Each card is a die-cut sticker: a silhouette ChatGPT drew (assets/cards/shapes.json, from scripts/cut_cards.py) cut from
# the hero's paper, outlined in ink, with an offset print in the accent behind it. Its art is an object ChatGPT
# photographed (assets/cards/obj-<slug>.png), turned into characters with the portrait's ramp and revealed by the same
# scan line. The name is tokenized into chips like the bio; the pip and the two coins carry the number and two facts.
CARDS = ROOT / "assets" / "cards"
STICKER = dict(
    # title tokens, the two caption lines, the gold coin (left) and the blue coin (right)
    **{"21st": dict(tokens=["21st", ".dev"], caption=["118 FREE REACT COMPONENTS", "PUBLISHED ON 21ST.DEV"],
                    coins=("#1", "LIVE"), kind="COMPONENT LIBRARY"),
       "agentdesk": dict(tokens=["Agent", " Desk"], caption=["HOLD CTRL+ALT, SPEAK, LET GO:", "A VOICE AI FOR WINDOWS"],
                         coins=("WIN", "REPO"), kind="VOICE ASSISTANT"),
       "thesisflow": dict(tokens=["Thesis", "Flow", "-AI"], caption=["CITED AI CHAT, LITERATURE", "DISCOVERY, TEAM PLANNING"],
                          coins=("CITE", "LIVE"), kind="RESEARCH WORKSPACE"),
       "quantumpdf": dict(tokens=["Quantum", "PDF"], caption=["CHAT WITH DOCUMENTS,", "HYBRID SEARCH, CITATIONS"],
                          coins=("19+", "REPO"), kind="RAG CHAT"),
       "chess": dict(tokens=["LLM", " Agentic", " Chess"], caption=["LLMS PLAY VALIDATED", "CHESS, RATED BY ELO"],
                     coins=("ELO", "LIVE"), kind="AI ARENA"),
       "portfolio": dict(tokens=["teja", ".pages", ".dev"], caption=["WORK REEL, CASE STUDIES,", "A CHATBOT THAT ANSWERS AS ME"],
                         coins=("BOT", "LIVE"), kind="PORTFOLIO")})
CW = 300  # a card's own width, in its own units; layouts scale it


@functools.lru_cache(None)
def shape(slug):
    return json.loads((CARDS / "shapes.json").read_text())[slug]


def ascii_object(t, slug, cols, rows, lift=1):
    """The object as rows of characters, blank where its background was (like portrait()).
    lift < 1 raises the shadows first, so chrome's black reflections don't read as holes."""
    from PIL import Image, ImageOps
    im = Image.open(CARDS / f"obj-{slug}.png").convert("LA").resize((cols, rows), Image.LANCZOS)
    gray, alpha = im.split()
    if lift != 1:
        gray = gray.point(lambda v: round(255 * (v / 255) ** lift))
    fg = alpha.point(lambda v: 255 if v > 110 else 0)
    gray = ImageOps.equalize(gray, mask=fg)
    ramp = t["ramp"].strip()
    return ["".join(ramp[min(len(ramp) - 1, int(gray.getpixel((c, r)) / 255 * len(ramp)))] if fg.getpixel((c, r)) else " "
                    for c in range(cols)) for r in range(rows)]


def sticker_layout(slug):
    """Positions in card units (CW wide). Kept in one place so the layout audit can read them."""
    s = shape(slug)
    k = CW / 1000
    H = s["h"] * k
    (px, py, pr), coins = [v * k for v in s["pip"]], [[v * k for v in c] for c in s["coins"]]
    # the lower block hangs from the coins' tops, so the captions always clear them
    floor = min(cy - r * .74 for cx, cy, r in coins) - 4
    cap = (floor - 12, floor)
    dots = cap[0] - 12
    chips = dots - 44
    return dict(H=H, k=k, pip=(px, py, pr), coins=coins, art=(py + pr + 10, chips - py - pr - 16), chips_y=chips,
                dots_y=dots, cap_y=cap)


def sticker(t, i, p, key):
    """One die-cut card at the origin, CW wide. Returns (svg, css)."""
    ink, accent = t["ink"], t["accent"]
    card_fill = "#fbf8f1" if t is THEMES["light"] else "#1c1915"
    d, L, info = shape(p["slug"])["d"], sticker_layout(p["slug"]), STICKER[p["slug"]]
    k, H = L["k"], L["H"]
    o = [f'<g transform="translate(7 8)"><path d="{d}" transform="scale({k})" fill="{accent}"/></g>',  # offset print
         f'<path d="{d}" transform="scale({k})" fill="{card_fill}" stroke="{ink}" stroke-width="{2.2 / k:.2f}" stroke-linejoin="round"/>']
    px, py, pr = L["pip"]
    o.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{pr * .7:.1f}" fill="{accent}"/>'
             f'<text x="{px:.1f}" y="{py + 4.5:.1f}" text-anchor="middle" font-size="13" font-weight="700" fill="{card_fill}">{i + 1:02d}</text>')
    # art: the object in characters, revealed by a scan line
    top, height = L["art"]
    cw_, chh, fs = 2.5, 4.1, 4.3
    rows = int(height / chh)
    if (CARDS / f"obj-{p['slug']}.png").exists():
        obj = __import__("PIL.Image", fromlist=["Image"]).open(CARDS / f"obj-{p['slug']}.png")
        cols = int(rows * chh * obj.width / obj.height / cw_)
        lines = ascii_object(t, p["slug"], cols, rows)
    else:  # art not generated yet: a faint oval of noise marks where it goes
        cols, seed, lines = 40, 3, []
        for r in range(rows):
            half = int(cols / 2 * (1 - ((r - rows / 2) / (rows / 2)) ** 2) ** .5)
            row = ""
            for c in range(cols):
                seed = (seed * 1103515245 + 12345) % 2 ** 31
                row += ".:-=+*"[(seed >> 8) % 6] if abs(c - cols / 2) < half else " "
            lines.append(row)
    art, css = portrait_loop_svg(t, lines, CW / 2 - cols * cw_ / 2, top - 20, cw_, chh, fs, delay=.8 + i * 2.4, sweep=2.8,
                                 period=16, key=key)  # the six cards take turns, one every 2.4s
    o.append(art)
    # title as tokens, centred
    widths = [max(len(tok), 2) * 9.1 + 14 for tok in info["tokens"]]
    x = CW / 2 - (sum(widths) + 5 * (len(widths) - 1)) / 2
    y = L["chips_y"]
    for n, (tok, w) in enumerate(zip(info["tokens"], widths)):
        o.append(f'<g class="chip" style="animation-delay:{1.4 + i * .15 + n * .12:.2f}s">'
                 f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="30" rx="5" fill="{t["chips"][(n + i) % 6]}"/>'
                 f'<text x="{x + 7:.1f}" y="{y + 21}" font-size="15" fill="{ink}" xml:space="preserve">{esc(tok)}</text></g>')
        x += w + 5
    o.append(f'<text x="{CW / 2}" y="{L["dots_y"]}" text-anchor="middle" font-size="12" letter-spacing="4" fill="{accent}">•••</text>')
    for n, line in enumerate(info["caption"]):
        o.append(f'<text x="{CW / 2}" y="{L["cap_y"][n]}" text-anchor="middle" font-size="8.6" letter-spacing="1.1" fill="{ink}" '
                 f'fill-opacity=".8">{esc(line)}</text>')
    # coins in the two bottom bumps: a fact on the accent, live/repo on a chip tint
    for n, ((cx, cy, r), label) in enumerate(zip(L["coins"], info["coins"])):
        fill, fg = (accent, card_fill) if n == 0 else (t["chips"][1], ink)
        size = 15 if len(label) <= 3 else 10.5
        o.append(f'<g class="coin" style="animation-delay:{1.9 + i * .15 + n * .1:.2f}s">'
                 f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r * .74:.1f}" fill="{fill}" stroke="{ink}" stroke-width="1.4"/>'
                 f'<text x="{cx:.1f}" y="{cy + size * .36:.1f}" text-anchor="middle" font-size="{size}" font-weight="700" '
                 f'letter-spacing="{.5 if size < 12 else 0}" fill="{fg}">{esc(label)}</text></g>')
    return "".join(o), css


STICKER_CSS = (f".card{{animation:deal .6s {EASE} both}}@keyframes deal{{from{{opacity:0;transform:translateY(18px)}}}}"
               f".coin{{animation:coin .4s {EASE} both}}@keyframes coin{{from{{opacity:0}}}}")


def sticker_set(t, compact=False):
    """All six cards: 3x2 on wide screens, 2 per row on phones."""
    W, m, cols, sc, gx = (440, 18, 2, .62, 16) if compact else (1200, 48, 3, 1.12, 36)
    cw = CW * sc
    x0 = (W - cols * cw - (cols - 1) * gx) / 2
    rows = -(-len(PROJECTS) // cols)
    rh = max(sticker_layout(p["slug"])["H"] for p in PROJECTS) * sc + (22 if compact else 40)
    H = round(24 + rows * rh)
    css = f":root{{--accent:{t['accent']}}}" + PORTRAIT_CSS + LOOP_CSS + HERO_CSS + STICKER_CSS
    body = [f'<rect width="{W}" height="{H}" rx="6" fill="{t["paper"]}"/>']
    for i, p in enumerate(PROJECTS):
        g, c = sticker(t, i, p, key=f"s{p['slug']}{'c' if compact else ''}")
        css += c
        x, y = x0 + (i % cols) * (cw + gx), 24 + (i // cols) * rh
        body.append(f'<g transform="translate({x:.1f} {y:.1f}) scale({sc})"><g class="card" style="animation-delay:{i * .1:.1f}s">{g}</g></g>')
    desc = " ".join(f'Card {i + 1}, {p["name"]}: {p["pitch"]}' for i, p in enumerate(PROJECTS))
    return svg(W, H, "Projects, as a set of die-cut cards", desc, css, "".join(body))


def sticker_preview(t, slug):
    """One card on the hero's paper, for review before the whole set is built."""
    i = next(n for n, p in enumerate(PROJECTS) if p["slug"] == slug)
    L = sticker_layout(slug)
    W, H = 420, round(L["H"] + 130)
    body, css = sticker(t, i, PROJECTS[i], key=f"s{slug}")
    css = f":root{{--accent:{t['accent']}}}" + PORTRAIT_CSS + LOOP_CSS + HERO_CSS + STICKER_CSS + css
    inner = f'<g transform="translate({(W - CW) / 2:.0f} 92)"><g class="card">{body}</g></g>'
    return svg(W, H, f"{PROJECTS[i]['name']} card", PROJECTS[i]["pitch"], css,
               frame(t, W, H, "SET 01 · PROJECTS", f"{i + 1:02d}/{len(PROJECTS):02d}", 24) + inner)


def sticker_single(t, slug):
    """One card on its own, so the README can wrap each in its own link. All six share one height so a row lines up."""
    i = next(n for n, p in enumerate(PROJECTS) if p["slug"] == slug)
    W, H = CW + 36, round(max(sticker_layout(p["slug"])["H"] for p in PROJECTS) + 30)
    body, css = sticker(t, i, PROJECTS[i], key=f"s{slug}")
    css = f":root{{--accent:{t['accent']}}}" + PORTRAIT_CSS + LOOP_CSS + HERO_CSS + STICKER_CSS + css
    y = (H - 8 - sticker_layout(slug)["H"]) / 2
    return svg(W, H, f"{PROJECTS[i]['name']}: open it", PROJECTS[i]["pitch"], css,
               f'<rect width="{W}" height="{H}" fill="{t["paper"]}"/>'
               f'<g transform="translate(14 {y:.1f})"><g class="card">{body}</g></g>')


# icons for the link badges: plain marks drawn in a 20px box, not other companies' logos
LINKS = [("gunateja", "gunateja.me", "https://gunateja.me", "globe"),
         ("github", "github", "https://github.com/GunaTeja777", "gh"),
         ("linkedin", "linkedin", "https://www.linkedin.com/in/guna-teja-sarvan-patnaik", "in"),
         ("twitter", "twitter", "https://twitter.com/gunateja10008", "X")]


def link_mark(t, icon, cx, cy, chip, k=1):
    ink = t["ink"]
    if icon == "globe":
        return (f'<circle cx="{cx}" cy="{cy}" r="{6.5 * k}" fill="none" stroke="{ink}" stroke-width="{1.4 * k}"/>'
                f'<ellipse cx="{cx}" cy="{cy}" rx="{2.8 * k}" ry="{6.5 * k}" fill="none" stroke="{ink}" stroke-width="{1.2 * k}"/>'
                f'<line x1="{cx - 6.5 * k}" y1="{cy}" x2="{cx + 6.5 * k}" y2="{cy}" stroke="{ink}" stroke-width="{1.2 * k}"/>')
    return (f'<rect x="{cx - 8 * k}" y="{cy - 8 * k}" width="{16 * k}" height="{16 * k}" rx="{3 * k}" fill="{ink}"/>'
            f'<text x="{cx}" y="{cy + (4 if len(icon) == 1 else 3) * k}" text-anchor="middle" '
            f'font-size="{(10 if len(icon) == 1 else 8.5) * k}" font-weight="700" fill="{chip}">{icon}</text>')


def link_cells():
    """Where each link sits in the 1200-wide row under the hero: chips left-aligned at the hero's 48px margin with the
    bio chips' 6px gap. Each link is its own image (GitHub lets an image link to one address), so the row is cut into
    cells at the middle of each gap; the last cell runs to the right edge. Returns (cell_x, cell_w, chip_w) per link."""
    x, chips = 48, []
    for _, label, _, _ in LINKS:
        w = 26 + len(label) * 9.4 + 12
        chips.append((x, w))
        x += w + 6
    cuts = [0] + [cx + w + 3 for cx, w in chips[:-1]] + [1200]
    return [(cuts[i], cuts[i + 1] - cuts[i], chips[i][1], chips[i][0] - cuts[i]) for i in range(len(chips))]


def link_widths():
    """The README width attribute for each cell, in %, summing to just under 100 so the row never wraps."""
    pct = [round(w / 12, 2) for _, w, _, _ in link_cells()]
    pct[-1] = round(100 - sum(pct[:-1]) - .05, 2)
    return pct


def link_badge(t, n, label, icon, narrow=False):
    """One cell of the row of links that closes the hero: paper, with a chip drawn like the hero's bio chips.
    Phones see the same cells at a third of the size, so there each shows only its mark, a little larger."""
    ink, chip, last = t["ink"], t["chips"][n % 6], len(LINKS) - 1
    _, W, cw, x = link_cells()[n]
    if narrow:
        # icons pack together, 24 apart: right-aligned in the first cells, left-aligned in the last (wide) one
        H, size = 120, 96
        ix = 12 if n == last else W - size - 12
        body = (f'<rect x="{ix:.1f}" y="10" width="{size}" height="{size}" rx="16" fill="{chip}"/>'
                + link_mark(t, icon, ix + size / 2, 10 + size / 2, chip, k=3.8))
    else:
        H = 50
        body = (f'<rect x="{x:.1f}" y="0" width="{cw:.1f}" height="30" rx="5" fill="{chip}"/>'
                + link_mark(t, icon, x + 14, 15, chip)
                + f'<text x="{x + 27:.1f}" y="20" font-size="15" fill="{ink}">{esc(label)}</text>')
    return svg(round(W, 1), H, label, f"Link: {label}", "", paper_tab(round(W, 1), H, t["paper"], left=n == 0, right=n == last) + body)


# ---------------------------------------------------------------- training log (daily Action)

def api(url, token, data=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data else None,
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                          "User-Agent": USER})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            # the Actions token hits the search rate limit quickly; wait it out instead of failing the run
            if e.code not in (403, 429) or attempt == 5:
                raise
            reset = e.headers.get("X-RateLimit-Reset")
            wait = int(e.headers.get("Retry-After") or (int(reset) - time.time() + 2 if reset else 60))
            time.sleep(min(max(wait, 5), 120))


def fetch_contributions():
    """GitHub's own contribution calendar, the one on the profile: {date: (count, level 0-4)}. Public page, no token."""
    import re
    req = urllib.request.Request(f"https://github.com/users/{USER}/contributions", headers={"User-Agent": USER})
    with urllib.request.urlopen(req, timeout=60) as r:
        html = r.read().decode("utf-8")
    cells = re.findall(r'data-date="([\d-]+)" id="(contribution-day-component-[\d-]+)" data-level="(\d)"', html)
    tips = dict(re.findall(r'for="(contribution-day-component-[\d-]+)"[^>]*>([^<]*)</tool-tip>', html))
    if len(cells) < 360:
        raise SystemExit(f"contribution calendar changed shape: {len(cells)} days found")
    out = {}
    for day, cid, level in cells:
        n = re.match(r"(\d[\d,]*) contribution", tips.get(cid, ""))
        out[day] = (int(n.group(1).replace(",", "")) if n else 0, int(level))
    return out


def fetch_training(token, today):
    cal = fetch_contributions()
    stars = total = 0
    after = "null"
    while True:  # every public repo the account owns, 100 at a time
        repos = api("https://api.github.com/graphql", token, {"query": f"""{{user(login:"{USER}"){{repositories(
            ownerAffiliations:OWNER,privacy:PUBLIC,first:100,after:{after})
            {{totalCount pageInfo{{hasNextPage endCursor}} nodes{{stargazerCount}}}}}}}}"""})["data"]["user"]["repositories"]
        total = repos["totalCount"]
        stars += sum(n["stargazerCount"] for n in repos["nodes"])
        if not repos["pageInfo"]["hasNextPage"]:
            break
        after = json.dumps(repos["pageInfo"]["endCursor"])
    today = max(dt.date.fromisoformat(d) for d in cal)  # the calendar's own "today" (UTC on GitHub's side)
    return {"counts": {d: n for d, (n, _) in sorted(cal.items()) if n}, "levels": {d: lv for d, (_, lv) in sorted(cal.items())},
            "repos": total, "stars": stars, "today": today.isoformat(), **fetch_trophies(token)}


def fetch_trophies(token):
    """The shelf's numbers: all-time commits (summed year by year), pull requests, followers and the year joined."""
    gql = lambda q: api("https://api.github.com/graphql", token, {"query": "{user(login:\"%s\"){%s}}" % (USER, q)})["data"]["user"]
    u = gql("createdAt followers{totalCount} pullRequests{totalCount} contributionsCollection{contributionYears}")
    years = u["contributionsCollection"]["contributionYears"]
    per = gql(" ".join(f'y{y}:contributionsCollection(from:"{y}-01-01T00:00:00Z",to:"{y}-12-31T23:59:59Z")'
                       f'{{totalCommitContributions restrictedContributionsCount}}' for y in years))
    commits = sum(v["totalCommitContributions"] for v in per.values())
    return {"commits": commits, "prs": u["pullRequests"]["totalCount"], "followers": u["followers"]["totalCount"],
            "joined": u["createdAt"][:10]}


def streaks(counts, today):
    cur = 0
    d = today if counts.get(today) else today - dt.timedelta(days=1)  # today may still be empty
    while counts.get(d):
        cur, d = cur + 1, d - dt.timedelta(days=1)
    best = run = 0
    for i in range(365, -1, -1):
        run = run + 1 if counts.get(today - dt.timedelta(days=i)) else 0
        best = max(best, run)
    return cur, best


# GitHub's own five levels (0 = none, 4 = busiest quarter of active days), drawn as shade blocks that fill up.
# The commit thresholds are only the fallback for data saved before levels were kept.
GLYPHS = [(0, "·", .3), (1, "░", .3), (3, "▒", .52), (6, "▓", .76), (10, "█", 1)]  # (fallback min count, glyph, opacity)


def cell(t, x, y, level, w=10.5, h=17):
    """One day: a faint dot for none, otherwise a solid block whose strength is GitHub's level."""
    _, _, o = GLYPHS[level]
    if level == 0:
        return f'<rect x="{x + w / 2 - 1.5:.1f}" y="{y + h / 2 - 1.5:.1f}" width="3" height="3" rx="1.5" fill="{t["ink"]}" fill-opacity="{o}"/>'
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w}" height="{h}" rx="2" fill="{t["accent"]}" fill-opacity="{o}"/>'


def summarize(data):
    """Everything the activity cards draw: one glyph level per day for 53 weeks, plus the totals."""
    today = dt.date.fromisoformat(data["today"])
    counts = {dt.date.fromisoformat(k): v for k, v in data["counts"].items()}
    first = today - dt.timedelta(days=today.isoweekday() % 7 + 52 * 7)  # Sunday, 53 columns ago
    days = [first + dt.timedelta(days=i) for i in range((today - first).days + 1)]
    cur, best = streaks(counts, today)
    return {"today": today.isoformat(), "first": first.isoformat(),
            "levels": "".join(str(data["levels"].get(d.isoformat(), 0)) if "levels" in data else
                              str(max(i for i, (lo, _, _) in enumerate(GLYPHS) if counts.get(d, 0) >= lo)) for d in days),
            "year": sum(n for d, n in counts.items() if first <= d <= today), "cur": cur, "best": best,
            "active": sum(1 for d, n in counts.items() if first <= d <= today and n),
            "stars": data["stars"], "repos": data["repos"],
            **{k: data[k] for k in ("commits", "prs", "followers", "joined") if k in data}}


def training(t, s, narrow=False):
    """The year as a grid of characters. Wide: 53 weeks with the totals beside it. Narrow (phones): the last 26 weeks, totals below."""
    today, first = dt.date.fromisoformat(s["today"]), dt.date.fromisoformat(s["first"])
    W, m, weeks, H = (440, 24, 26, 440) if narrow else (1200, 48, 53, 260)
    cw, ch, gx, gy = 14.6, 22, m, 64
    skip = 53 - weeks  # narrow drops the oldest columns
    # the year fills in once, a week at a time from the oldest; no looping highlight over the grid
    css = ".c{animation:fill .5s ease-out both}@keyframes fill{from{opacity:0;transform:translateY(6px)}}"
    body = [f'<rect width="{W}" height="{H}" rx="6" fill="{t["paper"]}"/>']
    for col in range(weeks):
        cells = []
        for row in range(7):
            i = (col + skip) * 7 + row
            if i >= len(s["levels"]):
                break
            cells.append(cell(t, gx + col * cw, gy - 14 + row * ch, int(s["levels"][i])))
        start = first + dt.timedelta(days=(col + skip) * 7)
        if start.day <= 7:
            cells.append(f'<text x="{gx + col * cw:.1f}" y="{gy - 26}" font-size="12" fill="{t["ink"]}" fill-opacity=".5">{start.strftime("%b").upper()}</text>')
        body.append(f'<g class="c" style="animation-delay:{.2 + col * .04:.2f}s">{"".join(cells)}</g>')
    cur, best = s["cur"], s["best"]
    stats = [(f"{s['year']:,}", "contributions"), (f"{s.get('active', 0)}", "active days"),
             (f"{cur} day{'s' * (cur != 1)}", "current streak"), (f"{best} day{'s' * (best != 1)}", "longest streak")]
    for k, (v, label) in enumerate(stats):
        # 26px keeps "168 days" (~125px wide in mono) clear of the next column even at 3-digit streaks
        x, y = (m + (k % 2) * 200, 296 + (k // 2) * 76) if narrow else (868 + (k % 2) * 150, 74 + (k // 2) * 82)
        body += [f'<text x="{x}" y="{y}" font-size="26" font-weight="700" fill="{t["accent"] if k == 0 else t["ink"]}">{v}</text>',
                 f'<text x="{x}" y="{y + 22}" font-size="12" letter-spacing="1" fill="{t["ink"]}" fill-opacity=".6">{label.upper()}</text>']
    # the key draws each level in the grid's own glyph, size and colour, so it reads like GitHub's "less ... more"
    ky = gy + 7 * ch + 22
    key = [f'<text x="{gx}" y="{ky}" font-size="13" letter-spacing="1" fill="{t["ink"]}" fill-opacity=".6">LESS</text>']
    for j in range(len(GLYPHS)):
        key.append(cell(t, gx + 50 + j * cw, ky - 13, j, h=15))
    key.append(f'<text x="{gx + 58 + 5 * cw:.1f}" y="{ky}" font-size="13" letter-spacing="1" fill="{t["ink"]}" fill-opacity=".6">MORE</text>')
    body += key
    rx, ry, anchor = (m, H - 14, "start") if narrow else (W - m, ky, "end")  # phones: under the stats, clear of the key
    body.append(f'<text x="{rx}" y="{ry}" text-anchor="{anchor}" font-size="13" letter-spacing="1" fill="{t["ink"]}" fill-opacity=".6">'
                f'{s["repos"]} PUBLIC REPOS · {s["stars"]} STARS</text>')
    span = "6 months" if narrow else "12 months"
    return svg(W, H, "Activity", f"GitHub contributions over the last {span} drawn as a grid of shade blocks: {s['year']:,} contributions "
               f"in 12 months on {s.get('active', 0)} days, current streak {cur} day{'s' * (cur != 1)}, longest streak {best} day{'s' * (best != 1)}, "
               f"{s['repos']} public repos, {s['stars']} stars.",
               css, "".join(body))


# ---------------------------------------------------------------- trophies
# (key, label, thresholds for S / A / B / C, the title each rank earns). Each rank has its own chrome trophy, photographed
# by ChatGPT like the cards' art (assets/cards/obj-rank-<s|a|b|c>.png): S a starred championship cup in a full wreath,
# A a two-handled cup in laurels, B a plain cup, C a medal. ranks.json says where each one's round medallion is.
TROPHIES = [("commits", "COMMITS", (2000, 1000, 300, 50), ("Ultra Committer", "Hyper Committer", "High Committer", "Committer")),
            ("prs", "PULL REQUESTS", (500, 200, 50, 5), ("Ultra Puller", "Hyper Puller", "High Puller", "Puller")),
            ("repos", "PUBLIC REPOS", (100, 50, 20, 5), ("Hyper Repo Creator", "High Repo Creator", "Repo Creator", "First Repo")),
            ("stars", "STARS", (200, 50, 10, 1), ("Super Stargazer", "High Stargazer", "Stargazer", "First Star")),
            ("followers", "FOLLOWERS", (200, 50, 10, 1), ("Super Celebrity", "Famous User", "Known User", "First Friend")),
            ("years", "YEARS ON GITHUB", (10, 5, 2, 1), ("Ancient User", "Village Elder", "Regular", "Newcomer"))]


def trophy_values(s):
    today, joined = dt.date.fromisoformat(s["today"]), dt.date.fromisoformat(s["joined"])
    years = today.year - joined.year - ((today.month, today.day) < (joined.month, joined.day))
    return {**s, "years": years}


def trophies(t, s, narrow=False, shelf=False):
    """Six trophies, each on a cut-paper tile like the project cards (ink outline, accent offset print): a laurel-wreathed
    cup in the portrait's characters with its rank on the bowl, then the number, the title it earns and what it counts."""
    ink, accent, paper = t["ink"], t["accent"], t["paper"]
    card_fill = "#fbf8f1" if t is THEMES["light"] else "#1c1915"
    v = trophy_values(s)
    cols = 2 if narrow else (6 if shelf else 3)
    W, tw, m = (600, 272, 18) if narrow else ((1200, 176, 24) if shelf else (1200, 352, 36))
    gap = (W - 2 * m - 8 - cols * tw) / (cols - 1)
    cw_, chh, fs, art_h = (2.4, 3.8, 4, 200) if narrow else ((1.9, 3.0, 3.2, 170) if shelf else (2.6, 4.1, 4.3, 236))
    z = .82 if shelf else 1  # the shelf's type is a size down
    th, rowgap = art_h + (90 if shelf else 106), 30
    nrows = -(-len(TROPHIES) // cols)
    H = round(24 + nrows * th + (nrows - 1) * rowgap + 34)
    from PIL import Image
    spots = json.loads((CARDS / "ranks.json").read_text())

    def art_for(r):  # each rank its own trophy, fitted into the same box and standing on the same line
        im = Image.open(CARDS / f"obj-rank-{r}.png")
        rows = int(art_h / chh)
        cols = int(rows * chh * im.width / im.height / cw_)
        if cols * cw_ > tw - (8 if shelf else 40):
            cols = int((tw - (8 if shelf else 40)) / cw_)
            rows = round(cols * cw_ * im.height / im.width / chh)
        return rows, cols, ascii_object(t, f"rank-{r}", cols, rows, lift=.5)
    arts = {r: art_for(r) for r in "sabc"}
    body, css = [f'<rect width="{W}" height="{H}" rx="6" fill="{paper}"/>'], []
    for i, (key, label, cuts, titles) in enumerate(TROPHIES):
        n = v[key]
        r = next((k for k, c in enumerate(cuts) if n >= c), None)
        rank, title = ("SABC"[r], titles[r]) if r is not None else ("C", "Not yet")
        rows, ccols, lines = arts[rank.lower()]
        spot = spots[rank.lower()]
        col, row = i % cols, i // cols
        x, y = m + col * (tw + gap), 24 + row * (th + rowgap)
        cx = x + tw / 2
        base = y + 14 + art_h  # every trophy stands on this line
        py = base - 20 - (rows - 1) * chh
        art, c = portrait_loop_svg(t, lines, cx - ccols * cw_ / 2, py, cw_, chh, fs, delay=.6 + i * 2.2, sweep=2.6,
                                   period=15, key=f"t{i}")
        css.append(c)
        top = py + 20 - fs * .75
        mx, bowl = cx - ccols * cw_ / 2 + spot["fx"] * ccols * cw_, top + spot["fy"] * rows * chh  # its round medallion
        cr = max(16, min(22, spot["fr"] * ccols * cw_))
        body.append(
            f'<g class="tro" style="animation-delay:{.15 + i * .1:.2f}s">'
            + ("" if shelf else
               f'<rect x="{x + 7:.1f}" y="{y + 8}" width="{tw}" height="{th}" rx="14" fill="{accent}"/>'
               f'<rect x="{x:.1f}" y="{y}" width="{tw}" height="{th}" rx="14" fill="{card_fill}" stroke="{ink}" stroke-width="2.2"/>') +
            f'{art}'
            f'<g class="coin" style="animation-delay:{1.5 + i * .15:.2f}s">'
            f'<circle cx="{mx:.1f}" cy="{bowl:.1f}" r="{cr:.1f}" fill="{accent if rank == "S" else card_fill}" stroke="{accent if rank != "S" else ink}" stroke-width="2"/>'
            f'<text x="{mx:.1f}" y="{bowl + cr * .36:.1f}" text-anchor="middle" font-size="{cr:.1f}" font-weight="700" fill="{card_fill if rank == "S" else accent}">{rank}</text></g>'
            f'<text x="{cx:.1f}" y="{base + 40 * z:.1f}" text-anchor="middle" font-size="{30 * z:.1f}" font-weight="700" fill="{accent}">{n:,}</text>'
            f'<text x="{cx:.1f}" y="{base + 64 * z:.1f}" text-anchor="middle" font-size="{15 * z:.1f}" font-weight="700" fill="{ink}">{esc(title)}</text>'
            f'<text x="{cx:.1f}" y="{base + 84 * z:.1f}" text-anchor="middle" font-size="{max(9.5, 11 * z):.1f}" letter-spacing="1.4" fill="{ink}" fill-opacity=".62">{label}</text></g>')
    if shelf:  # one shelf they all stand on
        sy = 24 + 14 + art_h + 3
        body.append(f'<line x1="{m}" y1="{sy}" x2="{W - m}" y2="{sy}" stroke="{ink}" stroke-opacity=".3" stroke-width="1.4"/>')
    desc = "Trophies: " + ", ".join(f"{v[k]:,} {l.lower()}" for k, l, _, _ in TROPHIES) + "."
    css = (f".tro{{animation:deal .6s {EASE} both}}@keyframes deal{{from{{opacity:0;transform:translateY(14px)}}}}"
           f".coin{{animation:coin .4s {EASE} both}}@keyframes coin{{from{{opacity:0}}}}" + LOOP_CSS + "".join(css))
    return svg(W, H, "Trophies", desc, css, "".join(body))


# ---------------------------------------------------------------- one frame around the whole profile

def framed(t, src, sheet, top=False, bottom=False, left=False, right=False, cell=None):
    """Draw this image's share of one frame that runs around the whole README. GitHub shows the profile as separate
    images, so each carries the edges that pass through it: the hero the top, every row the sides, the activity panel
    the bottom, and the orange offset print (like the project cards) on the right and below. Sizes scale with the row
    (sheet = the row's full width), so every row, at 100% of the column, draws the frame at the same weight.
    cell = (w, h): lay the image centred on paper of that size instead (the project cards)."""
    u = sheet / 1200
    R, O, sw = 10 * u, 8 * u, 2.4 * u
    w, h = map(float, re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', src).group(1, 2))
    inner = re.sub(r"^<svg ", f'<svg x="{(cell[0] - w) / 2 if cell else 0:.1f}" y="{(cell[1] - h) / 2 if cell else 0:.1f}" ', src.strip())
    if cell:
        w, h = cell
    tl, tr, br, bl = top and left, top and right, bottom and right, bottom and left
    W, H = w + (O if right else 0), h + (O if bottom else 0)
    i = sw / 2
    x0, y0, x1, y1 = i, i, w - i, h - i
    d = []
    if top:
        d.append(f"M{x0 + R * tl:.1f} {y0:.1f}H{x1 - R * tr:.1f}" + (f"a{R:.1f} {R:.1f} 0 0 1 {R:.1f} {R:.1f}" if tr else ""))
    if right:
        d.append(f"M{x1:.1f} {y0 + R if tr else 0:.1f}V{y1 - R if br else h:.1f}" + (f"a{R:.1f} {R:.1f} 0 0 1 -{R:.1f} {R:.1f}" if br else ""))
    if bottom:
        d.append(f"M{x1 - R * br:.1f} {y1:.1f}H{x0 + R * bl:.1f}" + (f"a{R:.1f} {R:.1f} 0 0 1 -{R:.1f} -{R:.1f}" if bl else ""))
    if left:
        d.append(f"M{x0:.1f} {y1 - R if bl else h:.1f}V{y0 + R if tl else 0:.1f}" + (f"a{R:.1f} {R:.1f} 0 0 1 {R:.1f} -{R:.1f}" if tl else ""))
    # the print: the sheet shifted by (O, O), running on past the edges this image doesn't close
    px0, py0 = (O if left else -40 * u), (O if top else -40 * u)
    px1, py1 = (w + O if right else w + 40 * u), (h + O if bottom else h + 40 * u)
    paper = (f'<path d="M{R * tl:.1f} 0H{w - R * tr:.1f}' + (f'a{R:.1f} {R:.1f} 0 0 1 {R:.1f} {R:.1f}' if tr else '')
             + f'V{h - R * br:.1f}' + (f'a{R:.1f} {R:.1f} 0 0 1 -{R:.1f} {R:.1f}' if br else '')
             + f'H{R * bl:.1f}' + (f'a{R:.1f} {R:.1f} 0 0 1 -{R:.1f} -{R:.1f}' if bl else '')
             + f'V{R * tl:.1f}' + (f'a{R:.1f} {R:.1f} 0 0 1 {R:.1f} -{R:.1f}' if tl else '') + f'Z" fill="{t["paper"]}"/>')
    print_ = (f'<clipPath id="fc"><rect width="{W:.1f}" height="{H:.1f}"/></clipPath>'
              f'<rect clip-path="url(#fc)" x="{px0:.1f}" y="{py0:.1f}" width="{px1 - px0:.1f}" height="{py1 - py0:.1f}" '
              f'rx="{R:.1f}" fill="{t["accent"]}"/>') if (right or bottom) else ""
    edge = f'<path d="{"".join(d)}" fill="none" stroke="{t["ink"]}" stroke-width="{sw:.2f}" stroke-linecap="square"/>' if d else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.1f} {H:.1f}" width="{W:.1f}" height="{H:.1f}">'
            f'{print_}{paper}{inner}{edge}</svg>\n')


CARD_CELL = (400, 443)  # a project card (336 x 419) on its third of the sheet


def row_widths(ws, sheet=1200):
    """README width % for the images of one row, so the row, offset included, fills the column without wrapping."""
    total = sheet * 1208 / 1200
    return [round(100 * w / total - .01, 2) for w in ws]


def write(name, fn, *args):
    OUT.mkdir(exist_ok=True)
    for theme, t in THEMES.items():
        (OUT / f"{name}-{theme}.svg").write_text(fn(t, *args), encoding="utf-8")


def write_readme_parts():
    """The README is dark only: one image per project card and per link badge, each wrapped in its own link."""
    t = THEMES["dark"]
    for sub in ("projects", "links"):
        (OUT / sub).mkdir(parents=True, exist_ok=True)
    for p in PROJECTS:
        c = [q["slug"] for q in PROJECTS].index(p["slug"]) % 3
        (OUT / "projects" / f"{p['slug']}.svg").write_text(
            framed(t, sticker_single(t, p["slug"]), 1200, left=c == 0, right=c == 2, cell=CARD_CELL), encoding="utf-8")
    last = len(LINKS) - 1
    for n, (key, label, _, icon) in enumerate(LINKS):
        for suffix, narrow in (("", False), ("-narrow", True)):
            (OUT / "links" / f"{key}{suffix}.svg").write_text(
                framed(t, link_badge(t, n, label, icon, narrow), 1200, left=n == 0, right=n == last), encoding="utf-8")


def write_training(s):
    # activity closes the frame; the trophies only carry its sides
    write("training-teja", lambda t, s: framed(t, training(t, s), 1200, bottom=True, left=True, right=True), s)
    write("training-teja-narrow", lambda t, s: framed(t, training(t, s, narrow=True), 440, bottom=True, left=True, right=True), s)
    if "joined" in s:
        # one shelf, smaller than the project cards
        write("trophies-teja", lambda t, s: framed(t, trophies(t, s, shelf=True), 1200, left=True, right=True), s)
        write("trophies-teja-narrow", lambda t, s: framed(t, trophies(t, s, narrow=True), 600, left=True, right=True), s)
    (OUT / "training.json").write_text(json.dumps(s, indent=1) + "\n", encoding="utf-8")  # lets the cards be redrawn offline


if __name__ == "__main__":
    if sys.argv[1:] == ["training"]:
        write_training(summarize(fetch_training(os.environ["GITHUB_TOKEN"], dt.datetime.now(dt.timezone.utc).date())))
    elif sys.argv[1:] == ["shots"]:  # for scripts/shots.cjs
        print(json.dumps({p["slug"]: p["shot"] for p in PROJECTS}))
        sys.exit()
    elif sys.argv[1:2] == ["card"]:  # preview one sticker card: output/card-<slug>-<theme>.svg
        for theme, t in THEMES.items():
            (ROOT / "output" / f"card-{sys.argv[2]}-{theme}.svg").write_text(sticker_preview(t, sys.argv[2]), encoding="utf-8")
    elif sys.argv[1:] == ["parts"]:  # README pieces for the mock-up: output/parts/{card,link}-*-dark.svg
        (ROOT / "output" / "parts").mkdir(exist_ok=True)
        t = THEMES["dark"]
        for p in PROJECTS:
            (ROOT / "output" / "parts" / f"card-{p['slug']}-dark.svg").write_text(sticker_single(t, p["slug"]), encoding="utf-8")
        for n, (key, label, _, icon) in enumerate(LINKS):
            (ROOT / "output" / "parts" / f"link-{key}-dark.svg").write_text(link_badge(t, n, label, icon), encoding="utf-8")
    elif sys.argv[1:] == ["set"]:  # preview the sticker set: output/set-<theme>.svg, output/set-narrow-<theme>.svg
        for theme, t in THEMES.items():
            (ROOT / "output" / f"set-{theme}.svg").write_text(sticker_set(t), encoding="utf-8")
            (ROOT / "output" / f"set-narrow-{theme}.svg").write_text(sticker_set(t, True), encoding="utf-8")
    elif sys.argv[1:] == ["training", "--cached"]:
        write_training(json.loads((OUT / "training.json").read_text(encoding="utf-8")))
    else:
        write("hero-teja", lambda t: framed(t, hero(t), 1200, top=True, left=True, right=True))
        write("hero-teja-narrow", lambda t: framed(t, hero_narrow(t), 440, top=True, left=True, right=True))
        write_readme_parts()
    print("done")
