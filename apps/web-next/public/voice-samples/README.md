# Voice samples

Short recordings played on the agent page's voice cards ("Language & voice" tab).

- One file per voice, named `<voice id>.mp3`, e.g. `kavitha_te_conversation.mp3`.
  The voice ids are the keys of `VOICE_LIBRARY` in `apps/api/app/modules/agents/catalog.py`.
- Keep each one short (5 to 10 seconds) and small (under 200 KB).
- A voice with no file shows "No recording yet". Nothing else breaks.
- Rebuild the web app after adding files: `make web-next-build`.
