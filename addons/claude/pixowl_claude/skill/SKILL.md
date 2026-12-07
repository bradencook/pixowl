---
name: pixowl
description: Drive the user's 32x32 LED panel with the `pixowl` CLI. Use when the user asks to show something on the display/LED/panel/matrix, switch what it shows ("put the clock on", "show my gif", "back to normal", "pin this"), or mentions the panel; and sparingly, proactively, for real moments (tests green after a struggle, a deploy or merge, a long task finishing). Session status (thinking/needs-you/done) is already automatic.
---

# pixowl panel

A 32x32 LED panel sits on the user's desk. The pixowl service owns its Bluetooth link; the
Claude add-on already shows every Claude Code session automatically:

| Look | Meaning |
|---|---|
| orange spark spinning, orbiting dots | a session is working; bottom row = one pixel per tool call (blue read, yellow edit, lime bash, purple agent, cyan web, pink MCP) |
| amber `!` + marching border | a session needs the user — this breaks through anything pinned |
| green burst → breathing ✓ + turn time | turn finished |
| red ✗ | turn died on an API error |
| several sessions | screen tiles (2 = halves, 3-4 = quadrants, up to 16); bottom stripe = session colour |
| owl turning its head / clock / gallery | nothing happening (`pixowl idle`) |

Each session gets one of the eight `/color` names and a hint "run /color X to match". If the
user runs `/color`, the panel follows. Claude can't run `/color` itself.

## First: is the panel there?

```bash
pixowl status        # "panel connected" → go. Otherwise say nothing and skip the panel.
```
Never troubleshoot the panel unasked; it's a delight feature, not part of the task.

## Pinning what it shows (stays until changed; shared by every session)

```bash
pixowl mode                                   # what's pinned now
pixowl mode auto                              # back to live session status (default)
pixowl mode clock [--style 0-8|custom]
pixowl mode show /abs/path/file.gif [--knockout] [--fit]   # --knockout blacks out a solid background
pixowl mode gallery a.gif b.png dir/ --every 30 [--knockout] [--tempo 0.6] [--add]
                                             # ≤29 items saved ON the panel; it rotates them itself
pixowl mode playlist dir/ --every 30          # any number of items, rotated by the computer
pixowl mode effect fire|plasma|matrix|starfield|confetti|life|spark
pixowl mode say "text" [--color hex]
pixowl idle owl|clock|gallery                 # what shows when nothing is happening
pixowl clock-style 0-8|custom
```
If the user names an image vaguely ("my cat gif"), find it (`mdfind -name`, ~/Downloads,
~/Desktop) and confirm only if there are several matches.

## One-off moments (play for --secs, then the panel returns)

```bash
pixowl say "Tests pass" --color 28e678 --secs 8
pixowl say "SHIP IT" --rainbow 1
pixowl emoji 🎉 --secs 6
pixowl effect confetti --secs 10
pixowl show /abs/path/art.gif --secs 10
pixowl clock --secs 15
pixowl brightness 0-100 | auto | manual       # don't override the user's level for an overlay
pixowl on | off                               # off = LEDs dark, nothing lost
pixowl service pause | resume                 # release Bluetooth for the phone app
```

## Making custom art

Write a 32x32 GIF with Pillow (black background = LEDs off; saturated colours; ≤ 24 frames;
uploads run ~5 KB/s), preview it by upscaling and reading the PNG, then `pixowl show` it.
Helpers: `pixowl.render.fonts` (3x5 font), `pixowl.render.gif.gif_bytes`, `pixowl.render.effects`.

## Taste

- At most one or two deliberate moments per task; earn them. The automatic status already
  marks turn ends.
- Match the moment: confetti/rainbow for wins, calm text for long jobs, `fire` only for real fires.
- When the user asks for something on the panel, go big: custom animation > plain text.
