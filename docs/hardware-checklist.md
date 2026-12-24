# Hardware checklist (before a release)

The test suite runs against a simulated panel. These checks need a real one. Note the date,
panel and pixowl version in the PR, and add anything new you learn to
[DEVICE_NOTES.md](DEVICE_NOTES.md).

1. **Setup:** with a fresh config dir, `pixowl setup` finds the panel, saves it, and the panel
   says hello.
2. **Say:** `pixowl say "hello" --color ff8800 --for 6` scrolls, then the previous screen returns.
3. **Taking turns:** `pixowl show <folder of 7 images, some animated>` uploads all 7 and
   rotates through every item, animated ones included. Run it again unchanged: nothing re-uploads.
4. **Comes back after unplug:** while they take turns, unplug the panel and plug it back in.
   It plays every saved slot at first; within about a minute pixowl reconnects (one Bluetooth
   logo) and it rotates the same 7 items again, with nothing re-uploaded.
5. **Custom clock:** `pixowl clock --style custom` shows the right time; it still shows the right
   time 15 minutes later (re-send every 10 min).
6. **Idle owl:** `pixowl auto`, `pixowl idle owl`, wait `idle_after_min`: the owl turns
   its head. Sleep the computer: the owl keeps turning (it lives in slot 30).
7. **Attention over pinned:** pin a clock, then trigger an attention layer (e.g. a Claude
   Code permission prompt with the `claude` add-on). The attention screen shows; the clock
   returns after.
8. **Off/on:** `pixowl off` darkens the LEDs; `pixowl on` brings back the same screen.
9. **Pause:** `pixowl service pause`: the phone app can connect; `pixowl service resume` takes it back.
10. **Login service:** `pixowl service install`, log out and in (macOS: reboot once). `pixowl
    status` shows connected. On macOS, launchd-started services need Bluetooth permission; if
    the status says "panel not reachable", see DEVICE_NOTES "Host-side notes".
