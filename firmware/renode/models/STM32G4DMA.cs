//
// STM32G4 DMA1/DMA2 channel controller for Renode 1.15.3.
//
// Derived from Renode's STM32G0DMA (Copyright (c) 2010-2023 Antmicro, MIT
// license), which has the same register map. Changes, see Decision 008:
//   A. HTIF is set once, when the remaining count crosses half, not on every
//      transfer of the second half.
//   B. CTCIFx clears only TCIFx and CHTIFx clears only HTIFx; CGIFx clears all.
//   D. Channel offset range check uses >= (off-by-one in the G0 model).
//   E. Setting EN (0 -> 1) restarts from CPAR/CMAR. The G0 model loaded its
//      internal pointers only on CPAR/CMAR writes, so a re-enabled channel
//      continued past the end of the previous block.
//   +  Peripheral requests are levels. A request routed by DMAMUX is served one
//      data unit at a time while it stays high, for both directions. The G0 model
//      instead copied a whole memory-to-peripheral block as soon as EN was set.
// Kept from the G0 model (documented quirk C): CCR.EN reads back as 0, so
// firmware must write CCR as a whole value, never read-modify-write it.
//
using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using Antmicro.Renode.Core;
using Antmicro.Renode.Core.Structure.Registers;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;

namespace Antmicro.Renode.Peripherals.DMA
{
    public class STM32G4DMA : IDoubleWordPeripheral, IKnownSize, IGPIOReceiver, INumberedGPIOOutput
    {
        public STM32G4DMA(IMachine machine, int numberOfChannels = 8)
        {
            engine = new DmaEngine(machine.GetSystemBus(this));
            this.numberOfChannels = numberOfChannels;
            channels = new Channel[numberOfChannels];
            var innerConnections = new Dictionary<int, IGPIO>();
            for(var i = 0; i < numberOfChannels; ++i)
            {
                channels[i] = new Channel(this, i);
                innerConnections[i] = new GPIO();
            }
            Connections = new ReadOnlyDictionary<int, IGPIO>(innerConnections);

            var interruptStatus = new DoubleWordRegister(this);
            var interruptFlagClear = new DoubleWordRegister(this)
                .WithWriteCallback((_, __) => Update());

            for(var i = 0; i < numberOfChannels; ++i)
            {
                var j = i;
                interruptStatus.DefineFlagField(j * 4 + 0, FieldMode.Read,
                    valueProviderCallback: _ => channels[j].HalfTransfer || channels[j].TransferComplete,
                    name: $"GIF{j + 1}");
                interruptStatus.DefineFlagField(j * 4 + 1, FieldMode.Read,
                    valueProviderCallback: _ => channels[j].TransferComplete, name: $"TCIF{j + 1}");
                interruptStatus.DefineFlagField(j * 4 + 2, FieldMode.Read,
                    valueProviderCallback: _ => channels[j].HalfTransfer, name: $"HTIF{j + 1}");
                interruptStatus.Tag($"TEIF{j + 1}", j * 4 + 3, 1);

                interruptFlagClear.DefineFlagField(j * 4 + 0, FieldMode.Write,
                    writeCallback: (_, val) =>
                    {
                        if(val)
                        {
                            channels[j].TransferComplete = false;
                            channels[j].HalfTransfer = false;
                        }
                    }, name: $"CGIF{j + 1}");
                interruptFlagClear.DefineFlagField(j * 4 + 1, FieldMode.Write,
                    writeCallback: (_, val) =>
                    {
                        if(val)
                        {
                            channels[j].TransferComplete = false;
                        }
                    }, name: $"CTCIF{j + 1}");
                interruptFlagClear.DefineFlagField(j * 4 + 2, FieldMode.Write,
                    writeCallback: (_, val) =>
                    {
                        if(val)
                        {
                            channels[j].HalfTransfer = false;
                        }
                    }, name: $"CHTIF{j + 1}");
                interruptFlagClear.Tag($"CTEIF{j + 1}", j * 4 + 3, 1);
            }

            registers = new DoubleWordRegisterCollection(this, new Dictionary<long, DoubleWordRegister>
            {
                {(long)Registers.InterruptStatus, interruptStatus},
                {(long)Registers.InterruptFlagClear, interruptFlagClear},
            });
        }

        public void Reset()
        {
            registers.Reset();
            foreach(var channel in channels)
            {
                channel.Reset();
            }
            Update();
        }

        public uint ReadDoubleWord(long offset)
        {
            if(registers.TryRead(offset, out var result))
            {
                return result;
            }
            if(TryGetChannel(offset, out var channel))
            {
                return channels[channel].ReadDoubleWord(offset);
            }
            this.LogUnhandledRead(offset);
            return 0;
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            if(registers.TryWrite(offset, value))
            {
                return;
            }
            if(TryGetChannel(offset, out var channel))
            {
                channels[channel].WriteDoubleWord(offset, value);
                return;
            }
            this.LogUnhandledWrite(offset, value);
        }

        // GPIO inputs 1..N are the request lines of channels 1..N (driven by DMAMUX).
        public void OnGPIO(int number, bool value)
        {
            if(number < 1 || number > channels.Length)
            {
                this.Log(LogLevel.Error, "Request line {0} is out of range [1; {1}]", number, channels.Length);
                return;
            }
            channels[number - 1].SetRequest(value);
        }

        public IReadOnlyDictionary<int, IGPIO> Connections { get; }

        public long Size => 0x400;

        private bool TryGetChannel(long offset, out int channel)
        {
            channel = (int)((offset - FirstChannelOffset) / ChannelStride);
            return offset >= FirstChannelOffset && channel < numberOfChannels;
        }

        private void Update()
        {
            for(var i = 0; i < numberOfChannels; ++i)
            {
                var c = channels[i];
                Connections[i].Set((c.TransferComplete && c.TransferCompleteInterruptEnable)
                    || (c.HalfTransfer && c.HalfTransferInterruptEnable));
            }
        }

        private readonly DmaEngine engine;
        private readonly DoubleWordRegisterCollection registers;
        private readonly Channel[] channels;
        private readonly int numberOfChannels;

        private const long FirstChannelOffset = 0x08;
        private const long ChannelStride = 0x14;

        private class Channel
        {
            public Channel(STM32G4DMA parent, int number)
            {
                this.parent = parent;
                var b = FirstChannelOffset + number * ChannelStride;
                var map = new Dictionary<long, DoubleWordRegister>();

                map.Add(b + 0x0, new DoubleWordRegister(parent)
                    .WithFlag(0, out channelEnable, valueProviderCallback: _ => false, name: "EN")
                    .WithFlag(1, out transferCompleteInterruptEnable, name: "TCIE")
                    .WithFlag(2, out halfTransferInterruptEnable, name: "HTIE")
                    .WithTag("TEIE", 3, 1)
                    .WithEnumField(4, 1, out transferDirection, name: "DIR")
                    .WithFlag(5, out circularMode, name: "CIRC")
                    .WithFlag(6, out peripheralIncrement, name: "PINC")
                    .WithFlag(7, out memoryIncrement, name: "MINC")
                    .WithEnumField(8, 2, out peripheralSize, name: "PSIZE")
                    .WithEnumField(10, 2, out memorySize, name: "MSIZE")
                    .WithTag("PL", 12, 2)
                    .WithFlag(14, out memoryToMemory, name: "MEM2MEM")
                    .WithReservedBits(15, 17)
                    .WithWriteCallback((_, __) =>
                    {
                        // Runs after every field holds its new value.
                        // Fix E: enabling a channel restarts from CPAR/CMAR, as on hardware.
                        if(channelEnable.Value && !wasEnabled)
                        {
                            currentPeripheralAddress = peripheralAddress.Value;
                            currentMemoryAddress = memoryAddress.Value;
                        }
                        wasEnabled = channelEnable.Value;
                        if(channelEnable.Value)
                        {
                            if(memoryToMemory.Value)
                            {
                                TransferBlock();
                            }
                            else
                            {
                                Service();
                            }
                        }
                        parent.Update();
                    }));

                map.Add(b + 0x4, new DoubleWordRegister(parent)
                    .WithValueField(0, 16, out dataCount, name: "NDT",
                        writeCallback: (_, val) => originalDataCount = val)
                    .WithReservedBits(16, 16));

                map.Add(b + 0x8, new DoubleWordRegister(parent)
                    .WithValueField(0, 32, out peripheralAddress, name: "PA",
                        writeCallback: (_, val) => currentPeripheralAddress = val));

                map.Add(b + 0xC, new DoubleWordRegister(parent)
                    .WithValueField(0, 32, out memoryAddress, name: "MA",
                        writeCallback: (_, val) => currentMemoryAddress = val));

                registers = new DoubleWordRegisterCollection(parent, map);
            }

            public uint ReadDoubleWord(long offset) => registers.Read(offset);

            public void WriteDoubleWord(long offset, uint value) => registers.Write(offset, value);

            public void Reset()
            {
                registers.Reset();
                TransferComplete = false;
                HalfTransfer = false;
                requestLevel = false;
                wasEnabled = false;
            }

            public void SetRequest(bool level)
            {
                requestLevel = level;
                if(level)
                {
                    Service();
                    parent.Update();
                }
            }

            public bool HalfTransfer { get; set; }

            public bool TransferComplete { get; set; }

            public bool HalfTransferInterruptEnable => halfTransferInterruptEnable.Value;

            public bool TransferCompleteInterruptEnable => transferCompleteInterruptEnable.Value;

            // Serve the request one data unit at a time while it stays high. A unit can
            // synchronously cause another channel's request (SPI TX -> RX), which is served
            // in the nested call; re-entry into this channel is suppressed by `servicing`.
            private void Service()
            {
                if(servicing)
                {
                    return;
                }
                servicing = true;
                try
                {
                    while(requestLevel && channelEnable.Value && !memoryToMemory.Value && dataCount.Value > 0)
                    {
                        TransferUnit();
                    }
                }
                finally
                {
                    servicing = false;
                }
            }

            private void TransferUnit()
            {
                Response response;
                if(transferDirection.Value == TransferDirection.PeripheralToMemory)
                {
                    response = IssueCopy(currentPeripheralAddress, currentMemoryAddress, UnitBytes,
                        peripheralIncrement.Value, memoryIncrement.Value, peripheralSize.Value, memorySize.Value);
                    currentPeripheralAddress = response.ReadAddress.Value;
                    currentMemoryAddress = response.WriteAddress.Value;
                }
                else
                {
                    response = IssueCopy(currentMemoryAddress, currentPeripheralAddress, UnitBytes,
                        memoryIncrement.Value, peripheralIncrement.Value, memorySize.Value, peripheralSize.Value);
                    currentMemoryAddress = response.ReadAddress.Value;
                    currentPeripheralAddress = response.WriteAddress.Value;
                }

                var before = dataCount.Value;
                dataCount.Value = before - 1;
                // Fix A: set HTIF only on the transfer that crosses the half-way point.
                var half = originalDataCount / 2;
                if(before > half && dataCount.Value <= half)
                {
                    HalfTransfer = true;
                }
                if(dataCount.Value == 0)
                {
                    TransferComplete = true;
                    if(circularMode.Value)
                    {
                        dataCount.Value = originalDataCount;
                        currentPeripheralAddress = peripheralAddress.Value;
                        currentMemoryAddress = memoryAddress.Value;
                    }
                }
                parent.Update();
            }

            private void TransferBlock()
            {
                // MEM2MEM: "peripheral" is the source address, as in the G0 model.
                IssueCopy(peripheralAddress.Value, memoryAddress.Value, (uint)dataCount.Value * UnitBytes,
                    peripheralIncrement.Value, memoryIncrement.Value, peripheralSize.Value, memorySize.Value);
                dataCount.Value = 0;
                HalfTransfer = true;
                TransferComplete = true;
            }

            private uint UnitBytes => Math.Max((uint)SizeToType(memorySize.Value), (uint)SizeToType(peripheralSize.Value));

            private Response IssueCopy(ulong source, ulong destination, uint size, bool incrementRead,
                bool incrementWrite, TransferSize readSize, TransferSize writeSize)
            {
                return parent.engine.IssueCopy(new Request(source, destination, (int)size,
                    SizeToType(readSize), SizeToType(writeSize), incrementRead, incrementWrite));
            }

            private static TransferType SizeToType(TransferSize size)
            {
                switch(size)
                {
                    case TransferSize.Bits32:
                        return TransferType.DoubleWord;
                    case TransferSize.Bits16:
                        return TransferType.Word;
                    default:
                        return TransferType.Byte;
                }
            }

            private IEnumRegisterField<TransferDirection> transferDirection;
            private IFlagRegisterField circularMode;
            private IFlagRegisterField peripheralIncrement;
            private IFlagRegisterField memoryIncrement;
            private IFlagRegisterField memoryToMemory;
            private IValueRegisterField dataCount;
            private IValueRegisterField memoryAddress;
            private IValueRegisterField peripheralAddress;
            private IFlagRegisterField channelEnable;
            private IFlagRegisterField transferCompleteInterruptEnable;
            private IFlagRegisterField halfTransferInterruptEnable;
            private IEnumRegisterField<TransferSize> memorySize;
            private IEnumRegisterField<TransferSize> peripheralSize;
            private ulong currentPeripheralAddress;
            private ulong currentMemoryAddress;
            private ulong originalDataCount;
            private bool requestLevel;
            private bool servicing;
            private bool wasEnabled;

            private readonly DoubleWordRegisterCollection registers;
            private readonly STM32G4DMA parent;

            private enum TransferSize
            {
                Bits8 = 0,
                Bits16 = 1,
                Bits32 = 2,
                Reserved = 3
            }

            private enum TransferDirection
            {
                PeripheralToMemory = 0,
                MemoryToPeripheral = 1,
            }
        }

        private enum Registers : long
        {
            InterruptStatus = 0x0,
            InterruptFlagClear = 0x4,
        }
    }
}
