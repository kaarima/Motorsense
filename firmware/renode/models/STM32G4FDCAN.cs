//
// Minimal STM32G4 FDCAN (transmit path) for Renode 1.15.3, see Decision 010.
//
// Renode's MCAN models the Bosch M_CAN register map, but ST's FDCAN moves the
// registers from 0x80 on (RXGFC at 0x80, RXF0S at 0x90, TXBC at 0xC0, ...) and
// uses a fixed message RAM in SRAMCAN, so MCAN cannot be reused as is.
// Register offsets and fields: stm32g474xx.h (FDCAN_GlobalTypeDef). Message RAM
// layout and TX element format: stm32g4xx_hal_fdcan.c (SRAMCAN_* constants,
// FDCAN_CopyMessageToRAM).
//
// Modeled: CCCR INIT/CCE, the TX FIFO (3 elements at SRAMCAN + 0x278 + n * 0x350),
// TXFQS put/get index and free level, TXBAR -> immediate transmission of a
// classic CAN data frame (standard or extended ID, DLC <= 8), TXBRP/TXBTO, IR.TC
// and IR.TFE, interrupt line 0. Frames go to Renode's CAN interface (FrameSent,
// usable with a CAN hub or SocketCAN bridge) and, optionally, to FrameLogFile.
// Not modeled: reception and filters, CAN FD frames, bit timing (NBTP and
// DBTP are stored only), error counters, timestamps, the TX event FIFO.
//
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using Antmicro.Renode.Core;
using Antmicro.Renode.Core.CAN;
using Antmicro.Renode.Core.Structure.Registers;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;

namespace Antmicro.Renode.Peripherals.CAN
{
    public class STM32G4FDCAN : BasicDoubleWordPeripheral, IKnownSize, ICAN
    {
        public STM32G4FDCAN(IMachine machine, ulong messageRamAddress = 0x4000A400, int instance = 0) : base(machine)
        {
            this.machine = machine;
            txFifoAddress = messageRamAddress + (ulong)(instance * MessageRamSize) + TxFifoOffset;
            Line0 = new GPIO();
            Line1 = new GPIO();
            DefineRegisters();
            Reset();
        }

        public override void Reset()
        {
            base.Reset();
            putIndex = 0;
            getIndex = 0;
            pending = 0;
            Line0.Unset();
            Line1.Unset();
        }

        public void OnFrameReceived(CANMessageFrame message)
        {
            this.Log(LogLevel.Debug, "Reception is not modeled; dropped frame {0}", message);
        }

        public event Action<CANMessageFrame> FrameSent;

        public GPIO Line0 { get; }

        public GPIO Line1 { get; }

        public long Size => 0x400;

        public int FramesSent => framesSent;

        // Text log of transmitted frames: "<emulated seconds> <hex ID> <DLC> <hex data>".
        public string FrameLogFile
        {
            get => frameLogFile;
            set
            {
                frameLogFile = value;
                File.WriteAllText(value, "");
            }
        }

        private void DefineRegisters()
        {
            Registers.CoreRelease.Define(this, 0x32141218).WithValueField(0, 32, FieldMode.Read, name: "CREL");
            Registers.Endian.Define(this, 0x87654321).WithValueField(0, 32, FieldMode.Read, name: "ENDN");
            Registers.DataBitTiming.Define(this, 0x00000A33).WithValueField(0, 32, name: "DBTP");
            Registers.Test.Define(this).WithValueField(0, 32, name: "TEST");
            Registers.RamWatchdog.Define(this).WithValueField(0, 32, name: "RWD");
            Registers.Control.Define(this, 0x1)
                .WithFlag(0, out initialization, name: "INIT")
                .WithFlag(1, name: "CCE")
                .WithValueField(2, 30, name: "CCCR")
                .WithWriteCallback((_, __) => TransmitPending());
            Registers.NominalBitTiming.Define(this, 0x06000A03).WithValueField(0, 32, name: "NBTP");
            Registers.ProtocolStatus.Define(this, 0x00000707).WithValueField(0, 32, FieldMode.Read, name: "PSR");
            Registers.Interrupt.Define(this)
                .WithValueField(0, 24, out interruptStatus, FieldMode.Read | FieldMode.WriteOneToClear, name: "IR")
                .WithReservedBits(24, 8)
                .WithWriteCallback((_, __) => UpdateInterrupts());
            Registers.InterruptEnable.Define(this)
                .WithValueField(0, 24, out interruptEnable, name: "IE")
                .WithReservedBits(24, 8)
                .WithWriteCallback((_, __) => UpdateInterrupts());
            Registers.InterruptLineSelect.Define(this).WithValueField(0, 7, name: "ILS");
            Registers.InterruptLineEnable.Define(this)
                .WithFlag(0, out lineEnable0, name: "EINT0")
                .WithFlag(1, out lineEnable1, name: "EINT1")
                .WithReservedBits(2, 30)
                .WithWriteCallback((_, __) => UpdateInterrupts());
            Registers.GlobalFilterConfiguration.Define(this).WithValueField(0, 32, name: "RXGFC");
            Registers.TxBufferConfiguration.Define(this).WithValueField(0, 32, name: "TXBC");
            Registers.TxFifoQueueStatus.Define(this)
                .WithValueField(0, 3, FieldMode.Read, valueProviderCallback: _ => TxFifoElements, name: "TFFL")
                .WithReservedBits(3, 5)
                .WithValueField(8, 2, FieldMode.Read, valueProviderCallback: _ => (ulong)getIndex, name: "TFGI")
                .WithReservedBits(10, 6)
                .WithValueField(16, 2, FieldMode.Read, valueProviderCallback: _ => (ulong)putIndex, name: "TFQPI")
                .WithReservedBits(18, 3)
                .WithFlag(21, FieldMode.Read, valueProviderCallback: _ => false, name: "TFQF")
                .WithReservedBits(22, 10);
            Registers.TxBufferRequestPending.Define(this)
                .WithValueField(0, 3, FieldMode.Read, valueProviderCallback: _ => pending, name: "TRP")
                .WithReservedBits(3, 29);
            Registers.TxBufferAddRequest.Define(this)
                .WithValueField(0, 3, FieldMode.Write, writeCallback: (_, value) =>
                {
                    pending |= value;
                    TransmitPending();
                }, name: "AR")
                .WithReservedBits(3, 29);
            Registers.TxBufferTransmissionOccurred.Define(this)
                .WithValueField(0, 3, out transmissionOccurred, FieldMode.Read, name: "TO")
                .WithReservedBits(3, 29);
        }

        private void TransmitPending()
        {
            if(initialization.Value || pending == 0)
            {
                return;
            }
            // FIFO order: start from the get index.
            for(var step = 0; step < (int)TxFifoElements; ++step)
            {
                var index = (getIndex + step) % (int)TxFifoElements;
                if((pending & (1UL << index)) == 0)
                {
                    continue;
                }
                Transmit(index);
                pending &= ~(1UL << index);
                transmissionOccurred.Value |= 1UL << index;
                getIndex = (index + 1) % (int)TxFifoElements;
                putIndex = getIndex;
                interruptStatus.Value |= InterruptTransmissionCompleted | InterruptTxFifoEmpty;
            }
            UpdateInterrupts();
        }

        private void Transmit(int index)
        {
            var sysbus = machine.GetSystemBus(this);
            var element = txFifoAddress + (ulong)(index * TxElementSize);
            var word1 = sysbus.ReadDoubleWord(element);
            var word2 = sysbus.ReadDoubleWord(element + 4);
            var extended = (word1 & (1u << 30)) != 0;
            var remote = (word1 & (1u << 29)) != 0;
            var id = extended ? word1 & 0x1FFFFFFF : (word1 >> 18) & 0x7FF;
            var dlc = (int)((word2 >> 16) & 0xF);
            if((word2 & (1u << 21)) != 0)
            {
                this.Log(LogLevel.Warning, "CAN FD frames are not modeled; sending element {0} as classic CAN", index);
            }
            var length = Math.Min(dlc, 8);
            var data = new byte[length];
            for(var i = 0; i < length; ++i)
            {
                var word = sysbus.ReadDoubleWord(element + 8 + (ulong)(i / 4) * 4);
                data[i] = (byte)(word >> (8 * (i % 4)));
            }
            var frame = new CANMessageFrame(id, data, extended, remote);
            ++framesSent;
            this.Log(LogLevel.Noisy, "Transmitting {0}", frame);
            FrameSent?.Invoke(frame);
            if(frameLogFile != null)
            {
                var seconds = machine.LocalTimeSource.ElapsedVirtualTime.TotalSeconds;
                var line = string.Format(CultureInfo.InvariantCulture, "{0:F6} {1:X3} {2} {3}\n",
                    seconds, id, length, BitConverter.ToString(data).Replace("-", ""));
                File.AppendAllText(frameLogFile, line);
            }
        }

        private void UpdateInterrupts()
        {
            var active = (interruptStatus.Value & interruptEnable.Value) != 0;
            Line0.Set(active && lineEnable0.Value);
            Line1.Set(active && lineEnable1.Value);
        }

        private readonly IMachine machine;
        private readonly ulong txFifoAddress;
        private IFlagRegisterField initialization;
        private IValueRegisterField interruptStatus;
        private IValueRegisterField interruptEnable;
        private IFlagRegisterField lineEnable0;
        private IFlagRegisterField lineEnable1;
        private IValueRegisterField transmissionOccurred;
        private ulong pending;
        private int putIndex;
        private int getIndex;
        private int framesSent;
        private string frameLogFile;

        // stm32g4xx_hal_fdcan.c: SRAMCAN_TFQSA = 0x278, SRAMCAN_TFQ_SIZE = 72, SRAMCAN_SIZE = 0x350.
        private const ulong TxFifoOffset = 0x278;
        private const int TxElementSize = 72;
        private const int MessageRamSize = 0x350;
        private const ulong TxFifoElements = 3;
        // stm32g474xx.h: FDCAN_IR_TC_Pos = 7, FDCAN_IR_TFE_Pos = 9.
        private const ulong InterruptTransmissionCompleted = 1UL << 7;
        private const ulong InterruptTxFifoEmpty = 1UL << 9;

        private enum Registers : long
        {
            CoreRelease = 0x00,
            Endian = 0x04,
            DataBitTiming = 0x0C,
            Test = 0x10,
            RamWatchdog = 0x14,
            Control = 0x18,
            NominalBitTiming = 0x1C,
            ProtocolStatus = 0x44,
            Interrupt = 0x50,
            InterruptEnable = 0x54,
            InterruptLineSelect = 0x58,
            InterruptLineEnable = 0x5C,
            GlobalFilterConfiguration = 0x80,
            TxBufferConfiguration = 0xC0,
            TxFifoQueueStatus = 0xC4,
            TxBufferRequestPending = 0xC8,
            TxBufferAddRequest = 0xCC,
            TxBufferTransmissionOccurred = 0xD4,
        }
    }
}
