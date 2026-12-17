"""Voices as data. Values assume a male input voice; tune them in the app.

pitch / formant: semitones. layer: optional [pitch, formant, mix], a second shifted copy mixed in (Omen's ghost).
fx: pedalboard effects run after the shift; the app shows every numeric setting of each one.
"""
from pedalboard import (Bitcrush, Chorus, Delay, Distortion, HighpassFilter, HighShelfFilter, LowpassFilter,
                        PeakFilter, Reverb)


def voice(pitch=0.0, formant=0.0, fx=(), layer=None, group="Basic"):
    return {"pitch": pitch, "formant": formant, "fx": list(fx), "layer": layer, "group": group}


def ai_voice(model, index="", fx=()):
    """An RVC model voice (added in the app). pitch = RVC transpose in semitones (+12 for a male voice into a
    female model); index_rate = how strongly to pull towards the model's .index; f0 = pitch tracker;
    block = seconds per conversion step; slack = seconds of safety buffer against gaps."""
    p = voice(fx=fx, group="AI")
    p.update(model=model, index=index, index_rate=0.5, f0="rmvpe", block=0.06, slack=0.03)
    return p


PRESETS = {
    "Normal": voice(),
    "Child": voice(7, 5, [HighShelfFilter(cutoff_frequency_hz=3000, gain_db=3)]),
    "Girl": voice(6, 4, [HighShelfFilter(cutoff_frequency_hz=6000, gain_db=3)]),
    "Woman": voice(4, 2.5, [HighShelfFilter(cutoff_frequency_hz=5000, gain_db=2)]),
    "Old man": voice(-2, -1, [Chorus(rate_hz=6, depth=0.1, centre_delay_ms=3, feedback=0, mix=0.4),
                              LowpassFilter(cutoff_frequency_hz=7000), Distortion(drive_db=4)]),
    "Deep / Demon": voice(-6, -4, [Distortion(drive_db=10), Reverb(room_size=0.6, wet_level=0.25, dry_level=0.8)]),
    "Robot": voice(0, 0, [Delay(delay_seconds=0.008, feedback=0.6, mix=0.5), Bitcrush(bit_depth=8)]),

    # Phase 2: effect chains inspired by Valorant agents (not voice clones; that's Phase 4)
    "Omen": voice(-4, -2, [LowpassFilter(cutoff_frequency_hz=5000), Distortion(drive_db=3),
                           Delay(delay_seconds=0.03, feedback=0.3, mix=0.2),
                           Reverb(room_size=0.8, wet_level=0.3, dry_level=0.8, damping=0.7)],
                  layer=[-12, -6, 0.3], group="Agents"),
    "Viper": voice(-1, -0.5, [HighpassFilter(cutoff_frequency_hz=300), LowpassFilter(cutoff_frequency_hz=3500),
                              Distortion(drive_db=3), Reverb(room_size=0.1, wet_level=0.15, dry_level=0.9)],
                   group="Agents"),
    "Cypher": voice(0, 0, [LowpassFilter(cutoff_frequency_hz=4000),
                           Chorus(rate_hz=0.8, depth=0.2, centre_delay_ms=7, feedback=0, mix=0.3)], group="Agents"),
    "Reyna": voice(5, 3, [LowpassFilter(cutoff_frequency_hz=9000), Reverb(room_size=0.5, wet_level=0.2, dry_level=0.9)],
                   layer=[-12, -6, 0.15], group="Agents"),
    "Jett": voice(6, 4, [HighShelfFilter(cutoff_frequency_hz=5000, gain_db=4)], group="Agents"),
    "Phoenix": voice(1, 0.5, [PeakFilter(cutoff_frequency_hz=3000, gain_db=4, q=1), Distortion(drive_db=3)],
                     group="Agents"),
    "Gekko": voice(3, 2, [HighShelfFilter(cutoff_frequency_hz=4000, gain_db=3)], group="Agents"),
}
