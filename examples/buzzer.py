"""A piezo buzzer playing a melody from ROM tables.

`NOTES` holds the half period of each note in microseconds (computed from its
frequency at compile time) and `SONG` is a list of (note, length in eighths)
pairs. The player toggles the buzzer pin at the note's frequency for the note's
length, with a short silence between notes so repeated notes are heard apart.

    py2verilog compile examples/buzzer.py -o buzzer.v
    py2verilog pins examples/buzzer.py -o basys3.xdc    # buzzer on Pmod JB 1
"""

from py2verilog import Bool, Input, Module, Output, Param, Reg, UInt, clog2, comb, pin, seq

#           rest  C4   D4   E4   F4   G4   A4   B4   C5
NOTE_HZ = (0, 262, 294, 330, 349, 392, 440, 494, 523)
NOTES = tuple(500_000 // hz if hz else 0 for hz in NOTE_HZ)  # half periods in microseconds
REST, C4, D4, E4, F4, G4, A4, B4, C5 = range(9)

# "Twinkle, Twinkle, Little Star": (note, eighths)
SONG = (
    (C4, 2), (C4, 2), (G4, 2), (G4, 2), (A4, 2), (A4, 2), (G4, 4),
    (F4, 2), (F4, 2), (E4, 2), (E4, 2), (D4, 2), (D4, 2), (C4, 4),
    (G4, 2), (G4, 2), (F4, 2), (F4, 2), (E4, 2), (E4, 2), (D4, 4),
    (G4, 2), (G4, 2), (F4, 2), (F4, 2), (E4, 2), (E4, 2), (D4, 4),
    (C4, 2), (C4, 2), (G4, 2), (G4, 2), (A4, 2), (A4, 2), (G4, 4),
    (F4, 2), (F4, 2), (E4, 2), (E4, 2), (D4, 2), (D4, 2), (C4, 4),
    (REST, 8),
)  # fmt: skip
SONG_NOTES = tuple(note for note, _ in SONG)
SONG_EIGHTHS = tuple(eighths for _, eighths in SONG)


class MelodyPlayer(Module):
    CYCLES_PER_US: Param = 100  # 100 MHz
    EIGHTH_US: Param = 125_000  # an eighth note lasts 125 ms (120 beats per minute)
    GAP_US: Param = 20_000  # silence at the end of every note

    play: Input[Bool]  # hold high to play (the song loops)
    buzzer: Output[Bool] = 0

    prescale: Reg[UInt[clog2(CYCLES_PER_US)]] = 0
    tone: Reg[UInt[11]] = 0  # microseconds into the current half period
    elapsed: Reg[UInt[clog2(8 * EIGHTH_US + 1)]] = 0  # microseconds into the note
    index: Reg[UInt[clog2(len(SONG))]] = 0

    @seq
    def run(self):
        if self.prescale != self.CYCLES_PER_US - 1:
            self.prescale = self.prescale + 1
        else:
            self.prescale = 0
            note = SONG_NOTES[self.index]
            half = NOTES[note]
            length = SONG_EIGHTHS[self.index] * self.EIGHTH_US
            sounding = self.play and half != 0 and self.elapsed < length - self.GAP_US
            if self.tone >= half - 1:
                self.tone = 0
                self.buzzer = sounding and not self.buzzer
            else:
                self.tone = self.tone + 1
                if not sounding:
                    self.buzzer = 0
            if not self.play:
                self.elapsed = 0
                self.index = 0
            elif self.elapsed == length - 1:
                self.elapsed = 0
                self.tone = 0
                self.index = 0 if self.index == len(SONG) - 1 else self.index + 1
            else:
                self.elapsed = self.elapsed + 1


class Jukebox(Module):
    sw: Input[Bool]
    buzzer: Output[Bool]
    led: Output[Bool]

    @comb
    def wiring(self):
        self.buzzer = MelodyPlayer(play=self.sw)
        self.led = self.sw


PINS = {
    "clk": pin("W5", clock_mhz=100),
    "rst": pin("U18"),
    "sw": pin("V17"),
    "buzzer": pin("A14"),  # Pmod JB 1
    "led": pin("U16"),
}
PINS_IO = "LVCMOS33"
