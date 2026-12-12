# Background sound previews

10-second previews played on the agent page ("Background sound" panel). Made from the real call
sounds in `apps/voice-engine/assets/ambient/` with ffmpeg:

    ffmpeg -i apps/voice-engine/assets/ambient/office.wav -t 10 \
      -af "afade=t=in:d=0.5,afade=t=out:st=9:d=1" -ac 1 -b:a 64k office.mp3

Name = the sound's code (`office.mp3`, `call_centre.mp3`, ...). A sound without a file shows a
dimmed play button. `call_centre` and `retail` have no recording yet.
