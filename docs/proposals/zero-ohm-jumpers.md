# Proposal: zero-ohm jumpers state a maximum resistance and a rated current instead of a tolerance

Status: APPROVED by Alf 2026-12-02; implemented in schemas/resistor.json, landed together with the 124 live zero-ohm rows fixed.
Context: ABT #2706. The digitised TI reference designs use 0 Ω jumpers (Vishay CRCW08050000Z0EA,
Panasonic ERJ-8GEY0R00V). They cannot be stored today: RAS `electrical` requires `resistance`,
`tolerance` and `powerRating`, and a jumper's datasheet prints neither a tolerance nor, usually, a power
rating. It prints a maximum resistance (Vishay CRCW: "Zero-ohm resistor: R_max = 20 mΩ") and a rated
current ("I_max at 70 °C = 2.0 A"). The Panasonic jumper was quarantined for this reason, and the
gate refused the Vishay candidate for the same one.

## Change (RAS only)

1. Two new optional `electrical` fields:
   - `maximumResistance` (Ω): the printed upper bound of a jumper's resistance.
   - `ratedCurrent` (A): the printed maximum continuous current. Add `ratedCurrentTemperature` (°C) only
     if RAS already uses that pattern (it has `powerRatingTemperature`), so the 70 °C condition is kept.
2. A jumper is `resistance: 0`. For it, `tolerance` and `powerRating` are NOT required, and
   `maximumResistance` + `ratedCurrent` ARE required. For `resistance > 0` nothing changes:
   `tolerance` and `powerRating` stay required, and `maximumResistance` / `ratedCurrent` are not allowed,
   so no other resistor can drift into the jumper shape.
3. Docs: one paragraph, with the CRCW example. Tests: a jumper validates; a jumper without
   `maximumResistance` fails; a 10 kΩ part without tolerance still fails; `maximumResistance` on a
   10 kΩ part fails. Each test is revert-checked.

No PEAS change; no other family affected.

## Data and simulation, if approved

- Add CRCW08050000Z0EA from its sheet. Restore ERJ-8GEY0R00V from quarantine with the jumper fields
  read from its sheet.
- Kirchhoff's RAS converter must emit a jumper. Recommendation: a resistor at `maximumResistance`,
  the worst case the sheet guarantees, never a made-up small value. That is a Kirchhoff ticket after
  the schema lands.
