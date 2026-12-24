#!/usr/bin/env python3
"""Writes a Virtual Boy program for the tests: a cartridge of 1024 bytes that
this script assembles itself, so the tests have a game they may carry
anywhere (a public CI runner has no game and may be given none).

The program counts in a loop and copies what it reads of the pad into the
console's RAM, where the tests look:

    WRAM + 0   a 32-bit counter, one more each time round the loop
    WRAM + 4   the pad's low byte  (register 0x02000010)
    WRAM + 5   the pad's high byte (register 0x02000014)

It draws nothing by default: the picture stays black. What it proves is that
the processor runs, that the pad reaches the game, and that the game's reads
of the pad are seen (a frame with a read is not a lag frame).

usage: make-vb-program.py <out.vb> [--no-pad] [--affine-param-base HEX] [--timer-20us]

--no-pad leaves the two reads of the pad out, for the test that every frame
of such a program is counted as a lag frame.

--affine-param-base HEX draws an affine world whose PARAM_BASE is HEX (for
example 0x93a0 or 0x93a8) over two distinct tiles, with different affine
parameter entries at 0x93a0 (Tile 1) and 0x93a8 (Tile 2).

--timer-20us enables the Virtual Boy hardware timer in 20 us mode (T-Clk-Sel
set) from 0xFFFF and writes its current 16-bit countdown to WRAM + 8.
"""
import struct
import sys

R0, WRAM, IO, COUNT, PAD, ROM, LOOP, TMP, BASE = 0, 1, 2, 3, 4, 5, 6, 7, 8


def fmt(op, reg2, low5):
    return struct.pack("<H", (op << 10) | (reg2 << 5) | low5)


def movhi(imm, reg1, reg2):      # reg2 = reg1 + (imm << 16)
    return fmt(0b101111, reg2, reg1) + struct.pack("<H", imm & 0xFFFF)


def movea(imm, reg1, reg2):      # reg2 = reg1 + sign_extend(imm)
    return fmt(0b101000, reg2, reg1) + struct.pack("<H", imm & 0xFFFF)


def ori(imm, reg1, reg2):        # reg2 = reg1 | zero_extend(imm)
    return fmt(0b101100, reg2, reg1) + struct.pack("<H", imm & 0xFFFF)


def add_imm(imm5, reg2):         # reg2 += imm5
    return fmt(0b010001, reg2, imm5)


def st_w(reg2, disp, reg1):      # [reg1 + disp] = reg2, 32 bits
    return fmt(0b110111, reg2, reg1) + struct.pack("<H", disp & 0xFFFF)


def st_h(reg2, disp, reg1):      # [reg1 + disp] = reg2, 16 bits
    return fmt(0b110101, reg2, reg1) + struct.pack("<H", disp & 0xFFFF)


def st_b(reg2, disp, reg1):      # [reg1 + disp] = reg2, 8 bits
    return fmt(0b110100, reg2, reg1) + struct.pack("<H", disp & 0xFFFF)


def ld_b(disp, reg1, reg2):      # reg2 = [reg1 + disp], 8 bits
    return fmt(0b110000, reg2, reg1) + struct.pack("<H", disp & 0xFFFF)


def jmp(reg1):                   # go to the address in reg1
    return fmt(0b000110, 0, reg1)


def write_h(addr, val):
    """Store 16-bit val at 32-bit address addr."""
    hi = ((addr + 0x8000) >> 16) & 0xFFFF
    lo = addr & 0xFFFF
    return movhi(hi, R0, BASE) + ori(val, R0, TMP) + st_h(TMP, lo, BASE)


def affine_setup(param_base):
    """Set up VIP tiles, BGMap, affine tables at 0x93a0 and 0x93a8, and World 31."""
    code = bytearray()
    # Tile 1 (0x00078010): all pixels = 1; Tile 2 (0x00078020): all pixels = 3
    for row in range(8):
        code += write_h(0x00078010 + row * 2, 0x5555)
        code += write_h(0x00078020 + row * 2, 0xFFFF)
    # BGMap 0: cell (0,0) = Tile 1, cell (1,0) = Tile 2
    code += write_h(0x00020000, 0x0001)
    code += write_h(0x00020002, 0x0002)
    # Affine parameter entry at even 16-byte base 0x93A0 (DRAM byte 0x12740 -> 0x32740): mx = 0 (Tile 1)
    code += write_h(0x00032740, 0x0000)  # mx = 0.0
    code += write_h(0x00032742, 0x0000)  # mp = 0
    code += write_h(0x00032744, 0x0000)  # my = 0.0
    code += write_h(0x00032746, 0x0200)  # dx = 1.0 (1 << 9)
    code += write_h(0x00032748, 0x0000)  # dy = 0
    # Affine parameter entry at odd 16-byte base 0x93A8 (DRAM byte 0x12750 -> 0x32750): mx = 8.0 (Tile 2)
    code += write_h(0x00032750, 0x0040)  # mx = 8 << 3 (pixel 8 = Tile 2)
    code += write_h(0x00032752, 0x0000)  # mp = 0
    code += write_h(0x00032754, 0x0000)  # my = 0.0
    code += write_h(0x00032756, 0x0200)  # dx = 1.0 (1 << 9)
    code += write_h(0x00032758, 0x0000)  # dy = 0
    # World 31 (0x0003DBE0): LON | RON | BGM_AFFINE (0xE000), 8x1 window, PARAM_BASE = param_base
    code += write_h(0x0003DBE0, 0xE000)
    code += write_h(0x0003DBEE, 0x0007)  # window_width = 7 (8 pixels)
    code += write_h(0x0003DBF0, 0x0000)  # window_height = 0 (row 0)
    code += write_h(0x0003DBF2, param_base)
    # World 30 (0x0003DBC0): END
    code += write_h(0x0003DBC0, 0x0040)
    # VIP brightness, palette, display and drawing enable
    code += write_h(0x0005F824, 0x0020)  # BRTA
    code += write_h(0x0005F826, 0x0040)  # BRTB
    code += write_h(0x0005F828, 0x0020)  # BRTC
    code += write_h(0x0005F860, 0x00E4)  # GPLT0: 1->1, 2->2, 3->3
    code += write_h(0x0005F822, 0x0302)  # DPCTRL: SYNCE | RE | DISP
    code += write_h(0x0005F842, 0x0002)  # XPCTRL: XP_EN
    return bytes(code)


def main():
    args = sys.argv[2:]
    no_pad = "--no-pad" in args
    timer_20us = "--timer-20us" in args
    affine_base = None
    if "--affine-param-base" in args:
        i = args.index("--affine-param-base")
        affine_base = int(args[i + 1], 0)

    size = 2048 if affine_base is not None else 1024
    start = movhi(0x0500, R0, WRAM) + movhi(0x0200, R0, IO) + movhi(0x0700, R0, ROM)
    if affine_base is not None:
        start += affine_setup(affine_base)
    if timer_20us:
        # Reload 0xFFFF and start the 20 us timer (TC_TENABLE | TC_TCLKSEL = 0x11)
        start += ori(0xFF, R0, TMP) + st_b(TMP, 0x18, IO) + st_b(TMP, 0x1C, IO)
        start += ori(0x11, R0, TMP) + st_b(TMP, 0x20, IO)
    start += movea(len(start) + 4, ROM, LOOP)      # the loop begins after this instruction
    loop = add_imm(1, COUNT) + st_w(COUNT, 0, WRAM)
    if not no_pad:
        loop += ld_b(0x10, IO, PAD) + st_b(PAD, 4, WRAM) + ld_b(0x14, IO, PAD) + st_b(PAD, 5, WRAM)
    if timer_20us:
        loop += ld_b(0x18, IO, PAD) + st_b(PAD, 8, WRAM) + ld_b(0x1C, IO, PAD) + st_b(PAD, 9, WRAM)
    loop += jmp(LOOP)
    # the processor starts at 0xFFFFFFF0, the cartridge's last 16 bytes
    vector = movhi(0x0700, R0, ROM) + jmp(ROM)
    rom = bytearray(size)
    rom[0:len(start + loop)] = start + loop
    rom[size - 16:size - 16 + len(vector)] = vector
    with open(sys.argv[1], "wb") as f:
        f.write(rom)


if __name__ == "__main__":
    main()
