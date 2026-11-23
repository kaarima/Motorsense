//
// STM32G4 SPI (master mode, 8-bit frames) for Renode 1.15.3.
//
// Derived from Renode's STM32SPI (Copyright (c) 2010-2024 Antmicro,
// Copyright (c) 2011-2015 Realtime Embedded, MIT license). Changes, see
// Decision 008:
//   - RX and TX DMA requests are levels on RxDmaRequest / TxDmaRequest:
//     RX = RXDMAEN && RXNE, TX = TXDMAEN && SPE && TXE. STM32SPI pulses RX only
//     and has no TX request, so a TX DMA channel could never be paced by SPI.
//   - The G4 CR2 fields (DS, FRXTH, LDMA_RX, LDMA_TX, NSSP) are stored instead of
//     logged as unhandled; only 8-bit frames are modeled.
//   - SR reports FRLVL from the receive FIFO; BSY and FTLVL read 0 because
//     transfers complete instantly in emulation.
// The slave sees chip select through its own GPIO input (see IIS3DWB.cs), since
// this controller uses software NSS (SSM = 1).
//
using Antmicro.Renode.Core;
using Antmicro.Renode.Core.Structure;
using Antmicro.Renode.Core.Structure.Registers;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Utilities.Collections;

namespace Antmicro.Renode.Peripherals.SPI
{
    public sealed class STM32G4SPI : NullRegistrationPointPeripheralContainer<ISPIPeripheral>,
        IWordPeripheral, IDoubleWordPeripheral, IBytePeripheral, IKnownSize
    {
        public STM32G4SPI(IMachine machine) : base(machine)
        {
            receiveBuffer = new CircularBuffer<byte>(ReceiveFifoBytes);
            IRQ = new GPIO();
            RxDmaRequest = new GPIO();
            TxDmaRequest = new GPIO();
            registers = new DoubleWordRegisterCollection(this);
            SetupRegisters();
            Reset();
        }

        // Byte and word accesses go straight to the register so that a DR access
        // does not trigger a hidden extra read (see STM32SPI).
        public byte ReadByte(long offset)
        {
            if(offset % 4 == 0)
            {
                return (byte)ReadDoubleWord(offset);
            }
            this.LogUnhandledRead(offset);
            return 0;
        }

        public void WriteByte(long offset, byte value)
        {
            if(offset % 4 == 0)
            {
                WriteDoubleWord(offset, value);
                return;
            }
            this.LogUnhandledWrite(offset, value);
        }

        public ushort ReadWord(long offset) => (ushort)ReadDoubleWord(offset);

        public void WriteWord(long offset, ushort value) => WriteDoubleWord(offset, value);

        public uint ReadDoubleWord(long offset) => registers.Read(offset);

        public void WriteDoubleWord(long offset, uint value) => registers.Write(offset, value);

        public override void Reset()
        {
            receiveBuffer.Clear();
            registers.Reset();
            IRQ.Unset();
            RxDmaRequest.Unset();
            TxDmaRequest.Unset();
        }

        public long Size => 0x400;

        public GPIO IRQ { get; }

        public GPIO RxDmaRequest { get; }

        public GPIO TxDmaRequest { get; }

        private uint HandleDataRead()
        {
            uint value = 0;
            if(receiveBuffer.TryDequeue(out var received))
            {
                value = received;
            }
            Update();
            return value;
        }

        private void HandleDataWrite(uint value)
        {
            var peripheral = RegisteredPeripheral;
            byte response = 0;
            if(peripheral == null)
            {
                this.Log(LogLevel.Warning, "SPI transmission while no SPI peripheral is connected.");
            }
            else
            {
                response = peripheral.Transmit((byte)value);
            }
            if(!receiveBuffer.Enqueue(response))
            {
                overrun = true;
                this.Log(LogLevel.Warning, "Receive FIFO overrun: byte 0x{0:X} lost.", response);
            }
            Update();
        }

        private void Update()
        {
            var rxNotEmpty = receiveBuffer.Count != 0;
            IRQ.Set(spiEnable.Value && (txEmptyInterruptEnable.Value || (rxNotEmpty && rxNotEmptyInterruptEnable.Value)));
            // RX first: a TX request can synchronously produce a byte that RX DMA must drain.
            RxDmaRequest.Set(rxDmaEnable.Value && rxNotEmpty);
            TxDmaRequest.Set(txDmaEnable.Value && spiEnable.Value && receiveBuffer.Count < ReceiveFifoBytes);
        }

        private void SetupRegisters()
        {
            Registers.Control1.Define(registers)
                .WithFlag(0, name: "CPHA")
                .WithFlag(1, name: "CPOL")
                .WithFlag(2, writeCallback: (_, value) =>
                {
                    if(!value && spiEnable.Value)
                    {
                        this.Log(LogLevel.Warning, "Slave mode is not supported");
                    }
                }, name: "MSTR")
                .WithValueField(3, 3, name: "BR")
                .WithFlag(6, out spiEnable, name: "SPE")
                .WithFlag(7, name: "LSBFIRST")
                .WithFlag(8, name: "SSI")
                .WithFlag(9, name: "SSM")
                .WithTaggedFlag("RXONLY", 10)
                .WithTaggedFlag("CRCL", 11)
                .WithTaggedFlag("CRCNEXT", 12)
                .WithTaggedFlag("CRCEN", 13)
                .WithTaggedFlag("BIDIOE", 14)
                .WithTaggedFlag("BIDIMODE", 15)
                .WithReservedBits(16, 16)
                .WithWriteCallback((_, __) => Update());

            Registers.Control2.Define(registers, 0x0700)
                .WithFlag(0, out rxDmaEnable, name: "RXDMAEN")
                .WithFlag(1, out txDmaEnable, name: "TXDMAEN")
                .WithFlag(2, name: "SSOE")
                .WithFlag(3, name: "NSSP")
                .WithTaggedFlag("FRF", 4)
                .WithTaggedFlag("ERRIE", 5)
                .WithFlag(6, out rxNotEmptyInterruptEnable, name: "RXNEIE")
                .WithFlag(7, out txEmptyInterruptEnable, name: "TXEIE")
                .WithValueField(8, 4, writeCallback: (_, value) =>
                {
                    if(value != 7)
                    {
                        this.Log(LogLevel.Warning, "Only 8-bit frames are modeled (DS=7), got DS={0}", value);
                    }
                }, name: "DS")
                .WithFlag(12, name: "FRXTH")
                .WithFlag(13, name: "LDMA_RX")
                .WithFlag(14, name: "LDMA_TX")
                .WithReservedBits(15, 17)
                .WithWriteCallback((_, __) => Update());

            Registers.Status.Define(registers, 0x2)
                .WithFlag(0, FieldMode.Read, valueProviderCallback: _ => receiveBuffer.Count != 0, name: "RXNE")
                .WithFlag(1, FieldMode.Read, valueProviderCallback: _ => true, name: "TXE")
                .WithReservedBits(2, 2)
                .WithTaggedFlag("CRCERR", 4)
                .WithTaggedFlag("MODF", 5)
                .WithFlag(6, FieldMode.Read, valueProviderCallback: _ => overrun, name: "OVR")
                .WithFlag(7, FieldMode.Read, valueProviderCallback: _ => false, name: "BSY")
                .WithTaggedFlag("FRE", 8)
                .WithValueField(9, 2, FieldMode.Read, valueProviderCallback: _ => (ulong)System.Math.Min(receiveBuffer.Count, 3), name: "FRLVL")
                .WithValueField(11, 2, FieldMode.Read, valueProviderCallback: _ => 0, name: "FTLVL")
                .WithReservedBits(13, 19)
                .WithReadCallback((_, __) =>
                {
                    // OVR is cleared by reading DR then SR; approximated as "SR read".
                    overrun = false;
                });

            Registers.Data.Define(registers)
                .WithValueField(0, 16, valueProviderCallback: _ => HandleDataRead(),
                    writeCallback: (_, value) => HandleDataWrite((uint)value), name: "DR")
                .WithReservedBits(16, 16);

            Registers.CRCPolynomial.Define(registers, 7)
                .WithTag("CRCPOLY", 0, 16)
                .WithReservedBits(16, 16);
        }

        private readonly DoubleWordRegisterCollection registers;
        private readonly CircularBuffer<byte> receiveBuffer;
        private IFlagRegisterField spiEnable;
        private IFlagRegisterField rxDmaEnable;
        private IFlagRegisterField txDmaEnable;
        private IFlagRegisterField rxNotEmptyInterruptEnable;
        private IFlagRegisterField txEmptyInterruptEnable;
        private bool overrun;

        // G4 SPI: 32-bit RX FIFO, i.e. four 8-bit frames.
        private const int ReceiveFifoBytes = 4;

        private enum Registers
        {
            Control1 = 0x0,
            Control2 = 0x4,
            Status = 0x8,
            Data = 0xC,
            CRCPolynomial = 0x10,
        }
    }
}
