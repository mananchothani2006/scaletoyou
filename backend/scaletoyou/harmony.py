"""Harmonic interval awareness and consonant-interval snapping.

Because `instrumental.wav` stays strictly in the original key while the visual
vocal curve shifts by `delta_s`, this module labels the musical interval of
`delta_s` and provides one-click snapping to the nearest consonant interval.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

INTERVAL_NAMES_MOD12: dict[int, str] = {
    0: "Unison",
    1: "Minor 2nd",
    2: "Major 2nd",
    3: "Minor 3rd",
    4: "Major 3rd",
    5: "Perfect 4th",
    6: "Tritone",
    7: "Perfect 5th",
    8: "Minor 6th",
    9: "Major 6th",
    10: "Minor 7th",
    11: "Major 7th",
}

# Consonant shifts relative to an unshifted backing track:
# Unison (0), Octaves (±12, ±24), and Perfect 4ths/5ths (±5, ±7, ±17, ±19)
CONSONANT_SHIFTS: tuple[int, ...] = (
    -24, -19, -17, -12, -7, -5, 0, 5, 7, 12, 17, 19, 24
)

ZERO_CLASH_MOD12: frozenset[int] = frozenset({0})
CONSONANT_HARMONY_MOD12: frozenset[int] = frozenset({5, 7})
THIRDS_SIXTHS_MOD12: frozenset[int] = frozenset({3, 4, 8, 9})


def format_interval_name(semitones: int) -> str:
    """Return a human-readable musical interval name for an integer semitone offset."""
    if semitones == 0:
        return "Unison (Original Key)"

    abs_s = abs(semitones)
    octaves, rem = divmod(abs_s, 12)

    if octaves == 0:
        base = INTERVAL_NAMES_MOD12[rem]
    elif rem == 0:
        base = "Octave" if octaves == 1 else f"{octaves} Octaves"
    else:
        oct_label = "Octave" if octaves == 1 else f"{octaves} Octaves"
        base = f"{oct_label} + {INTERVAL_NAMES_MOD12[rem]}"

    direction = "up" if semitones > 0 else "down"
    return f"{base} ({direction})"


def snap_to_consonant(delta_s: float) -> int:
    """Return the nearest consonant semitone shift (unison, octave, P4, or P5)."""
    return min(CONSONANT_SHIFTS, key=lambda c: (abs(c - delta_s), abs(c)))


@dataclass(frozen=True)
class HarmonicAnalysis:
    """Harmonic compatibility summary for a vocal curve shift `delta_s`."""

    delta_s: float
    nearest_int_semitones: int
    is_fractional: bool
    interval_name: str
    compatibility: str  # "zero_clash" | "consonant_harmony" | "thirds_sixths" | "custom_offset"
    badge_label: str
    description: str
    nearest_consonant_shift: int
    snap_distance: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_interval(delta_s: float) -> HarmonicAnalysis:
    """Analyze the harmonic relationship between shifted vocal curve and unshifted backing."""
    rounded_delta = round(float(delta_s), 2)
    nearest_int = int(round(rounded_delta))
    is_fractional = abs(rounded_delta - nearest_int) > 0.05
    interval_name = format_interval_name(nearest_int)
    nearest_consonant = snap_to_consonant(rounded_delta)
    snap_dist = round(nearest_consonant - rounded_delta, 2)

    mod12 = abs(nearest_int) % 12

    if is_fractional:
        compatibility = "custom_offset"
        badge_label = f"{rounded_delta:+.2f} st · Custom Micro-Offset"
        description = (
            "Exact fractional comfort offset. Best with the guide synth or unplugged; "
            f"snap to {nearest_consonant:+d} st ({format_interval_name(nearest_consonant)}) for zero clash."
        )
    elif mod12 in ZERO_CLASH_MOD12:
        compatibility = "zero_clash"
        badge_label = f"{nearest_int:+d} st · {interval_name}"
        description = (
            "Zero harmonic clash — exact same pitch classes as the unshifted karaoke track."
        )
    elif mod12 in CONSONANT_HARMONY_MOD12:
        compatibility = "consonant_harmony"
        badge_label = f"{nearest_int:+d} st · {interval_name}"
        description = (
            "Consonant vocal harmony interval over the unshifted instrumental track."
        )
    elif mod12 in THIRDS_SIXTHS_MOD12:
        compatibility = "thirds_sixths"
        badge_label = f"{nearest_int:+d} st · {interval_name}"
        description = (
            "Diatonic-style harmony interval (3rd/6th); fits many chords, or snap to "
            f"{nearest_consonant:+d} st for guaranteed consonance."
        )
    else:
        compatibility = "custom_offset"
        badge_label = f"{nearest_int:+d} st · {interval_name}"
        description = (
            "Custom comfort-range offset. Great for unplugged guitar with transposition; "
            f"snap to {nearest_consonant:+d} st ({format_interval_name(nearest_consonant)}) over karaoke."
        )

    return HarmonicAnalysis(
        delta_s=rounded_delta,
        nearest_int_semitones=nearest_int,
        is_fractional=is_fractional,
        interval_name=interval_name,
        compatibility=compatibility,
        badge_label=badge_label,
        description=description,
        nearest_consonant_shift=nearest_consonant,
        snap_distance=snap_dist,
    )
