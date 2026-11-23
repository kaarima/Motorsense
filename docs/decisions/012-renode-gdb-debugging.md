# Decision 012: Debugging the firmware with GDB in Renode

## Choice

- **Renode's built-in GDB server** (`machine StartGdbServer 3333`) with
  `gdb-multiarch`, from VS Code through Cortex-Debug in `external` server mode.
  No OpenOCD or probe is involved; the same launch file works for a future
  NUCLEO-G474RE by changing the server type.
- **Start halted at the first instruction:** `sysbus.cpu ExecutionMode
  SingleStep` before the GDB server starts. With the default settings the CPU
  had already run into the main loop by the time GDB attached; with
  `StartGdbServer 3333 false` the emulation never started.
- **Two entry points:** the dev container (paths match the ELF's `/workspace`
  debug paths, `gdb-multiarch` and the ARM binutils are installed) and the
  host with Renode in Docker (port 3333 published, `set substitute-path`).
- Cortex-Debug's default launch commands (`monitor reset halt`, `load`) are
  OpenOCD commands; Renode loads the ELF itself, so they are replaced by
  `-enable-pretty-printing` and `runToEntryPoint: main`.

## Verified (command-line GDB against the same server)

| Check | Result |
|---|---|
| Attach, PC at start | `Reset_Handler` (0x08000240) |
| Breakpoints in `main` and `detector_process`, backtrace, locals, memory reads (DMA1_ISR) | work |
| Renode monitor commands through `monitor ...` (sensor sample counter) | work |
| Host: `tools/debug_server.sh` + GDB from another network namespace on :3333 | works |
| Restart through `monitor machine Reset` + `LoadELF` | does not work reliably: stale registers |

Not tested here: the VS Code UI itself (no interactive editor session), and
the host configuration with a host-installed `gdb-multiarch`, which is not
installed on this machine.

## How to explain this in an interview

"The emulator exposes a GDB server, so I debug the firmware exactly as I would
a board: breakpoints, stepping, memory, from VS Code. I hold the CPU at the
reset handler until the debugger is attached, and because it's Renode I can
also ask the simulated sensor, from the GDB prompt, how many samples the
firmware has read."
