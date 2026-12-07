---
name: glowl
description: Drive the user's 32x32 LED panel with the `glowl` CLI. Use when the user asks to show something on the display/LED/panel/matrix, switch what it shows ("put the clock on", "show my gif", "back to normal", "pin this"), or mentions the panel; and sparingly, proactively, for real moments (tests green after a struggle, a deploy or merge, a long task finishing). Session status (thinking/needs-you/done) is already automatic.
---

# glowl panel

A 32x32 LED panel sits on the user's desk. The glowl service owns its Bluetooth link; the
Claude add-on already shows every Claude Code session automatically:

| Look | Meaning |
|---|---|
| orange spark spinning, orbiting dots | a session is working; bottom row = one pixel per tool call (blue read, yellow edit, lime bash, purple agent, cyan web, pink MCP) |
| amber `!` + marching border | a session needs the user — this breaks through anything pinned |
| green burst → breathing ✓ + turn time | turn finished |
| red ✗ | turn died on an API error |
| several sessions | screen tiles (2 = halves, 3-4 = quadrants, up to 16); bottom stripe = session colour |
| owl turning its head / clock / gallery | nothing happening (`glowl idle`) |

Each session gets one of the eight `/color` names and a hint "run /color X to match". If the
user runs `/color`, the panel follows. Claude can't run `/color` itself.

## First: is the panel there?

```bash
glowl status        # "panel connected" → go. Otherwise say nothing and skip the panel.
```
Never troubleshoot the panel unasked; it's a delight feature, not part of the task.

## Pinning what it shows (stays until changed; shared by every session)

```bash
glowl mode                                   # what's pinned now
glowl mode auto                              # back to live session status (default)
glowl mode clock [--style 0-8|custom]
glowl mode show /abs/path/file.gif [--knockout] [--fit]   # --knockout blacks out a solid background
glowl mode gallery a.gif b.png dir/ --every 30 [--knockout] [--tempo 0.6] [--add]
                                             # ≤30 items saved ON the panel; it rotates them itself
glowl mode playlist dir/ --every 30          # any number of items, rotated by the computer
glowl mode effect fire|plasma|matrix|starfield|confetti|life|spark
glowl mode say "text" [--color hex]
glowl idle owl|clock|gallery                 # what shows when nothing is happening
glowl clock-style 0-8|custom
```
If the user names an image vaguely ("my cat gif"), find it (`mdfind -name`, ~/Downloads,
~/Desktop) and confirm only if there are several matches.

## One-off moments (play for --secs, then the panel returns)

```bash
glowl say "Tests pass" --color 28e678 --secs 8
glowl say "SHIP IT" --rainbow 1
glowl emoji 🎉 --secs 6
glowl effect confetti --secs 10
glowl show /abs/path/art.gif --secs 10
glowl clock --secs 15
glowl brightness 0-100 | auto | manual       # don't override the user's level for an overlay
glowl on | off                               # off = LEDs dark, nothing lost
glowl service pause | resume                 # release Bluetooth for the phone app
```

## Making custom art

Write a 32x32 GIF with Pillow (black background = LEDs off; saturated colours; ≤ 24 frames;
uploads run ~5 KB/s), preview it by upscaling and reading the PNG, then `glowl show` it.
Helpers: `glowl.render.fonts` (3x5 font), `glowl.render.gif.gif_bytes`, `glowl.render.effects`.

## Taste

- At most one or two deliberate moments per task; earn them. The automatic status already
  marks turn ends.
- Match the moment: confetti/rainbow for wins, calm text for long jobs, `fire` only for real fires.
- When the user asks for something on the panel, go big: custom animation > plain text.
