# pixowl-spotify

A pixowl add-on that shows the album cover of whatever Spotify is playing on your Mac.

```bash
pip install -e addons/spotify          # from the pixowl repo
pixowl service stop                    # it restarts with the add-on on your next command
```

- Asks the Spotify desktop app every 2 seconds over AppleScript. It never launches Spotify.
  The first time, macOS asks whether pixowl may control Spotify; say OK.
- The cover is shrunk to 32x32 and fetched once per album, so the next song on the same
  album doesn't resend anything.
- While music plays the cover wins over other add-ons (the Claude tiles included). A Claude
  session that needs you still breaks through. Pause or quit Spotify and the panel goes back.
- Does nothing on Linux or Windows.
