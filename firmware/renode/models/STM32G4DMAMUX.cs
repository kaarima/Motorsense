//
// Minimal STM32G4 DMAMUX1 for Renode 1.15.3.
//
// Renode 1.15.3 has no DMAMUX model. This one implements only request routing:
// input GPIO n is DMA request ID n (DMAREQ_ID, e.g. SPI2_RX = 12, SPI2_TX = 13,
// from stm32g4xx_hal_dma.h). Output k is the request line of DMAMUX channel k:
// channels 0-7 drive DMA1 channels 1-8 and channels 8-15 drive DMA2 channels
// 1-8. A request reaches a DMA channel only if firmware wrote its ID into the
// matching CxCR, so a wrong ID means no transfer, as on hardware.
// Not modeled: synchronization (SE/SYNC_ID/NBREQ), event generation (EGE),
// overrun flags, and the request generator channels.
//
using System.Collections.Generic;
using System.Collections.ObjectModel;
using Antmicro.Renode.Core;
using Antmicro.Renode.Core.Structure.Registers;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;

namespace Antmicro.Renode.Peripherals.DMA
{
    public class STM32G4DMAMUX : BasicDoubleWordPeripheral, IKnownSize, IGPIOReceiver, INumberedGPIOOutput
    {
        public STM32G4DMAMUX(IMachine machine, int numberOfChannels = 16) : base(machine)
        {
            this.numberOfChannels = numberOfChannels;
            requestIds = new IValueRegisterField[numberOfChannels];
            var outputs = new Dictionary<int, IGPIO>();
            for(var i = 0; i < numberOfChannels; ++i)
            {
                outputs[i] = new GPIO();
                var channel = i;
                ((Registers)(i * 4)).Define(this)
                    .WithValueField(0, 7, out requestIds[i], name: "DMAREQ_ID",
                        changeCallback: (_, __) => UpdateChannel(channel))
                    .WithTaggedFlag("SOIE", 8)
                    .WithTaggedFlag("EGE", 9)
                    .WithReservedBits(10, 6)
                    .WithTaggedFlag("SE", 16)
                    .WithTag("SPOL", 17, 2)
                    .WithTag("NBREQ", 19, 5)
                    .WithTag("SYNC_ID", 24, 5)
                    .WithReservedBits(29, 3);
            }
            Connections = new ReadOnlyDictionary<int, IGPIO>(outputs);
        }

        public override void Reset()
        {
            base.Reset();
            for(var i = 0; i < requestLevels.Length; ++i)
            {
                requestLevels[i] = false;
            }
            foreach(var output in Connections.Values)
            {
                output.Unset();
            }
        }

        public void OnGPIO(int number, bool value)
        {
            if(number <= 0 || number >= requestLevels.Length)
            {
                this.Log(LogLevel.Error, "Request ID {0} is out of range [1; {1}]", number, requestLevels.Length - 1);
                return;
            }
            requestLevels[number] = value;
            for(var i = 0; i < numberOfChannels; ++i)
            {
                if((int)requestIds[i].Value == number)
                {
                    Connections[i].Set(value);
                }
            }
        }

        public IReadOnlyDictionary<int, IGPIO> Connections { get; }

        public long Size => 0x400;

        private void UpdateChannel(int channel)
        {
            var id = (int)requestIds[channel].Value;
            Connections[channel].Set(id != 0 && requestLevels[id]);
        }

        private readonly int numberOfChannels;
        private readonly IValueRegisterField[] requestIds;
        private readonly bool[] requestLevels = new bool[128];

        private enum Registers : long
        {
            Channel0Configuration = 0x00,
        }
    }
}
