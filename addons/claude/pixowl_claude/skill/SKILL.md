---
name: pixowl
description: Drive the user's 32x32 LED panel with the `pixowl` CLI. Use when the user asks to show something on the display/LED/panel/matrix, switch what it shows ("put the clock on", "show my gif", "back to normal", "pin this"), or mentions the panel; and sparingly, proactively, for real moments (tests green after a struggle, a deploy or merge, a long task finishing). Session status (thinking/needs-you/done) is already automatic.
---

# pixowl panel

A 32x32 LED panel sits on the user's desk. The pixowl service owns its Bluetooth link; the
Claude add-on already shows every Claude Code session automatically:

| Look | Meaning |
|---|---|
| orange spark spinning | a session is working |
| amber `!` + marching border | a session needs the user — this breaks through anything pinned |
| green burst → breathing ✓ | turn finished |
| red ✗ | turn died on an API error |
| bottom stripe | the session's colour; several sessions tile the screen (2 = halves, 3-4 = quadrants, up to 16) |
| owl turning its head / clock | nothing happening (`pixowl idle`) |

Each session gets one of the eight `/color` names and a hint "run /color X to match". If the
user runs `/color`, the panel follows. Claude can't run `/color` itself.

## First: is the panel there?

```bash
pixowl status        # "panel connected" → go. Otherwise say nothing and skip the panel.
```
Never troubleshoot the panel unasked; it's a delight feature, not part of the task.

## Showing things (stays until something else is shown; shared by every session)

```bash
pixowl auto                                   # back to live session status (default)
pixowl show /abs/path/file.gif [--knockout] [--fit]   # saves it, then shows it; --knockout blacks out a solid background
pixowl show cat fire owl                      # several things take turns (saved names or built-ins, ≤29)
pixowl list                                   # saved things + built-ins: owl, clock, plasma, fire, matrix, starfield, confetti, life, spark
pixowl clock [--style 0-8|custom]             # the style becomes the default face
pixowl say "text" [--color hex] [--fit]
pixowl emoji 🦉
pixowl idle owl|clock                         # what shows when nothing is happening
pixowl add FILES / pixowl remove NAME         # manage what's saved
```
If the user names an image vaguely ("my cat gif"), check `pixowl list` first, then look for the
file (`mdfind -name`, ~/Downloads, ~/Desktop); confirm only if there are several matches.

## One-off moments: always add --for, so the panel goes back on its own

```bash
pixowl say "Tests pass" --color 28e678 --for 8
pixowl say "SHIP IT" --rainbow 1 --for 8
pixowl emoji 🎉 --for 6
pixowl show confetti --for 10
pixowl show /abs/path/art.gif --for 10        # (also saves it)
pixowl brightness 0-100 | auto | manual       # don't override the user's level for a moment
pixowl on | off                               # off = LEDs dark, nothing lost
pixowl service pause | resume                 # release Bluetooth for the phone app
```

## Making custom art

Write a 32x32 GIF with Pillow (black background = LEDs off; saturated colours; ≤ 24 frames;
uploads run ~5 KB/s), preview it by upscaling and reading the PNG, then `pixowl show … --for 10` it.
Helpers: `pixowl.render.fonts` (3x5 font), `pixowl.render.gif.gif_bytes`, `pixowl.render.effects`.

## Taste

- At most one or two deliberate moments per task; earn them. The automatic status already
  marks turn ends.
- Match the moment: confetti/rainbow for wins, calm text for long jobs, `fire` only for real fires.
- When the user asks for something on the panel, go big: custom animation > plain text.
