"""Validation tests for the RAS schemas.

Run with:   pytest tests/
or:         python3 -m pytest tests/test_schemas.py -v

Covers:
  * every RAS schema parses and passes Draft 2020-12 meta-validation
  * cross-document $refs resolve (RAS + PEAS schemas registered)
  * the canonical examples (resistor, shunt, varistor, thermistor, potentiometer) validate
  * negative cases:
      - top-level oneOf (must have exactly one of
        resistor/varistor/thermistor/potentiometer)
      - a fixed resistor must NOT validate as a potentiometer
      - manufacturerInfo / electrical required
      - per-type required electrical fields
      - additionalProperties: false enforced
      - dimensionWithTolerance shape
      - designRequirements deviceType discriminator
"""

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

REPO = Path(__file__).resolve().parents[1]
SCHEMA_DIR = REPO / "schemas"
EXAMPLES_DIR = REPO / "examples"
PEAS_SCHEMA_DIR = REPO.parent / "PEAS" / "schemas"

RAS_SCHEMA_FILES = [
    "RAS.json",
    "inputs.json",
    "outputs.json",
    "utils.json",
    "resistor.json",
    "varistor.json",
    "thermistor.json",
    "potentiometer.json",
    "inputs/designRequirements.json",
]


def _load(path: Path):
    return json.loads(path.read_text())


@pytest.fixture(scope="session")
def schemas():
    out = {}
    for rel in RAS_SCHEMA_FILES:
        s = _load(SCHEMA_DIR / rel)
        out[s["$id"]] = s
    for path in PEAS_SCHEMA_DIR.rglob("*.json"):
        s = _load(path)
        out[s["$id"]] = s
    return out


@pytest.fixture(scope="session")
def registry(schemas):
    resources = [
        (sid, Resource(contents=s, specification=DRAFT202012))
        for sid, s in schemas.items()
    ]
    return Registry().with_resources(resources)


@pytest.fixture(scope="session")
def ras_validator(schemas, registry):
    return Draft202012Validator(
        schemas["https://psma.com/ras/RAS.json"],
        registry=registry,
    )


@pytest.fixture
def resistor_doc():
    return _load(EXAMPLES_DIR / "01_resistor_crcw0603.json")


@pytest.fixture
def shunt_doc():
    return _load(EXAMPLES_DIR / "02_shunt_resistor_wsk2512.json")


@pytest.fixture
def varistor_doc():
    return _load(EXAMPLES_DIR / "03_varistor_b72214.json")


@pytest.fixture
def thermistor_doc():
    return _load(EXAMPLES_DIR / "04_thermistor_sl22.json")


@pytest.fixture
def potentiometer_doc():
    return _load(EXAMPLES_DIR / "05_potentiometer_3296w_trimmer.json")


@pytest.fixture
def potentiometer_dual_doc():
    return _load(EXAMPLES_DIR / "06_potentiometer_te_citec_dual.json")


@pytest.fixture
def ccr_doc():
    return _load(EXAMPLES_DIR / "07_resistor_te_ccr2_10k.json")


def assert_valid(validator, doc):
    errs = sorted(validator.iter_errors(doc), key=lambda e: list(e.path))
    assert not errs, "expected valid, got errors:\n" + "\n".join(
        f"  - {e.message} @ {list(e.absolute_path)}" for e in errs
    )


def assert_invalid(validator, doc):
    errs = list(validator.iter_errors(doc))
    assert errs, "expected invalid, got no errors"


# ---------------------------------------------------------------------------
# Schema-level tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("rel", RAS_SCHEMA_FILES)
def test_schema_parses(rel):
    _load(SCHEMA_DIR / rel)


@pytest.mark.parametrize("rel", RAS_SCHEMA_FILES)
def test_schema_meta_valid(rel):
    Draft202012Validator.check_schema(_load(SCHEMA_DIR / rel))


# ---------------------------------------------------------------------------
# Positive examples
# ---------------------------------------------------------------------------

def test_resistor_example_validates(ras_validator, resistor_doc):
    assert_valid(ras_validator, resistor_doc)


def test_shunt_example_validates(ras_validator, shunt_doc):
    assert_valid(ras_validator, shunt_doc)


def test_varistor_example_validates(ras_validator, varistor_doc):
    assert_valid(ras_validator, varistor_doc)


def test_thermistor_example_validates(ras_validator, thermistor_doc):
    assert_valid(ras_validator, thermistor_doc)


def test_thermistor_empty_seed_validates(ras_validator, thermistor_doc):
    thermistor_doc["thermistor"] = {}
    assert_valid(ras_validator, thermistor_doc)


def test_potentiometer_example_validates(ras_validator, potentiometer_doc):
    assert_valid(ras_validator, potentiometer_doc)


def test_potentiometer_dual_gang_example_validates(ras_validator, potentiometer_dual_doc):
    assert_valid(ras_validator, potentiometer_dual_doc)


def test_potentiometer_empty_seed_validates(ras_validator, potentiometer_doc):
    potentiometer_doc["potentiometer"] = {}
    assert_valid(ras_validator, potentiometer_doc)


# ---------------------------------------------------------------------------
# Top-level oneOf
# ---------------------------------------------------------------------------

def test_missing_device_field_invalid(ras_validator, resistor_doc):
    del resistor_doc["resistor"]
    assert_invalid(ras_validator, resistor_doc)


def test_two_device_fields_invalid(ras_validator, resistor_doc, varistor_doc):
    resistor_doc["varistor"] = varistor_doc["varistor"]
    assert_invalid(ras_validator, resistor_doc)


def test_unknown_device_field_rejected(ras_validator, resistor_doc):
    # `potentiometer` became a real RAS member in 2026-09; `rheostat` is not one.
    resistor_doc["rheostat"] = resistor_doc.pop("resistor")
    assert_invalid(ras_validator, resistor_doc)


# ---------------------------------------------------------------------------
# Structural requirements
# ---------------------------------------------------------------------------

def test_inputs_required(ras_validator, resistor_doc):
    del resistor_doc["inputs"]
    assert_invalid(ras_validator, resistor_doc)


def test_outputs_must_be_array(ras_validator, resistor_doc):
    resistor_doc["outputs"] = {}
    assert_invalid(ras_validator, resistor_doc)


def test_operating_points_min_one(ras_validator, resistor_doc):
    resistor_doc["inputs"]["operatingPoints"] = []
    assert_invalid(ras_validator, resistor_doc)


# ---------------------------------------------------------------------------
# Per-type schema rules
# ---------------------------------------------------------------------------

def test_manufacturer_info_required(ras_validator, resistor_doc):
    del resistor_doc["resistor"]["manufacturerInfo"]
    assert_invalid(ras_validator, resistor_doc)


def test_datasheet_info_required(ras_validator, resistor_doc):
    del resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]
    assert_invalid(ras_validator, resistor_doc)


def test_resistor_required_electrical_fields(ras_validator, resistor_doc):
    for field in ("resistance", "tolerance", "powerRating"):
        bad = copy.deepcopy(resistor_doc)
        del bad["resistor"]["manufacturerInfo"]["datasheetInfo"]["electrical"][field]
        assert_invalid(ras_validator, bad)


def test_varistor_required_electrical_fields(ras_validator, varistor_doc):
    # energyAbsorption is deliberately NOT here: multilayer/ESD chip varistors
    # publish no Joule rating (see its description in varistor.json).
    for field in ("varistorVoltage", "clampingVoltage", "peakSurgeCurrent"):
        bad = copy.deepcopy(varistor_doc)
        del bad["varistor"]["manufacturerInfo"]["datasheetInfo"]["electrical"][field]
        assert_invalid(ras_validator, bad)


def test_varistor_energy_absorption_optional(ras_validator, varistor_doc):
    # Since 2026-12-05 example 03 itself carries no energyAbsorption: TDK prints
    # its energy only as Wmax (2 ms), stored in energyAbsorption2ms. The example
    # is therefore the energy-less (10/1000 us) varistor this test guards.
    el = varistor_doc["varistor"]["manufacturerInfo"]["datasheetInfo"]["electrical"]
    assert "energyAbsorption" not in el
    assert_valid(ras_validator, varistor_doc)


def test_part_no_device_type_property(ras_validator, resistor_doc):
    resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["part"]["deviceType"] = "resistor"
    assert_invalid(ras_validator, resistor_doc)


def test_resistor_unknown_technology_rejected(ras_validator, resistor_doc):
    resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["part"]["technology"] = "magicFilm"
    assert_invalid(ras_validator, resistor_doc)


def test_varistor_unknown_technology_rejected(ras_validator, varistor_doc):
    varistor_doc["varistor"]["manufacturerInfo"]["datasheetInfo"]["part"]["technology"] = "thinFilm"
    assert_invalid(ras_validator, varistor_doc)


def test_thermistor_required_electrical_fields(ras_validator, thermistor_doc):
    for field in ("resistanceAt25C",):
        bad = copy.deepcopy(thermistor_doc)
        del bad["thermistor"]["manufacturerInfo"]["datasheetInfo"]["electrical"][field]
        assert_invalid(ras_validator, bad)


def test_thermistor_unknown_technology_rejected(ras_validator, thermistor_doc):
    thermistor_doc["thermistor"]["manufacturerInfo"]["datasheetInfo"]["part"]["technology"] = "metalOxide"
    assert_invalid(ras_validator, thermistor_doc)


def test_thermistor_b_constant_temperatures_pair_enforced(ras_validator, thermistor_doc):
    electrical = thermistor_doc["thermistor"]["manufacturerInfo"]["datasheetInfo"]["electrical"]
    electrical["bConstantTemperatures"] = [25]
    assert_invalid(ras_validator, thermistor_doc)


def test_dimension_with_tolerance_requires_one_field(ras_validator, resistor_doc):
    resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["electrical"]["resistance"] = {}
    assert_invalid(ras_validator, resistor_doc)


def test_extra_property_rejected(ras_validator, resistor_doc):
    resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["electrical"]["bogus"] = 1
    assert_invalid(ras_validator, resistor_doc)


def test_derating_curve_amplitude_in_range(ras_validator, resistor_doc):
    resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["factors"]["powerDerating"]["amplitude"] = [1.5, 0.5]
    resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["factors"]["powerDerating"]["temperature"] = [25, 100]
    assert_invalid(ras_validator, resistor_doc)


@pytest.mark.parametrize("curve, ok", [
    ({"temperature": [70, 155], "amplitude": [1, 0]}, True),
    ({"temperature": [70, 155], "amplitude": [1, -0.1]}, False),
    ({"temperature": [70], "amplitude": [1]}, False),
    ({"amplitude": [1, 0]}, False),
    ({"temperature": [70, 155], "amplitude": [1, 0], "unit": "%"}, False)])
def test_derating_curve_is_the_peas_type(ras_validator, resistor_doc, curve, ok):
    resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["factors"]["powerDerating"] = curve
    (assert_valid if ok else assert_invalid)(ras_validator, resistor_doc)


# ---------------------------------------------------------------------------
# designRequirements discriminator
# ---------------------------------------------------------------------------

def test_design_requirements_device_type_required(ras_validator, resistor_doc):
    del resistor_doc["inputs"]["designRequirements"]["deviceType"]
    assert_invalid(ras_validator, resistor_doc)


def test_design_requirements_resistor_requires_resistance(ras_validator, resistor_doc):
    del resistor_doc["inputs"]["designRequirements"]["resistance"]
    assert_invalid(ras_validator, resistor_doc)


def test_design_requirements_varistor_requires_voltage(ras_validator, varistor_doc):
    del varistor_doc["inputs"]["designRequirements"]["ratedContinuousVoltage"]
    assert_invalid(ras_validator, varistor_doc)


def test_design_requirements_thermistor_requires_resistance(ras_validator, thermistor_doc):
    del thermistor_doc["inputs"]["designRequirements"]["resistanceAt25C"]
    assert_invalid(ras_validator, thermistor_doc)


def test_design_requirements_thermistor_unknown_technology_rejected(ras_validator, thermistor_doc):
    thermistor_doc["inputs"]["designRequirements"]["allowedTechnologies"] = ["metalOxide"]
    assert_invalid(ras_validator, thermistor_doc)


def test_design_requirements_unknown_device_type_rejected(ras_validator, resistor_doc):
    resistor_doc["inputs"]["designRequirements"]["deviceType"] = "rheostat"
    assert_invalid(ras_validator, resistor_doc)


# ---------------------------------------------------------------------------
# Potentiometer: the separation from a fixed resistor is the whole point
# ---------------------------------------------------------------------------

def test_fixed_resistor_does_not_validate_as_potentiometer(ras_validator, resistor_doc):
    """The reason potentiometer is its own member.

    A fixed resistor satisfies resistor.electrical's required set
    (resistance, tolerance, powerRating). Re-labelling one as a potentiometer
    must FAIL LOUDLY, not validate silently: potentiometer.electrical has no
    `resistance` property and requires `totalResistance`.
    """
    resistor_doc["potentiometer"] = resistor_doc.pop("resistor")
    resistor_doc["inputs"]["designRequirements"]["deviceType"] = "potentiometer"
    assert_invalid(ras_validator, resistor_doc)


def test_potentiometer_electrical_rejects_plain_resistance(ras_validator, potentiometer_doc):
    electrical = potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["electrical"]
    electrical["resistance"] = electrical.pop("totalResistance")
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_requires_total_resistance(ras_validator, potentiometer_doc):
    del potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["electrical"]["totalResistance"]
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_unknown_technology_rejected(ras_validator, potentiometer_doc):
    potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["part"]["technology"] = "metalOxide"
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_taper_and_turns_optional(ras_validator, potentiometer_doc):
    """Absent on all 106 sourced TE parts today -- the schema must not force them."""
    ds = potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]
    del ds["electrical"]["taper"]
    del ds["mechanical"]["actuation"]["turns"]
    assert_valid(ras_validator, potentiometer_doc)


def test_potentiometer_taper_requires_law(ras_validator, potentiometer_doc):
    potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["electrical"]["taper"] = {}
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_taper_unknown_law_rejected(ras_validator, potentiometer_doc):
    potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["electrical"]["taper"] = {"law": "audio"}
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_logarithmic_taper_requires_sense(ras_validator, potentiometer_doc):
    electrical = potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["electrical"]
    electrical["taper"] = {"law": "logarithmic"}
    assert_invalid(ras_validator, potentiometer_doc)
    electrical["taper"] = {"law": "logarithmic", "sense": "log"}
    assert_valid(ras_validator, potentiometer_doc)


def test_potentiometer_custom_taper_requires_curve(ras_validator, potentiometer_doc):
    electrical = potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["electrical"]
    electrical["taper"] = {"law": "custom"}
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_taper_branches_do_not_mix(ras_validator, potentiometer_doc):
    """Pinned consts: a linear taper cannot carry the logarithmic branch's fields."""
    electrical = potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["electrical"]
    electrical["taper"] = {"law": "linear", "sense": "log"}
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_rotary_actuation_rejects_linear_fields(ras_validator, potentiometer_doc):
    mechanical = potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["mechanical"]
    mechanical["actuation"] = {"type": "linear", "turns": 25}
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_actuation_requires_type(ras_validator, potentiometer_doc):
    mechanical = potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["mechanical"]
    mechanical["actuation"] = {"turns": 25}
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_mechanical_extra_property_rejected(ras_validator, potentiometer_doc):
    potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["mechanical"]["bogus"] = 1
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_shaft_extra_property_rejected(ras_validator, potentiometer_doc):
    potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["mechanical"]["shaft"]["bogus"] = 1
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_part_no_device_type_property(ras_validator, potentiometer_doc):
    potentiometer_doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["part"]["deviceType"] = "potentiometer"
    assert_invalid(ras_validator, potentiometer_doc)


def test_design_requirements_potentiometer_requires_total_resistance(ras_validator, potentiometer_doc):
    del potentiometer_doc["inputs"]["designRequirements"]["totalResistance"]
    assert_invalid(ras_validator, potentiometer_doc)


def test_design_requirements_potentiometer_rejects_resistor_fields(ras_validator, potentiometer_doc):
    potentiometer_doc["inputs"]["designRequirements"]["resistance"] = {"nominal": 10000}
    assert_invalid(ras_validator, potentiometer_doc)


def test_design_requirements_potentiometer_unknown_technology_rejected(ras_validator, potentiometer_doc):
    potentiometer_doc["inputs"]["designRequirements"]["allowedTechnologies"] = ["metalOxide"]
    assert_invalid(ras_validator, potentiometer_doc)


# ---------------------------------------------------------------------------
# cermet in the fixed-resistor technology enum (separable change)
# ---------------------------------------------------------------------------

def test_resistor_cermet_technology_accepted(ras_validator, resistor_doc):
    resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["part"]["technology"] = "cermet"
    assert_valid(ras_validator, resistor_doc)


def test_design_requirements_resistor_allows_cermet(ras_validator, resistor_doc):
    resistor_doc["inputs"]["designRequirements"]["allowedTechnologies"] = ["cermet"]
    assert_valid(ras_validator, resistor_doc)


# ---------------------------------------------------------------------------
# ceramicComposition in the fixed-resistor technology enum, and the enum
# hoisted into one named $def that the requirement side $refs
# ---------------------------------------------------------------------------

def test_ccr_example_validates(ras_validator, ccr_doc):
    assert_valid(ras_validator, ccr_doc)


def test_resistor_ceramic_composition_technology_accepted(ras_validator, resistor_doc):
    resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["part"]["technology"] = "ceramicComposition"
    assert_valid(ras_validator, resistor_doc)


def test_design_requirements_resistor_allows_ceramic_composition(ras_validator, resistor_doc):
    resistor_doc["inputs"]["designRequirements"]["allowedTechnologies"] = ["ceramicComposition"]
    assert_valid(ras_validator, resistor_doc)


def test_resistor_hyphenated_ceramic_composition_rejected(ras_validator, ccr_doc):
    ccr_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["part"]["technology"] = "ceramic-composition"
    assert_invalid(ras_validator, ccr_doc)


def test_design_requirements_resistor_hyphenated_ceramic_composition_rejected(ras_validator, ccr_doc):
    ccr_doc["inputs"]["designRequirements"]["allowedTechnologies"] = ["ceramic-composition"]
    assert_invalid(ras_validator, ccr_doc)


def test_resistor_technology_is_one_named_def():
    resistor = _load(SCHEMA_DIR / "resistor.json")
    assert "ceramicComposition" in resistor["$defs"]["technology"]["enum"]
    text = json.dumps(resistor)
    assert text.count('"carbonComposition"') == 1, "resistor technology enum must exist exactly once"
    dr = json.dumps(_load(SCHEMA_DIR / "inputs" / "designRequirements.json"))
    assert "https://psma.com/ras/resistor.json#/$defs/technology" in dr
    assert '"bulkMetalFoil"' not in dr, "requirement side must $ref the anchor, not restate the enum"


# ---------------------------------------------------------------------------
# varistor surgeWaveform is the shared PEAS enum (PEAS-RFC 0003)
# ---------------------------------------------------------------------------

def _varistor_electrical(doc):
    return doc["varistor"]["manufacturerInfo"]["datasheetInfo"]["electrical"]


@pytest.mark.parametrize("w", ["8/20", "10/350", "10/1000"])
def test_varistor_surge_waveform_member_accepted(ras_validator, varistor_doc, w):
    _varistor_electrical(varistor_doc)["surgeWaveform"] = w
    assert_valid(ras_validator, varistor_doc)


@pytest.mark.parametrize("w", ["8x20", "8/20us", "8/20 µs", "ISO 7637-2 pulse 5a", ""])
def test_varistor_unknown_surge_waveform_rejected(ras_validator, varistor_doc, w):
    _varistor_electrical(varistor_doc)["surgeWaveform"] = w
    msgs = [e.message for e in ras_validator.iter_errors(varistor_doc)]
    assert any("is not one of" in m for m in msgs), msgs


# --- Zero-ohm jumpers (Alf 2026-12-02: RAS proposal zero-ohm-jumpers.md) ---

def _jumper(resistor_doc):
    el = resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["electrical"]
    el["resistance"] = {"nominal": 0}
    el.pop("tolerance", None)
    el.pop("powerRating", None)
    el.pop("powerRatingTemperature", None)
    el.pop("temperatureCoefficient", None)
    el["maximumResistance"] = 0.02
    el["ratedCurrent"] = 2.0
    el["ratedCurrentTemperature"] = 70
    return resistor_doc, el


def test_zero_ohm_jumper_validates(ras_validator, resistor_doc):
    doc, _ = _jumper(resistor_doc)
    assert_valid(ras_validator, doc)


def test_jumper_requires_maximum_resistance(ras_validator, resistor_doc):
    doc, el = _jumper(resistor_doc)
    del el["maximumResistance"]
    assert_invalid(ras_validator, doc)


def test_resistor_still_requires_tolerance(ras_validator, resistor_doc):
    el = resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["electrical"]
    del el["tolerance"]
    assert_invalid(ras_validator, resistor_doc)


def test_jumper_fields_are_jumper_only(ras_validator, resistor_doc):
    el = resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["electrical"]
    el["maximumResistance"] = 0.02
    assert_invalid(ras_validator, resistor_doc)


# --- RAS proposal 2026-12-05 (Alf approved): TCR band centre, terminal power
# reference, jumper overload current, varistor 2 ms energy ---

def _resistor_electrical(doc):
    return doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["electrical"]


def test_tcr_center_with_band_validates(ras_validator, resistor_doc):
    # ROHM MCR100JZHFLR110: 400 +- 200 ppm/C
    el = _resistor_electrical(resistor_doc)
    el["temperatureCoefficientCenter"] = 400
    el["temperatureCoefficient"] = 200
    assert_valid(ras_validator, resistor_doc)


def test_tcr_center_may_be_negative(ras_validator, resistor_doc):
    _resistor_electrical(resistor_doc)["temperatureCoefficientCenter"] = -200
    assert_valid(ras_validator, resistor_doc)


def test_tcr_center_requires_band(ras_validator, resistor_doc):
    el = _resistor_electrical(resistor_doc)
    el["temperatureCoefficientCenter"] = 400
    del el["temperatureCoefficient"]
    assert_invalid(ras_validator, resistor_doc)


@pytest.mark.parametrize("ref", ["ambient", "terminal"])
def test_power_rating_temperature_reference_accepted(ras_validator, resistor_doc, ref):
    _resistor_electrical(resistor_doc)["powerRatingTemperatureReference"] = ref
    assert_valid(ras_validator, resistor_doc)


@pytest.mark.parametrize("ref", ["case", "Terminal", "hotspot", ""])
def test_power_rating_temperature_reference_unknown_rejected(ras_validator, resistor_doc, ref):
    _resistor_electrical(resistor_doc)["powerRatingTemperatureReference"] = ref
    msgs = [e.message for e in ras_validator.iter_errors(resistor_doc)]
    assert any("is not one of" in m for m in msgs), msgs


def test_power_rating_temperature_reference_requires_temperature(ras_validator, resistor_doc):
    el = _resistor_electrical(resistor_doc)
    el["powerRatingTemperatureReference"] = "terminal"
    del el["powerRatingTemperature"]
    assert_invalid(ras_validator, resistor_doc)


def test_jumper_overload_current_validates(ras_validator, resistor_doc):
    # Panasonic ERJ-3GEY0R00V: 1 A rated, 2 A maximum overload
    doc, el = _jumper(resistor_doc)
    el["ratedCurrent"] = 1.0
    el["maximumOverloadCurrent"] = 2.0
    assert_valid(ras_validator, doc)


def test_overload_current_is_jumper_only(ras_validator, resistor_doc):
    _resistor_electrical(resistor_doc)["maximumOverloadCurrent"] = 2.0
    assert_invalid(ras_validator, resistor_doc)


@pytest.mark.parametrize("v", [0, -1.0])
def test_jumper_overload_current_must_be_positive(ras_validator, resistor_doc, v):
    doc, el = _jumper(resistor_doc)
    el["maximumOverloadCurrent"] = v
    assert_invalid(ras_validator, doc)


def test_varistor_energy_2ms_validates(ras_validator, varistor_doc):
    assert _varistor_electrical(varistor_doc)["energyAbsorption2ms"] == 110
    assert_valid(ras_validator, varistor_doc)


def test_varistor_energy_2ms_beside_10_1000(ras_validator, varistor_doc):
    # The two pulses are stored side by side; neither replaces the other.
    _varistor_electrical(varistor_doc)["energyAbsorption"] = 80
    assert_valid(ras_validator, varistor_doc)


def test_varistor_energy_2ms_negative_rejected(ras_validator, varistor_doc):
    _varistor_electrical(varistor_doc)["energyAbsorption2ms"] = -1.0
    assert_invalid(ras_validator, varistor_doc)


# ---------------------------------------------------------------------------
# part.qualification, part.terminalFinish, part.qualifiedReliability (approved 2026-12-13)
# ---------------------------------------------------------------------------

def _part(doc):
    return doc["resistor"]["manufacturerInfo"]["datasheetInfo"]["part"]


def test_part_qualification_is_a_string(ras_validator, resistor_doc):
    _part(resistor_doc)["qualification"] = "Automotive (AEC-Q200)"
    assert_valid(ras_validator, resistor_doc)
    _part(resistor_doc)["qualification"] = True
    assert_invalid(ras_validator, resistor_doc)


@pytest.mark.parametrize("value", ["matteTin", "tin", "leadFreeTinAlloy", "tinLead", "gold", "palladiumSilver", "silver", "nickel"])
def test_part_terminal_finish_accepted(ras_validator, resistor_doc, value):
    _part(resistor_doc)["terminalFinish"] = value
    assert_valid(ras_validator, resistor_doc)


@pytest.mark.parametrize("bad", ["SnPb", "Tin", None])
def test_part_terminal_finish_other_rejected(ras_validator, resistor_doc, bad):
    _part(resistor_doc)["terminalFinish"] = bad
    assert_invalid(ras_validator, resistor_doc)


def test_part_qualified_reliability(ras_validator, resistor_doc):
    _part(resistor_doc)["qualifiedReliability"] = {"specification": "MIL-PRF-55342", "grade": "R"}
    assert_valid(ras_validator, resistor_doc)
    del _part(resistor_doc)["qualifiedReliability"]["specification"]
    assert_invalid(ras_validator, resistor_doc)


def test_varistor_metal_oxide_with_gas_tube_accepted(ras_validator, varistor_doc):
    varistor_doc["varistor"]["manufacturerInfo"]["datasheetInfo"]["part"]["technology"] = "metalOxideWithGasTube"
    assert_valid(ras_validator, varistor_doc)


@pytest.mark.parametrize("value", ["metalOxideGasTube", "gasTube", 1, None])
def test_varistor_gas_tube_wrong_value_rejected(ras_validator, varistor_doc, value):
    varistor_doc["varistor"]["manufacturerInfo"]["datasheetInfo"]["part"]["technology"] = value
    assert_invalid(ras_validator, varistor_doc)


# ---------------------------------------------------------------------------
# schemaVersion on the root; one varistor technology list for both sides
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("value,ok", [("1.0.0", True), ("2.1.0-rc.1", True), ("1.0", False), ("v1.0.0", False), (1, False)])
def test_schema_version_on_the_root(ras_validator, resistor_doc, value, ok):
    resistor_doc["schemaVersion"] = value
    (assert_valid if ok else assert_invalid)(ras_validator, resistor_doc)


def test_design_requirements_varistor_allows_gas_tube_hybrid(ras_validator, varistor_doc):
    varistor_doc["inputs"]["designRequirements"]["allowedTechnologies"] = ["metalOxideWithGasTube"]
    assert_valid(ras_validator, varistor_doc)
    varistor_doc["inputs"]["designRequirements"]["allowedTechnologies"] = ["gasTube"]
    assert_invalid(ras_validator, varistor_doc)


def test_varistor_technology_is_one_named_def():
    varistor = _load(SCHEMA_DIR / "varistor.json")
    assert varistor["$defs"]["part"]["allOf"][1]["properties"]["technology"] == {"$ref": "#/$defs/technology"}
    dr = _load(SCHEMA_DIR / "inputs" / "designRequirements.json")
    items = dr["allOf"][1]["oneOf"][1]["properties"]["allowedTechnologies"]["items"]
    assert items == {"$ref": "https://psma.com/ras/varistor.json#/$defs/technology"}


# --- objects built on a PEAS base: inherited keys accepted, unknown and forbidden ones rejected ---

@pytest.mark.parametrize("path", [["manufacturerInfo"], ["manufacturerInfo", "datasheetInfo", "part"],
                                  ["manufacturerInfo", "datasheetInfo", "thermal"],
                                  ["manufacturerInfo", "datasheetInfo", "mechanical"]])
def test_extended_base_rejects_unknown_key(ras_validator, resistor_doc, path):
    node = resistor_doc["resistor"]
    for key in path:
        node = node.setdefault(key, {})
    assert_valid(ras_validator, resistor_doc)
    node["notAField"] = 1
    assert_invalid(ras_validator, resistor_doc)


@pytest.mark.parametrize("key,value", [("series", "X"), ("provenance", [{"source": "manufacturerDatasheet"}])])
def test_manufacturer_info_series_and_provenance_have_another_home(ras_validator, resistor_doc, key, value):
    resistor_doc["resistor"]["manufacturerInfo"][key] = value
    assert_invalid(ras_validator, resistor_doc)


def test_storage_temperature_is_inherited(ras_validator, resistor_doc):
    thermal = resistor_doc["resistor"]["manufacturerInfo"]["datasheetInfo"].setdefault("thermal", {})
    thermal["storageTemperature"] = {"minimum": -55, "maximum": 125}
    assert_valid(ras_validator, resistor_doc)
    thermal["storageTemperature"] = "-55 to 125"
    assert_invalid(ras_validator, resistor_doc)


@pytest.mark.parametrize("fixture,device", [("varistor_doc", "varistor"), ("thermistor_doc", "thermistor"), ("potentiometer_doc", "potentiometer")])
@pytest.mark.parametrize("block", ["manufacturerInfo", "part", "thermal", "mechanical"])
def test_every_ras_type_is_sealed(request, ras_validator, fixture, device, block):
    doc = request.getfixturevalue(fixture)
    mi = doc[device]["manufacturerInfo"]
    target = mi if block == "manufacturerInfo" else mi["datasheetInfo"].setdefault(block, {})
    assert_valid(ras_validator, doc)
    target["notAField"] = 1
    assert_invalid(ras_validator, doc)


# --- part.aecQualification, inherited from the PEAS part base ---

AEC_CASES = [({"standard": "Q200"}, True), ({"standard": "Q200", "grade": 1}, True), ({"grade": 1}, False),
             ({"standard": "AEC-Q200"}, False), ({"standard": "Q200", "grade": 5}, False),
             ({"standard": "Q200", "note": "x"}, False), ("AEC-Q200", False)]


@pytest.mark.parametrize("fixture,device", [("resistor_doc", "resistor"), ("varistor_doc", "varistor"),
                                            ("thermistor_doc", "thermistor"), ("potentiometer_doc", "potentiometer")])
@pytest.mark.parametrize("value,ok", AEC_CASES)
def test_part_aec_qualification(request, ras_validator, fixture, device, value, ok):
    doc = request.getfixturevalue(fixture)
    doc[device]["manufacturerInfo"]["datasheetInfo"]["part"]["aecQualification"] = value
    (assert_valid if ok else assert_invalid)(ras_validator, doc)


# --- varistor part.integratedThermalDisconnect ---

@pytest.mark.parametrize("value,ok", [(True, True), (False, True), ("yes", False), (1, False), (None, False)])
def test_varistor_integrated_thermal_disconnect(ras_validator, varistor_doc, value, ok):
    varistor_doc["varistor"]["manufacturerInfo"]["datasheetInfo"]["part"]["integratedThermalDisconnect"] = value
    (assert_valid if ok else assert_invalid)(ras_validator, varistor_doc)


def test_integrated_thermal_disconnect_is_varistor_only(ras_validator, thermistor_doc):
    thermistor_doc["thermistor"]["manufacturerInfo"]["datasheetInfo"]["part"]["integratedThermalDisconnect"] = True
    assert_invalid(ras_validator, thermistor_doc)


# --- potentiometer part.technologyNotStated: in the place of technology, with maker's evidence ---

NO_ELEMENT = {"source": "manufacturerDatasheet", "sourceName": "X data sheet", "fields": ["part.technology"],
              "verification": "partNamed", "verificationDate": "2026-12-30"}


def _no_element(doc, **evidence):
    """The potentiometer with the marker instead of technology and one evidence entry; None drops a key of it."""
    di = doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]
    di["part"].pop("technology", None)
    di["part"]["technologyNotStated"] = True
    di["provenance"] = [{k: v for k, v in {**NO_ELEMENT, **evidence}.items() if v is not None}]
    return di


def test_potentiometer_no_element_example_validates(ras_validator):
    doc = _load(EXAMPLES_DIR / "08_potentiometer_6534s_no_element.json")
    part = doc["potentiometer"]["manufacturerInfo"]["datasheetInfo"]["part"]
    assert part["technologyNotStated"] is True and "technology" not in part
    assert_valid(ras_validator, doc)


@pytest.mark.parametrize("evidence", [
    {}, {"fields": ["datasheetInfo.part.technology"]}, {"retracted": False},
    {"source": "manufacturerParametric", "verification": "seriesConfirmed"},
    {"source": "manufacturerDatabase", "verification": "valuesReadFromSource"}])
def test_potentiometer_technology_not_stated_with_evidence(ras_validator, potentiometer_doc, evidence):
    _no_element(potentiometer_doc, **evidence)
    assert_valid(ras_validator, potentiometer_doc)


@pytest.mark.parametrize("evidence", [
    {"source": "distributor"}, {"source": "convention", "derivation": "x"}, {"fields": ["part.series"]},
    {"fields": None}, {"verification": "notAttempted"}, {"verification": None, "verificationDate": None},
    {"retracted": True, "retractionReason": "superseded"}])
def test_potentiometer_technology_not_stated_needs_maker_evidence(ras_validator, potentiometer_doc, evidence):
    _no_element(potentiometer_doc, **evidence)
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_technology_not_stated_without_provenance_rejected(ras_validator, potentiometer_doc):
    del _no_element(potentiometer_doc)["provenance"]
    assert_invalid(ras_validator, potentiometer_doc)


def test_potentiometer_technology_or_marker_exactly_one(ras_validator, potentiometer_doc):
    di = _no_element(potentiometer_doc)
    di["part"]["technology"] = "cermet"
    assert_invalid(ras_validator, potentiometer_doc)      # both
    del di["part"]["technologyNotStated"]
    assert_valid(ras_validator, potentiometer_doc)        # technology alone
    del di["part"]["technology"]
    assert_invalid(ras_validator, potentiometer_doc)      # neither
    di["part"]["technologyNotStated"] = False
    assert_invalid(ras_validator, potentiometer_doc)      # false states nothing


@pytest.mark.parametrize("fixture,device", [("resistor_doc", "resistor"), ("varistor_doc", "varistor"),
                                            ("thermistor_doc", "thermistor")])
def test_technology_not_stated_is_potentiometer_only(request, ras_validator, fixture, device):
    doc = request.getfixturevalue(fixture)
    assert_valid(ras_validator, doc)
    di = doc[device]["manufacturerInfo"]["datasheetInfo"]
    di["provenance"] = [NO_ELEMENT]
    assert_valid(ras_validator, doc)
    di["part"]["technologyNotStated"] = True
    assert_invalid(ras_validator, doc)


def _terminal_curve():
    return {"temperature": [-55, 90, 155], "amplitude": [1, 1, 0]}


def _with_ambient_and_terminal(doc, ref="ambient"):
    el = _resistor_electrical(doc)
    el["powerRatingTemperature"] = 70
    el["powerRatingTemperatureReference"] = ref
    f = doc["resistor"]["manufacturerInfo"]["datasheetInfo"].setdefault("factors", {})
    f["powerDerating"] = {"temperature": [-55, 70, 155], "amplitude": [1, 1, 0]}
    f["terminalPowerDerating"] = _terminal_curve()
    return f


def test_terminal_power_derating_beside_ambient_accepted(ras_validator, resistor_doc):
    _with_ambient_and_terminal(resistor_doc)
    assert_valid(ras_validator, resistor_doc)


def test_terminal_power_derating_requires_power_derating(ras_validator, resistor_doc):
    f = _with_ambient_and_terminal(resistor_doc)
    del f["powerDerating"]
    assert_invalid(ras_validator, resistor_doc)


def test_terminal_power_derating_rejects_terminal_reference(ras_validator, resistor_doc):
    _with_ambient_and_terminal(resistor_doc, ref="terminal")
    assert_invalid(ras_validator, resistor_doc)


def test_terminal_power_derating_requires_a_stated_reference(ras_validator, resistor_doc):
    _with_ambient_and_terminal(resistor_doc)
    del _resistor_electrical(resistor_doc)["powerRatingTemperatureReference"]
    assert_invalid(ras_validator, resistor_doc)


def test_terminal_power_derating_amplitude_is_a_fraction(ras_validator, resistor_doc):
    f = _with_ambient_and_terminal(resistor_doc)
    f["terminalPowerDerating"]["amplitude"] = [100, 100, 0]
    assert_invalid(ras_validator, resistor_doc)
