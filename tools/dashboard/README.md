# PC viewer

Shows what the sensor sends on CAN: health state and score history, the 10
features against this motor's healthy baseline, and the envelope spectrum with
the bearing fault orders marked. It reads the frame log written by the Renode
FDCAN model (`sysbus.fdcan1 FrameLogFile`) and decodes protocol v1
(`docs/protocol.md`) with `protocol.py`.

## Demo (one command)

```sh
tools/demo.sh          # live window on the host; Renode runs in Docker
tools/demo.sh --gif    # everything in Docker, writes build/demo.gif
```

The demo replays CWRU 97 (healthy, 5 s) followed by 105 (inner-race fault,
10 s). Expected: HEALTHY for windows 0-9, WARNING for two windows while the
fault starts, then FAULT. Emulating 15 s takes about 2 minutes.

Live mode needs Python 3 with numpy and matplotlib on the host, and a display.

## Other uses

```sh
python tools/dashboard/dashboard.py --log build/demo_can.log --png build/dashboard.png
python tools/dashboard/dashboard.py --log build/demo_can.log --follow
```

z-scores are recomputed from the float32 features and the baseline in
`firmware/app/detector_baseline.h`, so the viewer and the firmware use the same
medians and scales.
