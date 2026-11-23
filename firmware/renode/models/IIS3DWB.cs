using System.IO;

using Antmicro.Renode.Peripherals.SPI;

namespace Antmicro.Renode.Peripherals.Sensors
{
    public class IIS3DWB : ISPIPeripheral
    {
        public IIS3DWB()
        {
            playback = File.ReadAllBytes("/workspace/build/cwru_iis3dwb.bin");
            Reset();
        }

        public byte Transmit(byte data)
        {
            if(!commandReceived)
            {
                commandReceived = true;
                readCommand = (data & 0x80) != 0;
                registerAddress = (byte)(data & 0x7F);
                fifoByte = 0;
                return 0;
            }

            if(!readCommand)
            {
                registers[registerAddress] = data;
                commandReceived = false;
                return 0;
            }

            var value = ReadRegister(registerAddress);
            if(registerAddress == FifoData)
            {
                fifoByte++;
                if(fifoByte == 7)
                {
                    fifoSample++;
                    commandReceived = false;
                }
            }
            else
            {
                commandReceived = false;
            }
            return value;
        }

        public void FinishTransmission()
        {
            commandReceived = false;
            fifoByte = 0;
        }

        public void Reset()
        {
            registers = new byte[128];
            registers[WhoAmI] = 0x7B;
            fifoSample = 0;
            fifoByte = 0;
            commandReceived = false;
        }

        private byte ReadRegister(byte address)
        {
            if(address == FifoStatus1)
            {
                return (byte)RemainingSamples;
            }
            if(address == FifoStatus2)
            {
                return (byte)((RemainingSamples >> 8) & 0x03);
            }
            if(address == FifoData)
            {
                if(fifoSample >= SampleCount)
                {
                    return 0;
                }
                if(fifoByte == 0)
                {
                    return 0x10;
                }
                return playback[fifoSample * 6 + fifoByte - 1];
            }
            return registers[address];
        }

        public int SamplesRead => fifoSample;

        // FIFO_STATUS1/2 report unread words in the FIFO, not in the whole replay.
        // The 3 KB FIFO holds 3072 / 7 = 438 words, so the 10-bit count never wraps.
        private int RemainingSamples => System.Math.Min(SampleCount - fifoSample, FifoDepthWords);
        private int SampleCount => playback.Length / 6;

        private byte[] playback;
        private byte[] registers;
        private byte registerAddress;
        private int fifoSample;
        private int fifoByte;
        private bool commandReceived;
        private bool readCommand;

        private const int FifoDepthWords = 3072 / 7;
        private const byte WhoAmI = 0x0F;
        private const byte FifoStatus1 = 0x3A;
        private const byte FifoStatus2 = 0x3B;
        private const byte FifoData = 0x78;
    }
}
