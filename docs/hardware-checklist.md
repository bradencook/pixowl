# Hardware checklist (before a release)

The test suite runs against a simulated panel. These checks need a real one. Note the date,
panel and glowl version in the PR, and add anything new you learn to
[DEVICE_NOTES.md](DEVICE_NOTES.md).

1. **Setup:** with a fresh config dir, `glowl setup` finds the panel, saves it, and the panel
   says hello.
2. **Say:** `glowl say "hello" --color ff8800 --secs 6` scrolls, then the previous screen returns.
3. **Gallery:** `glowl mode gallery <7 images, some animated> --every 10` uploads all 7 and
   rotates through every item, animated ones included. Run it again unchanged: nothing re-uploads.
4. **Survives unplug:** with the gallery pinned, stop the service, unplug the panel, plug it
   back in. It rotates the same 7 items with no computer involved.
5. **Custom clock:** `glowl mode clock --style custom` shows the right time; it still shows the right
   time 15 minutes later (re-send every 10 min).
6. **Idle owl:** `glowl mode auto`, `glowl idle owl`, wait `idle_after_min`: the owl turns
   its head. Sleep the computer: the owl keeps turning (it lives in slot 31).
7. **Attention over pinned:** pin a clock, then trigger an attention layer (e.g. a Claude
   Code permission prompt with the `claude` add-on). The attention screen shows; the clock
   returns after.
8. **Off/on:** `glowl off` darkens the LEDs; `glowl on` brings back the same screen.
9. **Pause:** `glowl service pause`: the phone app can connect; `glowl service resume` takes it back.
10. **Login service:** `glowl service install`, log out and in (macOS: reboot once). `glowl
    status` shows connected. On macOS, launchd-started services need Bluetooth permission; if
    the status says "panel not reachable", see DEVICE_NOTES "Host-side notes".
