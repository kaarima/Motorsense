//
// IIS3DWB vibration sensor (SPI slave) replaying CWRU data, for Renode 1.15.3.
//
// Register addresses and bit fields follow ST's iis3dwb-pid driver header
// (iis3dwb_reg.h); see Decision 008 for the exact source and what is not verified.
//   - Samples are produced on a virtual-time clock at 80 kHz / 3 = 26,666.7 Hz
//     while CTRL1_XL.XL_EN = 101b.
//   - They are batched into a FIFO of 438 seven-byte words (3 KB) when
//     FIFO_CTRL3.BDR_XL = 1010b and FIFO_CTRL4.FIFO_MODE != 0. In stream mode a
//     full FIFO drops its oldest word and sets FIFO_OVR_IA / FIFO_OVR_LATCHED.
//   - The replay cursor advances only for batched samples, so the first FIFO
//     word is replay sample 0 and firmware parity with the Python reference
//     does not depend on how long initialisation took.
//   - INT1 (GPIO output 0) is a level: high while (INT1_FIFO_TH and level >= WTM)
//     or (INT1_FIFO_OVR and FIFO_OVR_IA) or (INT1_FIFO_FULL and FIFO_FULL_IA).
//   - Chip select arrives on GPIO input 0 (high = deselected) and ends the SPI
//     transaction. With CTRL3_C.IF_INC the address auto-increments; inside the
//     FIFO output block it wraps from 7Eh back to 78h and pops one word, which is
//     how ST's iis3dwb_fifo_out_multi_raw_get reads many words in one transaction.
//
using System;
using System.IO;
using Antmicro.Renode.Core;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.SPI;
using Antmicro.Renode.Peripherals.Timers;
using Antmicro.Renode.Time;

namespace Antmicro.Renode.Peripherals.Sensors
{
    public class IIS3DWB : ISPIPeripheral, IGPIOReceiver
    {
        public IIS3DWB(IMachine machine, string playbackFile = "/workspace/build/cwru_iis3dwb.bin")
        {
            PlaybackFile = playbackFile;
            INT1 = new GPIO();
            odrTimer = new LimitTimer(machine.ClockSource, OdrTimerFrequency, this, "odr", OdrTimerLimit,
                direction: Direction.Ascending, enabled: false, workMode: WorkMode.Periodic, eventEnabled: true);
            odrTimer.LimitReached += ProduceSample;
            Reset();
        }

        public GPIO INT1 { get; }

        // Replay file; set before starting the emulation to switch recordings.
        public string PlaybackFile
        {
            get => playbackFile;
            set
            {
                playback = File.ReadAllBytes(value);
                playbackFile = value;
                playbackCursor = 0;
            }
        }

        // Read-only counters for tests and measurement scripts.
        public int SamplesRead => samplesRead;
        public int SamplesProduced => samplesProduced;
        public int SamplesDropped => samplesDropped;
        public int FifoLevel => fifoCount;

        public byte Transmit(byte data)
        {
            if(!commandReceived)
            {
                commandReceived = true;
                readCommand = (data & 0x80) != 0;
                address = (byte)(data & 0x7F);
                return 0;
            }

            byte value = 0;
            if(readCommand)
            {
                value = ReadRegister(address);
            }
            else
            {
                WriteRegister(address, data);
            }
            AdvanceAddress();
            return value;
        }

        public void FinishTransmission()
        {
            commandReceived = false;
        }

        // Input 0 is the chip-select line from the MCU (PB12), active low.
        public void OnGPIO(int number, bool value)
        {
            if(number == 0 && value)
            {
                FinishTransmission();
            }
        }

        public void Reset()
        {
            odrTimer.Enabled = false;
            odrTimer.ResetValue();
            registers = new byte[128];
            registers[WhoAmI] = 0x7B;
            registers[Ctrl3C] = 0x04; // IF_INC is set at reset
            fifoHead = 0;
            fifoCount = 0;
            playbackCursor = 0;
            samplesRead = 0;
            samplesProduced = 0;
            samplesDropped = 0;
            overrunActive = false;
            overrunLatched = false;
            commandReceived = false;
            UpdateInterrupt();
        }

        private void AdvanceAddress()
        {
            if(address >= FifoDataOutTag && address <= FifoDataOutZH)
            {
                if(address == FifoDataOutZH)
                {
                    address = FifoDataOutTag;
                }
                else if(IfInc)
                {
                    address++;
                }
                return;
            }
            if(IfInc)
            {
                address = (byte)((address + 1) & 0x7F);
            }
        }

        private byte ReadRegister(byte register)
        {
            switch(register)
            {
            case FifoStatus1:
                return (byte)(fifoCount & 0xFF);
            case FifoStatus2:
            {
                var status = (byte)((fifoCount >> 8) & 0x03);
                if(fifoCount >= Watermark && Watermark > 0) status |= 0x80; // FIFO_WTM_IA
                if(overrunActive) status |= 0x40;                            // FIFO_OVR_IA
                if(fifoCount == FifoDepthWords) status |= 0x20;              // FIFO_FULL_IA
                if(overrunLatched) status |= 0x08;                           // FIFO_OVR_LATCHED
                overrunLatched = false; // cleared by reading FIFO_STATUS2
                return status;
            }
            }

            if(register >= FifoDataOutTag && register <= FifoDataOutZH)
            {
                return ReadFifoByte(register - FifoDataOutTag);
            }
            return registers[register];
        }

        private byte ReadFifoByte(int index)
        {
            if(fifoCount == 0)
            {
                // Empty FIFO: report a tag that firmware rejects (not an accelerometer word).
                return 0;
            }
            byte value;
            if(index == 0)
            {
                value = (byte)(XlTag << 3);
            }
            else
            {
                value = fifo[fifoHead, index - 1];
            }
            if(index == 6)
            {
                fifoHead = (fifoHead + 1) % FifoDepthWords;
                fifoCount--;
                samplesRead++;
                overrunActive = false;
                UpdateInterrupt();
            }
            return value;
        }

        private void WriteRegister(byte register, byte value)
        {
            if(register == WhoAmI || register == FifoStatus1 || register == FifoStatus2 || register >= FifoDataOutTag)
            {
                this.Log(LogLevel.Warning, "Write to read-only register 0x{0:X2} ignored", register);
                return;
            }
            registers[register] = value;
            if(register == Ctrl1Xl)
            {
                var enabled = ((value >> 5) & 0x7) == XlEnable26k7;
                if(enabled != odrTimer.Enabled)
                {
                    odrTimer.ResetValue();
                    odrTimer.Enabled = enabled;
                }
            }
            if(register == FifoCtrl4 && (value & 0x7) == 0)
            {
                // Bypass mode empties the FIFO.
                fifoHead = 0;
                fifoCount = 0;
                overrunActive = false;
            }
            UpdateInterrupt();
        }

        private void ProduceSample()
        {
            samplesProduced++;
            var batching = (registers[FifoCtrl3] & 0x0F) == BdrXl26k7 && (registers[FifoCtrl4] & 0x07) != 0;
            if(!batching)
            {
                return;
            }
            if(fifoCount == FifoDepthWords)
            {
                // Stream mode: the oldest word is overwritten.
                fifoHead = (fifoHead + 1) % FifoDepthWords;
                fifoCount--;
                samplesDropped++;
                overrunActive = true;
                overrunLatched = true;
            }
            var tail = (fifoHead + fifoCount) % FifoDepthWords;
            for(var i = 0; i < 6; ++i)
            {
                var source = playbackCursor * 6 + i;
                fifo[tail, i] = source < playback.Length ? playback[source] : (byte)0;
            }
            playbackCursor++;
            fifoCount++;
            UpdateInterrupt();
        }

        private void UpdateInterrupt()
        {
            var int1 = registers[Int1Ctrl];
            var level = ((int1 & 0x08) != 0 && Watermark > 0 && fifoCount >= Watermark)
                || ((int1 & 0x10) != 0 && overrunActive)
                || ((int1 & 0x20) != 0 && fifoCount == FifoDepthWords);
            INT1.Set(level);
        }

        private bool IfInc => (registers[Ctrl3C] & 0x04) != 0;
        private int Watermark => registers[FifoCtrl1] | ((registers[FifoCtrl2] & 0x01) << 8);

        private byte[] playback;
        private string playbackFile;
        private readonly LimitTimer odrTimer;
        private readonly byte[,] fifo = new byte[FifoDepthWords, 6];
        private byte[] registers;
        private byte address;
        private bool commandReceived;
        private bool readCommand;
        private int fifoHead;
        private int fifoCount;
        private int playbackCursor;
        private int samplesRead;
        private int samplesProduced;
        private int samplesDropped;
        private bool overrunActive;
        private bool overrunLatched;

        // 80 kHz / 3 = 26,666.67 Hz, the fixed IIS3DWB output data rate.
        private const long OdrTimerFrequency = 80000;
        private const ulong OdrTimerLimit = 3;
        // 3 KB FIFO (DS12569 p.2, as cited in Decision 007) / 7 bytes per word.
        private const int FifoDepthWords = 3072 / 7;

        private const byte XlTag = 0x02;
        private const int XlEnable26k7 = 0x5;
        private const int BdrXl26k7 = 0xA;

        private const byte FifoCtrl1 = 0x07;
        private const byte FifoCtrl2 = 0x08;
        private const byte FifoCtrl3 = 0x09;
        private const byte FifoCtrl4 = 0x0A;
        private const byte Int1Ctrl = 0x0D;
        private const byte WhoAmI = 0x0F;
        private const byte Ctrl1Xl = 0x10;
        private const byte Ctrl3C = 0x12;
        private const byte FifoStatus1 = 0x3A;
        private const byte FifoStatus2 = 0x3B;
        private const byte FifoDataOutTag = 0x78;
        private const byte FifoDataOutZH = 0x7E;
    }
}
