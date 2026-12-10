# Background sounds for calls

One file per sound, named after the agent setting `ambient_sound`:

| File | Sound |
|---|---|
| `office.wav` | phone, typing, quiet paperwork |
| `call_centre.wav` | busy floor, murmur of agents |
| `cafe.wav` | chatter, clinking plates |
| `quiet_room.wav` | calm room tone, no chatter (made with ffmpeg: soft brown noise) |
| `retail.wav` | store floor, distant voices |
| `traffic.wav` | city street, passing vehicles |
| `nature.wav` | birds chirping, calm outdoors |

- `.wav`, `.mp3`, `.ogg` or `.flac`; any sample rate, mono or stereo (converted on load).
- 30 to 120 seconds, recorded so it loops without an obvious jump. Keep it at a normal
  level: the agent's "Background volume" setting (default 0.3) makes it quiet.
- Use only sounds you are allowed to use commercially (your own recordings, or
  royalty-free / CC0 sounds).
- A missing file never breaks a call: the agent just speaks without background sound.
- After adding or changing a file, rebuild the voice-engine (`docker compose up -d --build voice-engine`).
