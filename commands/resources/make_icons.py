"""Draws the toolbar icons (needs Pillow): python3 commands/resources/make_icons.py

One family: the motif says what it is about, the badge at the lower right says what happens to it.
Motifs: 3D printer (printing), eye (what is visible), part on the bed (print orientation).
Badges: blue arrow = export, green check = printed, red bar = not printed, red cross = remove.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
N = 512
BLUE, GREEN, RED, WHITE = (30, 120, 215), (0, 160, 60), (210, 45, 45), (255, 255, 255)


def printer(d, ink):
    """A 3D printer: frame, print head with nozzle on its rail, a part growing on the bed."""
    d.line([(55, 470), (55, 45), (415, 45), (415, 470)], fill=ink, width=44, joint='curve')
    d.line([(55, 150), (415, 150)], fill=ink, width=30)
    d.rounded_rectangle([165, 100, 305, 200], radius=20, fill=(120, 165, 220), outline=ink, width=24)
    d.polygon([(195, 200), (275, 200), (235, 260)], fill=ink)
    d.rectangle([145, 300, 325, 410], fill=(120, 165, 220), outline=ink, width=24)
    d.rounded_rectangle([20, 410, 450, 480], radius=20, fill=(170, 205, 240), outline=ink, width=22)


def eye(d, ink):
    top = [(20, 220), (80, 140), (150, 95), (230, 80), (310, 95), (380, 140), (440, 220)]
    bottom = [(380, 300), (310, 345), (230, 360), (150, 345), (80, 300)]
    d.polygon(top + bottom, fill=WHITE)
    d.line(top + bottom + top[:2], fill=ink, width=36, joint='curve')
    d.ellipse([140, 130, 320, 310], fill=(120, 165, 220), outline=ink, width=28)
    d.ellipse([195, 185, 265, 255], fill=ink)


def bed_part(d, ink):
    """A part standing on the print bed; the green face is the one that touches it."""
    for points, fill in (([(235, 30), (400, 112), (235, 195), (70, 112)], (170, 205, 240)),
                         ([(70, 112), (235, 195), (235, 375), (70, 292)], (120, 165, 220)),
                         ([(400, 112), (235, 195), (235, 375), (400, 292)], (80, 125, 185))):
        d.polygon(points, fill=fill, outline=ink, width=22)
    d.line([(70, 292), (235, 375), (400, 292)], fill=GREEN, width=52, joint='curve')
    d.rounded_rectangle([20, 410, 450, 480], radius=20, fill=GREEN, outline=ink, width=18)


def badge(d, kind):
    colour = {'export': BLUE, 'check': GREEN, 'off': RED, 'remove': RED, 'note': BLUE}[kind]
    d.ellipse([230, 230, 508, 508], fill=colour, outline=WHITE, width=18)
    if kind == 'export':
        d.line([(369, 440), (369, 320)], fill=WHITE, width=50)
        d.polygon([(292, 350), (369, 262), (446, 350)], fill=WHITE)
    elif kind == 'check':
        d.line([(292, 372), (346, 426), (448, 318)], fill=WHITE, width=52, joint='curve')
    elif kind == 'note':
        for y, end in ((318, 440), (369, 440), (420, 396)):
            d.line([(298, y), (end, y)], fill=WHITE, width=28)
    elif kind == 'off':
        d.rounded_rectangle([282, 340, 456, 398], radius=14, fill=WHITE)
    else:
        d.line([(312, 312), (426, 426)], fill=WHITE, width=50)
        d.line([(426, 312), (312, 426)], fill=WHITE, width=50)


ICONS = {
    'export_print': (printer, 'export'),
    'export_visible': (eye, 'export'),
    'view_save': (eye, 'check'),
    'bedface': (bed_part, None),
    'bedface_clear': (bed_part, 'remove'),
    'slicing': (printer, 'note'),
    'printer_toggle': (printer, None),
    'printer_include': (printer, 'check'),
    'printer_exclude': (printer, 'off'),
}


def draw(motif, mark, ink):
    image = Image.new('RGBA', (N, N))
    d = ImageDraw.Draw(image)
    motif(d, ink)
    if mark:
        badge(d, mark)
    return image


def main():
    for folder, (motif, mark) in ICONS.items():
        (ROOT / folder).mkdir(exist_ok=True)
        for size in (16, 32, 64, 128):
            normal = draw(motif, mark, (40, 50, 65)).resize((size, size), Image.LANCZOS)
            dark = draw(motif, mark, (225, 230, 240)).resize((size, size), Image.LANCZOS)
            grey = normal.convert('LA').convert('RGBA')
            grey.putalpha(normal.getchannel('A').point(lambda a: a // 2))
            for suffix, image in (('', normal), ('-dark', dark), ('-disabled', grey)):
                image.save(ROOT / folder / f'{size}x{size}{suffix}.png')


if __name__ == '__main__':
    main()
