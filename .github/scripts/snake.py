"""Draw a contribution-calendar snake as an animated GIF.

The snake's head is the user's avatar. It spirals in over the calendar, and each
day it eats joins its body. Look inspired by solomspd/contribution-cal-snake.

Usage: GITHUB_TOKEN=... python snake.py <login> <output.gif>
"""

import io
import json
import os
import sys
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

BACKGROUND = "#0d1117"
COLORS = ["#2d333b", "#0e4429", "#006d32", "#26a641", "#39d353"]
HEAD_BORDER = "#00d4aa"
LEVELS = {
    "NONE": 0,
    "FIRST_QUARTILE": 1,
    "SECOND_QUARTILE": 2,
    "THIRD_QUARTILE": 3,
    "FOURTH_QUARTILE": 4,
}
TILE, GAP, ROWS = 20, 2, 7
STEP = TILE + GAP
FRAME_MS, HOLD_MS = 60, 1200

QUERY = """
query($login: String!) {
  user(login: $login) {
    avatarUrl(size: 80)
    contributionsCollection {
      contributionCalendar {
        weeks { contributionDays { weekday contributionLevel } }
      }
    }
  }
}
"""


def fetch(login, token):
    """Return ({(week, weekday): level}, number of weeks, avatar image)."""
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = json.load(response)
    if body.get("errors") or not (body.get("data") or {}).get("user"):
        raise SystemExit(f"GitHub API error: {body.get('errors') or 'user not found'}")

    user = body["data"]["user"]
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    cells = {
        (x, day["weekday"]): LEVELS[day["contributionLevel"]]
        for x, week in enumerate(weeks)
        for day in week["contributionDays"]
    }
    with urllib.request.urlopen(user["avatarUrl"], timeout=30) as response:
        avatar = Image.open(io.BytesIO(response.read())).convert("RGB")
    return cells, len(weeks), avatar


def spiral(columns, rows):
    """Every cell of the grid, clockwise from the top left, spiralling inwards."""
    left, right, top, bottom = 0, columns - 1, 0, rows - 1
    path = []
    while left <= right and top <= bottom:
        path += [(x, top) for x in range(left, right + 1)]
        path += [(right, y) for y in range(top + 1, bottom + 1)]
        if top < bottom:
            path += [(x, bottom) for x in range(right - 1, left - 1, -1)]
        if left < right:
            path += [(left, y) for y in range(bottom - 1, top, -1)]
        left, right, top, bottom = left + 1, right - 1, top + 1, bottom - 1
    return path


def tile_box(cell):
    x, y = GAP + cell[0] * STEP, GAP + cell[1] * STEP
    return (x, y, x + TILE - 1, y + TILE - 1)


def make_head(avatar):
    head = Image.new("RGB", (TILE, TILE), BACKGROUND)
    mask = Image.new("L", (TILE, TILE), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, TILE - 1, TILE - 1), 4, fill=255)
    head.paste(avatar.resize((TILE, TILE), Image.Resampling.LANCZOS), (0, 0), mask)
    ImageDraw.Draw(head).rounded_rectangle((0, 0, TILE - 1, TILE - 1), 4, outline=HEAD_BORDER)
    return head


def render(cells, columns, avatar):
    """Return the RGB frames of the animation."""
    cells = dict(cells)
    head = make_head(avatar)
    size = (GAP + columns * STEP, GAP + ROWS * STEP)
    path = spiral(columns, ROWS)

    # Leave through the right-hand edge, far enough for the whole body to follow.
    (x, y), body_length = path[-1], sum(level > 0 for level in cells.values())
    path += [(x + i, y) for i in range(1, columns - x + body_length + 1)]

    frames, body = [], []

    def draw(position):
        frame = Image.new("RGB", size, BACKGROUND)
        pen = ImageDraw.Draw(frame)
        for cell, level in cells.items():
            pen.rounded_rectangle(tile_box(cell), 4, fill=COLORS[level])
        # body[0] is the segment right behind the head.
        for offset, level in enumerate(body, start=1):
            if position - offset >= 0:
                pen.rounded_rectangle(tile_box(path[position - offset]), 4, fill=COLORS[level])
        if position >= 0:
            frame.paste(head, tile_box(path[position])[:2])
        frames.append(frame)

    draw(-1)
    for position, cell in enumerate(path):
        level = cells.get(cell, 0)
        if level:
            body.insert(0, level)
            cells[cell] = 0
        draw(position)
    return frames


def save(frames, output):
    # One shared palette, so colours stay put and only changed pixels are stored.
    sample = Image.new("RGB", (frames[0].width, frames[0].height * 2))
    sample.paste(frames[0], (0, 0))
    sample.paste(frames[1], (0, frames[0].height))
    palette = sample.quantize(colors=64, dither=Image.Dither.NONE)
    indexed = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    indexed[0].save(
        output,
        save_all=True,
        append_images=indexed[1:],
        duration=[HOLD_MS] + [FRAME_MS] * (len(indexed) - 1),
        loop=0,
        optimize=False,
    )


if __name__ == "__main__":
    login, output = sys.argv[1:3]
    save(render(*fetch(login, os.environ["GITHUB_TOKEN"])), output)
    print(f"Wrote {output} ({Path(output).stat().st_size} bytes)")
