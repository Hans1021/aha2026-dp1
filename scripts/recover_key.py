#!/usr/bin/env python3
"""Recover the fixed key and 32-bit cipher from recovered_pins.v.

Python standard library only. The reference pair is used only for
verification. Key extraction uses RAM addresses from recovered logic.
"""
import argparse
import heapq
import re
from collections import defaultdict
from pathlib import Path

PINS = ("pin_36", "pin_25", "pin_28", "pin_32", "pin_34", "pin_27")
TOKEN = re.compile(r"1'b[01]|n\d+|pin_\d+|[!?():]")
IDENT = re.compile(r"n\d+|pin_\d+")


def expression(source):
    """Translate restricted one-bit Verilog expressions into Python."""
    tokens = TOKEN.findall(source)
    if "".join(tokens) != re.sub(r"\s+", "", source):
        raise ValueError("Unexpected Verilog operator: " + source)
    pos = 0

    def atom():
        nonlocal pos
        t = tokens[pos]
        pos += 1
        if t == "!":
            return "(not " + atom() + ")"
        if t == "(":
            result = ternary()
            if tokens[pos] != ")":
                raise ValueError(source)
            pos += 1
            return result
        if t in ("1'b0", "1'b1"):
            return t[-1]
        if not IDENT.fullmatch(t):
            raise ValueError(t)
        return t

    def ternary():
        nonlocal pos
        condition = atom()
        if pos < len(tokens) and tokens[pos] == "?":
            pos += 1
            yes = ternary()
            if tokens[pos] != ":":
                raise ValueError(source)
            pos += 1
            no = ternary()
            return "(" + yes + " if " + condition + " else " + no + ")"
        return condition

    result = ternary()
    if pos != len(tokens):
        raise ValueError(source)
    return result


def bit(token, values):
    if token in ("1'b0", "1'b1"):
        return int(token[-1])
    return int(values[token])


def rol1(x):
    return ((x << 1) | (x >> 7)) & 255


def ror1(x):
    return ((x >> 1) | ((x & 1) << 7)) & 255


def transpose_byte(x):
    """Reverse the three-bit index of each bit position."""
    return sum(
        ((x >> i) & 1) << int(f"{i:03b}"[::-1], 2)
        for i in range(8)
    )


def pack(bs):
    return sum((b & 255) << (8 * i) for i, b in enumerate(bs))


def unpack(word):
    return [(word >> (8 * i)) & 255 for i in range(4)]


class RecoveredHardware:
    """Functional evaluator for recovered LUTs, flip-flops, and ROMs."""

    def __init__(self, path):
        source = Path(path).read_text(encoding="utf-8")
        clean = re.sub(r"/\*.*?\*/", "", source, flags=re.S)

        assigns = {
            n: expression(e)
            for n, e in re.findall(
                r"\bassign (\w+)\s*=\s*(.*?);", clean, re.S
            )
        }

        self.registers = {
            n: int(val)
            for statement in re.findall(r"\breg\s+[^;]+;", clean)
            for n, val in re.findall(
                r"\b(n\d+|pin_\d+)\s*=\s*([01])", statement
            )
        }

        self.ff = []
        for statement in re.findall(
            r"always\s*@\(posedge pin_36\).*?;", clean, re.S
        ):
            match = re.search(
                r"(?:if\s*\((.*?)\)\s*)?(\w+)\s*<=\s*(.*?);",
                statement, re.S
            )
            if not match:
                raise ValueError("Unknown flip-flop syntax")
            en, name, rhs = match.groups()
            self.ff.append((
                expression(en or "1'b1"),
                name,
                expression(rhs)
            ))

        if len(self.ff) != len(self.registers):
            raise ValueError("Unexpected recovered register structure")

        # Parse the four initialized iCE40 block RAMs.
        self.rams = []
        for match in re.finditer(
            r"SB_RAM40_4K\s*#\((.*?)\)\s*(\w+)\s*\((.*?)\);",
            source, re.S
        ):
            parameters, name, connections = match.groups()

            contents = {
                int(index, 16): int(digits, 16)
                for index, digits in re.findall(
                    r"\.INIT_([0-9A-F])\(256'h([0-9a-fA-F]+)\)",
                    parameters
                )
            }
            if len(contents) != 16:
                raise ValueError("Incomplete RAM initialization")

            def wire_vector(field):
                match = re.search(
                    r"\." + field + r"\(\{(.*?)\}\)",
                    connections, re.S
                )
                if not match:
                    raise ValueError("Missing RAM port " + field)
                return [x.strip() for x in match.group(1).split(",")]

            def scalar(field):
                match = re.search(
                    r"\." + field + r"\((\w+)\)",
                    connections
                )
                if not match:
                    raise ValueError("Missing RAM control " + field)
                return match.group(1)

            self.rams.append({
                "name": name,
                "init": contents,
                "address": wire_vector("RADDR"),
                "data": wire_vector("RDATA"),
                "read_enable": scalar("RCLKE"),
                "write_enable": scalar("WCLKE"),
            })

        # Yosys may change instance ordering; coordinates preserve order.
        self.rams.sort(
            key=lambda r: tuple(
                int(x) for x in r["name"].split("_")[-2:]
            )
        )

        if len(self.rams) != 4:
            raise ValueError("Expected four substitution ROMs")

        images = [ram["init"] for ram in self.rams]
        if any(mem != images[0] for mem in images):
            raise ValueError("Substitution ROM images are not identical")

        # Topologically sort the recovered combinational network.
        rom_bits = {
            n for r in self.rams for n in r["data"]
            if IDENT.fullmatch(n)
        }
        inputs = set(PINS) | set(self.registers) | rom_bits

        needed = {
            lhs: set(IDENT.findall(rhs)) - inputs
            for lhs, rhs in assigns.items()
        }

        for lhs, deps in needed.items():
            if not deps <= assigns.keys():
                raise ValueError("Undriven net in " + lhs)

        backedges = defaultdict(list)
        for lhs, deps in needed.items():
            for dep in deps:
                backedges[dep].append(lhs)

        ready = [lhs for lhs, deps in needed.items() if not deps]
        heapq.heapify(ready)
        order = []

        while ready:
            lhs = heapq.heappop(ready)
            order.append(lhs)
            for other in backedges[lhs]:
                needed[other].remove(lhs)
                if not needed[other]:
                    heapq.heappush(ready, other)

        if len(order) != len(assigns):
            raise ValueError("Combinational cycle detected")

        # Compile the checked, single-pass boolean logic evaluator.
        # The parser above accepts only the restricted Verilog syntax.
        names = sorted(inputs)
        used = set(PINS) | {"pin_31", "pin_38"}

        used.update(
            n for ram in self.rams for n in ram["address"]
            if IDENT.fullmatch(n)
        )
        used.update(r["read_enable"] for r in self.rams)
        used.update(r["write_enable"] for r in self.rams)

        for en, target, rhs in self.ff:
            used.update(IDENT.findall(en + " " + rhs))

        statements = ["def evaluate(v):"]
        statements += [
            f"    {n} = v[{n!r}]" for n in names
        ]
        statements += [
            f"    {lhs} = {assigns[lhs]}" for lhs in order
        ]
        statements += [
            "    return {" + ", ".join(
                f"{n!r}: {n}" for n in sorted(used)
            ) + "}"
        ]

        scope = {}
        exec(
            compile(
                "\n".join(statements),
                "<recovered LUT logic>", "exec"
            ),
            {"__builtins__": {}},
            scope
        )
        self.evaluate = scope["evaluate"]

        self.ff = [
            (
                compile(en, "<FF enable>", "eval"),
                name,
                compile(rhs, "<FF input>", "eval")
            )
            for en, name, rhs in self.ff
        ]

        self.initial = {
            **dict.fromkeys(names, 0),
            **self.registers
        }
        self.state = self.initial.copy()

    def logic(self):
        return self.evaluate(self.state)

    def address(self, ram, signals=None):
        signals = signals or self.logic()
        physical = sum(
            bit(t, signals) << i
            for i, t in enumerate(reversed(ram["address"]))
        )

        if physical & ~0x17f or physical & 0x80:
            raise ValueError("Unexpected RAM address layout")

        # READ_MODE=1: bit 8 selects the physical byte lane.
        return (((physical >> 8) & 1) << 7) | (physical & 127)

    def rom_byte(self, ram, index):
        # Each physical word has interleaved 8-bit data lanes.
        word_index = index & 127
        word = (
            ram["init"][word_index // 16]
            >> (16 * (word_index % 16))
        ) & 65535
        lane = index >> 7

        return sum(
            ((word >> (2 * j + lane)) & 1) << j
            for j in range(8)
        )

    def clock(self, **pins):
        self.state.update(pins)
        old = self.logic()
        changes = {}

        # Simultaneous flip-flop updates.
        for enabled, name, data in self.ff:
            if eval(enabled, {"__builtins__": {}}, old):
                changes[name] = int(bool(
                    eval(data, {"__builtins__": {}}, old)
                ))

        # Synchronous ROM reads.
        for ram in self.rams:
            if bit(ram["write_enable"], old):
                raise ValueError("Unexpected ROM write")

            if bit(ram["read_enable"], old):
                value = self.rom_byte(
                    ram, self.address(ram, old)
                )
                for i, pin in enumerate(reversed(ram["data"])):
                    if IDENT.fullmatch(pin):
                        changes[pin] = (value >> (i // 2)) & 1

        self.state.update(changes)
        return self.logic()

    def reset(self, decrypt=False):
        self.state = self.initial.copy()
        self.pins = {
            "pin_36": 0,
            "pin_25": int(decrypt),
            "pin_28": 1,
            "pin_32": 0,
            "pin_34": 0,
            "pin_27": 0
        }

        self.clock(**self.pins)
        self.pins["pin_34"] = 1
        self.clock(**self.pins)

    def transfer(self, word):
        self.pins["pin_28"] = 0
        readback = 0

        for i in range(31, -1, -1):
            self.pins["pin_32"] = (word >> i) & 1

            # MISO is registered; sample after the rising edge.
            v = self.clock(**self.pins)
            readback = (
                (readback << 1) | int(v["pin_31"])
            )

        self.pins["pin_28"] = 1
        return readback

    def run(self, word, decrypt=False):
        self.reset(decrypt)
        self.transfer(word)

        self.pins["pin_27"] = 1
        states = []

        for _ in range(8):
            state = self.clock(**self.pins)
            states.append(int(state["pin_38"]))
            self.pins["pin_27"] = 0

        if not states[0] or states[-1]:
            raise ValueError(
                "Unexpected BUSY timing: " + str(states)
            )

        return self.transfer(word)


def sbox_from_ram(hardware):
    """Recover the natural AES S-box indexing and bit ordering."""
    ram = hardware.rams[0]
    return [
        transpose_byte(hardware.rom_byte(ram, ror1(x)))
        for x in range(256)
    ]


def aes_sbox_expected():
    """Independently construct the AES S-box using GF(2^8)."""

    def multiply(a, b):
        c = 0
        for _ in range(8):
            if b & 1:
                c ^= a
            a = (
                (a << 1) ^ (0x1b if a & 0x80 else 0)
            ) & 255
            b >>= 1
        return c

    def power(a, n):
        result = 1
        while n:
            if n & 1:
                result = multiply(result, a)
            a = multiply(a, a)
            n >>= 1
        return result

    def rotate(x, n):
        return ((x << n) | (x >> (8 - n))) & 255

    table = []
    for x in range(256):
        inv = power(x, 254) if x else 0
        table.append(
            inv
            ^ rotate(inv, 1)
            ^ rotate(inv, 2)
            ^ rotate(inv, 3)
            ^ rotate(inv, 4)
            ^ 0x63
        )
    return table


def recover_key(hardware):
    """Read the initial round's masks without guessing a key."""
    hardware.reset(decrypt=False)
    hardware.transfer(0)

    # Immediately before START, RAM addresses contain fixed
    # masks XORed with the zero plaintext.
    signals = hardware.logic()
    masks = [
        hardware.address(ram, signals)
        for ram in hardware.rams
    ]

    # Undo the recovered right-rotation on the address bits.
    key_bytes = [rol1(x) for x in masks]
    return pack(key_bytes), masks


def encrypt(plaintext, key, sbox):
    x, k = unpack(plaintext), unpack(key)

    for _ in range(4):
        substituted = [
            sbox[x[i] ^ k[i]] for i in range(4)
        ]
        x = [
            substituted[(i - 1) % 4] for i in range(4)
        ]

    return pack(x)


def decrypt(ciphertext, key, sbox):
    inverse = [0] * 256
    for i, value in enumerate(sbox):
        inverse[value] = i

    x, k = unpack(ciphertext), unpack(key)

    for _ in range(4):
        x = [
            inverse[x[(i + 1) % 4]] ^ k[i]
            for i in range(4)
        ]

    return pack(x)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "netlist", nargs="?",
        default="recovered_pins.v"
    )
    args = parser.parse_args()

    hw = RecoveredHardware(args.netlist)
    table = sbox_from_ram(hw)

    if sorted(table) != list(range(256)):
        raise AssertionError("S-box is not bijective")

    if table != aes_sbox_expected():
        raise AssertionError("ROM does not contain the AES S-box")

    print("4 identical ROMs; all 256 S-box values match AES")

    key, masks = recover_key(hw)

    print(
        "Recovered physical address masks (low byte first):",
        " ".join(f"{v:02X}" for v in masks)
    )
    print(f"Recovered fixed key: 0x{key:08X}")

    # Independently verify the first-round key/address relationship.
    for position in range(32):
        plaintext = 1 << position

        hw.reset(decrypt=False)
        hw.transfer(plaintext)

        actual = [
            hw.address(ram) for ram in hw.rams
        ]
        expected = [
            ror1(x) ^ mask
            for x, mask in zip(unpack(plaintext), masks)
        ]

        assert actual == expected, (
            position, actual, expected
        )

    print("32 one-hot input probes confirm the key/address mapping")

    checks = [
        0x59C359C3,
        0,
        1,
        0x100,
        0x10000,
        0x01000000,
        0xffffffff,
        0x01234567,
        0xdeadbeef
    ]

    for plaintext in checks:
        result = encrypt(plaintext, key, table)

        assert decrypt(result, key, table) == plaintext

        # Compare the compact cipher with the full netlist.
        gate_result = hw.run(plaintext)
        assert result == gate_result, (
            hex(plaintext), hex(result), hex(gate_result)
        )

        # Also exercise the hardware's decryption mode.
        recovered = hw.run(result, decrypt=True)
        assert recovered == plaintext, (
            hex(result), hex(recovered)
        )

        print(
            f"0x{plaintext:08X} -> "
            f"0x{result:08X} -> "
            f"0x{recovered:08X} [PASS]"
        )

    # The published pair is an assertion, not the source of the key.
    assert encrypt(0x59C359C3, key, table) == 0x9CD84392

    print("Reference pair and all structural-model checks: PASS")


if __name__ == "__main__":
    main()
