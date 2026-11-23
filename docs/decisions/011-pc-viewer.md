# Decision 011: PC viewer and one-command demo

## Choice

- **Input: the Renode FDCAN frame log, not the UART.** The viewer decodes the
  same CAN frames a real receiver would get (protocol v1), so the demo shows the
  product interface rather than debug text. A SocketCAN reader can replace the
  log reader later without touching the decoding or plotting.
- **matplotlib only** (already an ML dependency): one live window
  (`FuncAnimation` polling the log every 300 ms), and headless PNG/GIF output
  for the README and CI.
- **Three panels:** state banner and score history against the threshold (log
  scale, coloured by state); the 10 features as z-scores against the stored
  baseline, with the raw values; the 0-500 Hz envelope spectrum with BPFI,
  BPFO, BSF and FTF and two harmonics marked at the configured shaft speed.
- **Demo replay:** the healthy (97) and inner-race (105) sensor streams are
  concatenated into one playback file, so a single emulation shows the
  transition. `tools/demo.sh` builds everything in Docker, starts Renode in a
  container and either opens the live viewer on the host or renders a GIF.

## Result

`tools/demo.sh --gif`: 29 windows in about 2 minutes of wall time. Windows
0-9 HEALTHY (scores 0.80-1.36), windows 10-11 WARNING (scores 11.6 and 13.3:
the median of five has not yet crossed), FAULT from window 12. In the fault
spectrum the strongest envelope line is at BPFI (162 Hz).

## Tests

`ml/tests/test_dashboard.py` writes a frame log by hand from the protocol table
(independent of the C encoder) and checks the decoder and the PNG renderer. The
live window was not run in an automated test (it needs a display).

## Limitations

- Renode runs about 7x slower than real time with this firmware (15 s of
  emulated time in about 100 s), so the live view updates every ~3.5 s
  instead of every 0.5 s.
- The spectrum is the transmitted 128-bin, 0.5 dB-step version, not the full
  341-bin FFT.

## How to explain this in an interview

"The viewer only sees what goes over CAN, like a real PLC or gateway would.
One command builds the firmware, replays a healthy recording followed by an
inner-race fault through the emulated MCU, and the screen goes from green to
orange to red, with the feature bars and the BPFI line in the envelope spectrum
showing why."
