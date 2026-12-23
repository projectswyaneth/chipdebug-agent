"""cocotb tests for the UART (10 tests).

Every transaction is written to the log so that the extractor can read it:
    TXN sent=0xA3 t=1230        a byte was given to the design
    RCV data=0xA3 t=2890        the design reported a received byte
    ERR t=2890                  the design reported a framing error
    FAIL <test>: <what went wrong> at time <t> ns
"""
import os
import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import (ClockCycles, FallingEdge,
                             RisingEdge, Timer)
from cocotb.utils import get_sim_time

CLK_NS = 10
CPB = int(os.environ.get("CLKS_PER_BIT", "16"))
SEED = int(os.environ.get("TEST_SEED", "1"))
FRAME = 10 * CPB                       # clocks in one 8N1 frame


def now():
    return int(get_sim_time("ns"))


class Bench:
    """Starts the clock, resets the design, sends bytes, records what comes back."""

    def __init__(self, dut, name):
        self.dut, self.name = dut, name
        self.received, self.errors, self.fails = [], [], []

    def log(self, text):
        self.dut._log.info(text)

    def fail(self, text):
        self.fails.append(text)
        if len(self.fails) <= 12:       # keep the log short
            self.log(f"FAIL {self.name}: {text} at time {now()} ns")

    def check(self, ok, text):
        if not ok:
            self.fail(text)

    def finish(self):
        assert not self.fails, f"{len(self.fails)} check(s) failed, first: {self.fails[0]}"

    async def start(self, loopback=1):
        d = self.dut
        d.rst.value, d.loopback.value, d.rx_ext.value = 1, loopback, 1
        d.tx_start.value, d.tx_data.value = 0, 0
        cocotb.start_soon(Clock(d.clk, CLK_NS, unit="ns").start())
        await self.reset()
        cocotb.start_soon(self._monitor())
        cocotb.start_soon(self._error_monitor())

    async def reset(self, cycles=3):
        await FallingEdge(self.dut.clk)
        self.log(f"RESET t={now()}")
        self.dut.rst.value = 1
        await ClockCycles(self.dut.clk, cycles, rising=False)
        self.dut.rst.value = 0

    async def _monitor(self):
        """A simple listener: it takes one byte on every clock where rx_valid is 1."""
        d = self.dut
        while True:
            if not int(d.rx_valid.value):
                await RisingEdge(d.rx_valid)
            await FallingEdge(d.clk)
            if int(d.rx_valid.value):
                self.received.append(int(d.rx_data.value))
                self.log(f"RCV data=0x{self.received[-1]:02X} t={now()}")

    async def _error_monitor(self):
        while True:
            await RisingEdge(self.dut.rx_error)
            self.errors.append(now())
            self.log(f"ERR t={now()}")

    async def send(self, byte, wait=True):
        """Ask the transmitter to send one byte. Returns False if it stays busy."""
        d = self.dut
        await FallingEdge(d.clk)
        for _ in range(2 * FRAME):
            if not int(d.tx_busy.value):
                break
            await FallingEdge(d.clk)
        else:
            self.fail(f"tx_busy still high, could not send 0x{byte:02X}")
            return False
        d.tx_data.value, d.tx_start.value = byte, 1
        self.log(f"TXN sent=0x{byte:02X} t={now()}")
        await FallingEdge(d.clk)
        d.tx_start.value = 0
        if wait:
            await ClockCycles(d.clk, FRAME + 2 * CPB, rising=False)
        return True

    async def drive_line(self, byte, stop=1, scale=1.0):
        """Play an outside transmitter on rx_ext. scale=1.03 means 3% slow bits."""
        bit_ps = round(CPB * CLK_NS * 1000 * scale)
        self.log(f"TXN sent=0x{byte:02X} t={now()}")
        for bit in [0] + [(byte >> i) & 1 for i in range(8)] + [stop]:
            self.dut.rx_ext.value = bit
            await Timer(bit_ps, unit="ps")
        self.dut.rx_ext.value = 1

    def compare(self, sent):
        """Compare the list of sent bytes with the list of received bytes."""
        for i, s in enumerate(sent):
            if i >= len(self.received):
                self.fail(f"sent 0x{s:02X}, received nothing")
                break
            r = self.received[i]
            self.check(r == s, f"sent 0x{s:02X}, received 0x{r:02X}")
        self.check(len(self.received) == len(sent),
                   f"sent {len(sent)} bytes, received {len(self.received)} bytes")
        self.check(not self.errors, f"rx_error pulsed {len(self.errors)} time(s)")


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def test_single_byte(dut):
    """1. Send one byte (0x55) and check it arrives."""
    b = Bench(dut, "test_single_byte")
    await b.start()
    await b.send(0x55)
    b.compare([0x55])
    b.finish()


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def test_all_bytes(dut):
    """2. Send all 256 values, with a pause after each one."""
    b = Bench(dut, "test_all_bytes")
    await b.start()
    sent = []
    for v in range(256):
        n = len(b.received)
        if not await b.send(v):
            break
        sent.append(v)
        got = b.received[n:]
        b.check(got == [v], f"sent 0x{v:02X}, received " +
                (" ".join(f"0x{g:02X}" for g in got) if got else "nothing"))
        if len(b.fails) >= 12:          # enough evidence, stop early
            break
    b.finish()


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def test_back_to_back(dut):
    """3. Send 32 random bytes with no pause between them."""
    b = Bench(dut, "test_back_to_back")
    await b.start()
    rng = random.Random(SEED)
    sent = []
    for _ in range(32):
        v = rng.randrange(256)
        if not await b.send(v, wait=False):
            break
        sent.append(v)
    await ClockCycles(dut.clk, FRAME + 2 * CPB)
    b.compare(sent)
    b.finish()


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def test_start_stop_bits(dut):
    """4. Look at the line itself: start bit = 0, data LSB first, stop bit = 1."""
    b = Bench(dut, "test_start_stop_bits")
    await b.start()
    rng = random.Random(SEED + 100)
    for v in [0x01, 0x80, 0xFF, 0x00] + [rng.randrange(256) for _ in range(4)]:
        if not await b.send(v, wait=False):
            break
        await ClockCycles(dut.clk, CPB // 2 + 1, rising=False)
        bits = []
        for _ in range(10):             # sample the middle of every bit
            bits.append(int(dut.tx.value))
            await ClockCycles(dut.clk, CPB, rising=False)
        data = sum(x << i for i, x in enumerate(bits[1:9]))
        b.log(f"LINE start={bits[0]} data=0x{data:02X} stop={bits[9]} sent=0x{v:02X}")
        b.check(bits[0] == 0, f"start bit is {bits[0]}, expected 0 (byte 0x{v:02X})")
        b.check(data == v, f"line carries 0x{data:02X}, expected 0x{v:02X}")
        b.check(bits[9] == 1, f"stop bit is {bits[9]}, expected 1 (byte 0x{v:02X})")
        await ClockCycles(dut.clk, 2 * CPB)
    b.finish()


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def test_bit_timing(dut):
    """5. With 0x55 the line toggles every bit, so each level = one bit length."""
    b = Bench(dut, "test_bit_timing")
    await b.start()
    await b.send(0x55, wait=False)
    levels, last, run = [], int(dut.tx.value), 0
    for _ in range(FRAME + 3 * CPB):
        await FallingEdge(dut.clk)
        v = int(dut.tx.value)
        if v == last:
            run += 1
        else:
            levels.append(run)
            last, run = v, 1
    widths = levels[1:10]               # skip the idle time before the start bit
    b.log(f"WIDTHS {widths}")
    b.check(len(widths) == 9, f"saw {len(widths)} bit edges, expected 9")
    for i, w in enumerate(widths):
        b.check(w == CPB, f"bit {i} lasts {w} clocks, expected {CPB}")
    b.finish()


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def test_reset_mid_frame(dut):
    """6. Reset in the middle of a byte; the design must be clean afterwards."""
    b = Bench(dut, "test_reset_mid_frame")
    await b.start()
    for cut in (2, 5, 8):               # reset during this bit of the frame
        await b.send(0xA5, wait=False)
        await ClockCycles(dut.clk, cut * CPB + CPB // 2)
        await b.reset()
        n, e = len(b.received), len(b.errors)
        low = 0
        for _ in range(FRAME):
            await FallingEdge(dut.clk)
            low += not int(dut.tx.value)
        b.check(low == 0, f"tx line went low for {low} clocks after reset (cut at bit {cut})")
        b.check(len(b.received) == n and len(b.errors) == e,
                f"receiver reported a byte after reset (cut at bit {cut})")
        n = len(b.received)
        await b.send(0x3C)
        got = b.received[n:]
        b.check(got == [0x3C], "after reset sent 0x3C, received " +
                (" ".join(f"0x{g:02X}" for g in got) if got else "nothing"))
    b.finish()


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def test_bad_stop_bit(dut):
    """7. An outside frame with stop bit = 0 must raise rx_error, not rx_valid."""
    b = Bench(dut, "test_bad_stop_bit")
    await b.start(loopback=0)
    await ClockCycles(dut.clk, CPB)
    await b.drive_line(0x96, stop=0)
    await ClockCycles(dut.clk, 2 * CPB)
    b.check(len(b.errors) == 1, f"rx_error pulsed {len(b.errors)} times, expected 1")
    b.check(not b.received, "rx_valid pulsed for a bad frame")
    b.finish()


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def test_busy_flag(dut):
    """8. tx_busy is high during the frame and low after; tx_done pulses once."""
    b = Bench(dut, "test_busy_flag")
    await b.start()
    b.check(int(dut.tx_busy.value) == 0, "tx_busy high before sending")
    await b.send(0xC3, wait=False)
    busy = done = 0
    for _ in range(FRAME + 3 * CPB):
        busy += int(dut.tx_busy.value)
        done += int(dut.tx_done.value)
        await FallingEdge(dut.clk)
    b.log(f"BUSY clocks={busy} done={done}")
    b.check(abs(busy - FRAME) <= 2, f"tx_busy high for {busy} clocks, expected {FRAME}")
    b.check(done == 1, f"tx_done high for {done} clocks, expected 1")
    b.check(int(dut.tx_busy.value) == 0, "tx_busy still high after the frame")
    b.finish()


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def test_rx_external(dut):
    """9. The receiver alone: perfect frames from an outside transmitter."""
    b = Bench(dut, "test_rx_external")
    await b.start(loopback=0)
    rng = random.Random(SEED + 200)
    sent = [0x01, 0x80, 0xF0] + [rng.randrange(256) for _ in range(9)]
    await ClockCycles(dut.clk, CPB)
    for v in sent:
        await b.drive_line(v)
        await ClockCycles(dut.clk, CPB)
    await ClockCycles(dut.clk, 2 * CPB)
    b.compare(sent)
    b.finish()


@cocotb.test(timeout_time=50, timeout_unit="ms")
async def test_rx_tolerance(dut):
    """10. The outside transmitter is 3% slow, then 3% fast. RX must still work."""
    b = Bench(dut, "test_rx_tolerance")
    await b.start(loopback=0)
    rng = random.Random(SEED + 300)
    sent = []
    await ClockCycles(dut.clk, CPB)
    for scale in (1.03, 0.97):
        for _ in range(8):
            v = rng.randrange(256)
            sent.append(v)
            await b.drive_line(v, scale=scale)
            await ClockCycles(dut.clk, 2 * CPB)
    await ClockCycles(dut.clk, 2 * CPB)
    b.compare(sent)
    b.finish()
