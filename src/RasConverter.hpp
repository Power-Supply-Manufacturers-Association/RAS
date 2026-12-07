#pragma once

// RasConverter — "generate a CIAS element (leaf) from a RAS part".
//
// ras_to_cias(peas, fidelity) returns a small CIAS brick (a "leaf") whose components are
// ideal-atom PEAS parts and whose connections wire them. The leaf is the equivalent circuit of
// ONE resistor:
//   - REQUIREMENTS (ideal): a single ideal resistor, value from inputs.designRequirements.resistance.
//   - DATASHEET   (real)  : a resistor from datasheetInfo.electrical.resistance (or modelParams.r,
//                           only when fidelity.allowStoredModelParams). Series-L / shunt-C parasitic
//                           synthesis (RAS has no parasitic field) is the next step (Phase 4) — it is
//                           tracked, not silently skipped.
//   - MKF_MODEL           : throws (MAS-only origin).
//
// Input `peas` is a PEAS resistor document ({"resistor": {...}, "inputs": {...}}). Output is CIAS
// JSON ({name, ports, components, connections}) — never persisted, so it need not validate against
// CIAS.json; it is consumed by the CIAS converter which emits the SPICE/PSIM/... cards.
//
// Convention: a resistor's two terminals are pins "1" and "2".

#include <nlohmann/json.hpp>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>
#include "Fidelity.hpp"

namespace RAS {

// Why a RAS lowering (resistor, varistor, thermistor) refused a part. Callers decide on this enum, never on
// the message.
enum class RasErrorReason {
    MissingField,          // a value the model needs is not stated; fields() names it
    SeedNotRealizable,     // a pre-sourcing seed cannot state what the model needs (varistor exponent)
    NotRisingCharacteristic,  // the stated varistor points do not describe a rising I(V)
    AmbientRequired,       // a thermistor needs the operating point's ambient temperature
    UnsupportedTechnology, // e.g. a PTC away from 25 degC (no B law describes it)
    PerElementElectricalNotLowerable,  // a network described per element (elements[]), no package-level electrical
    OriginNotSupported     // the fidelity origin does not apply to resistors (MKF_MODEL is MAS-only)
};

class RasConversionError : public std::runtime_error {
public:
    RasConversionError(RasErrorReason reason, std::vector<std::string> fields, const std::string& message)
        : std::runtime_error(message), reason_(reason), fields_(std::move(fields)) {}
    RasErrorReason reason() const { return reason_; }
    const std::vector<std::string>& fields() const { return fields_; }
private:
    RasErrorReason reason_;
    std::vector<std::string> fields_;
};

// peas: a PEAS resistor document. Returns a CIAS leaf brick as JSON.
// Also lowers the other RAS two-terminal kinds (ABT #2705):
//   varistor  : a controlled current I = 1 mA * pwrs(v / V_1mA, alpha) between pins "1" and "2", alpha from
//               the two points the part states (V_1mA and the clamping voltage at its test current);
//               throws with fewer than two points (every varistor seed does).
//   thermistor: a resistor at `ambientTemperature` (the operating point's ambient, degC) from R25 and the B
//               constant (B required only away from 25 degC); throws without an ambient. No self-heating.
nlohmann::json ras_to_cias(const nlohmann::json& peas,
                           const PEAS::Fidelity& fidelity,
                           const std::string& name = "resistor",
                           std::optional<double> ambientTemperature = std::nullopt);

} // namespace RAS
