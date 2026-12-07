#include "RasConverter.hpp"
#include "RAS.hpp"        // quicktype-generated typed structs (build/RAS.hpp)
#include "Dimension.hpp"  // PEAS::resolve_dimensional_values
#include "DimensionJson.hpp" // PEAS::resolve_dimensional_values (nlohmann::json overload)

#include <cmath>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <vector>

namespace RAS {

using nlohmann::json;

namespace {

// MKF_MODEL is a MAS-only origin. Same message as PEAS::reject_mkf_model, typed.
void reject_mkf_model(const PEAS::Fidelity& fidelity) {
    if (fidelity.origin == PEAS::Fidelity::Origin::MKF_MODEL)
        throw RasConversionError(RasErrorReason::OriginNotSupported, {},
                                 "RAS: MKF_MODEL origin is only valid for MAS (magnetic)");
}

// The chosen resistance value, per the fidelity origin.
double resolve_resistance(const json& peas, const PEAS::Fidelity& fidelity) {
    using Origin = PEAS::Fidelity::Origin;
    reject_mkf_model(fidelity);

    if (fidelity.origin == Origin::REQUIREMENTS) {
        if (!peas.contains("inputs") || !peas.at("inputs").contains("designRequirements"))
            throw RasConversionError(RasErrorReason::MissingField, {"inputs.designRequirements"},
                                     "RAS ideal: inputs.designRequirements missing");
        auto dr = peas.at("inputs").at("designRequirements").get<DesignRequirements>();
        if (!dr.get_resistance())
            throw RasConversionError(RasErrorReason::MissingField, {"inputs.designRequirements.resistance"},
                                     "RAS ideal: designRequirements.resistance missing");
        return PEAS::resolve_dimensional_values(*dr.get_resistance());
    }

    // DATASHEET (real): physical electrical.resistance by default; stored modelParams.r only when
    // explicitly allowed.
    if (!peas.contains("resistor"))
        throw RasConversionError(RasErrorReason::MissingField, {"resistor"},
                                 "RAS real: 'resistor' component missing from PEAS document");
    auto resistor = peas.at("resistor").get<Resistor>();
    // manufacturerInfo is optional since the seed-friendly schema change (a pre-sourcing seed
    // carries no datasheet); a real/DATASHEET resistance cannot be resolved without it.
    const auto mfr = resistor.get_manufacturer_info();
    if (!mfr)
        throw RasConversionError(RasErrorReason::MissingField, {"manufacturerInfo"}, "RAS real: 'resistor.manufacturerInfo' missing — a pre-sourcing "
                                 "seed has no datasheet; source the part or use REQUIREMENTS fidelity");
    const auto& datasheet = mfr->get_datasheet_info();

    if (fidelity.allowStoredModelParams) {
        if (auto mp = datasheet.get_model_params()) {
            if (mp->get_r()) return *mp->get_r();
        }
    }
    // A network whose elements differ carries per-element electricals (elements[]) and NO package-level
    // block; a two-terminal leaf cannot pick an element on the caller's behalf.
    const auto& elec = datasheet.get_electrical();
    if (!elec)
        throw RasConversionError(RasErrorReason::PerElementElectricalNotLowerable, {"datasheetInfo.electrical"}, "RAS real: datasheetInfo has no package-level electrical (a network of differing "
                                 "elements carries per-element electricals in elements[]); a resistor leaf needs "
                                 "one element's resistance");
    return PEAS::resolve_dimensional_values(elec->get_resistance());
}

// A minimal ideal-resistor leaf atom carrying just the value in inputs.designRequirements — where
// the CIAS converter now reads it (inputs.designRequirements.resistance) to emit an R card. The
// `resistor` object is the empty PEAS discriminator CIAS dispatches on.
json make_resistor_atom(double r) {
    json atom;
    atom["resistor"] = json::object();
    atom["inputs"]["designRequirements"]["resistance"]["nominal"] = r;
    return atom;
}

// One CIAS net that lands on a component pin and exposes a brick port of the same name.
json pin_port_net(const std::string& net, const std::string& comp,
                  const std::string& pin, const std::string& port) {
    json endpoints = json::array();
    endpoints.push_back(json{{"component", comp}, {"pin", pin}});
    endpoints.push_back(json{{"port", port}});
    return json{{"name", net}, {"endpoints", endpoints}};
}

// The block a varistor/thermistor value is read from, per the fidelity origin: the bound part's
// manufacturerInfo.datasheetInfo.electrical (DATASHEET) or the seed's inputs.designRequirements
// (REQUIREMENTS). Absent block -> throw; nothing is defaulted.
const json& value_block(const json& peas, const char* kind, const PEAS::Fidelity& fidelity) {
    using Origin = PEAS::Fidelity::Origin;
    reject_mkf_model(fidelity);
    if (fidelity.origin == Origin::REQUIREMENTS) {
        if (!peas.contains("inputs") || !peas.at("inputs").is_object()
            || !peas.at("inputs").contains("designRequirements"))
            throw RasConversionError(RasErrorReason::MissingField, {"inputs.designRequirements"},
                                     std::string("RAS ideal: ") + kind + " inputs.designRequirements missing");
        return peas.at("inputs").at("designRequirements");
    }
    const json& part = peas.at(kind);
    if (!part.is_object() || !part.contains("manufacturerInfo") || !part.at("manufacturerInfo").is_object())
        throw RasConversionError(RasErrorReason::MissingField, {"manufacturerInfo"}, std::string("RAS real: '") + kind + ".manufacturerInfo' missing — a pre-sourcing "
                                 "seed has no datasheet; source the part or use REQUIREMENTS fidelity");
    const json& mi = part.at("manufacturerInfo");
    if (!mi.contains("datasheetInfo") || !mi.at("datasheetInfo").is_object()
        || !mi.at("datasheetInfo").contains("electrical") || !mi.at("datasheetInfo").at("electrical").is_object())
        throw RasConversionError(RasErrorReason::MissingField, {"datasheetInfo.electrical"},
                                 std::string("RAS real: ") + kind + " datasheetInfo.electrical missing");
    return mi.at("datasheetInfo").at("electrical");
}

std::string num17(double v) {
    std::ostringstream o;
    o.precision(17);
    o << v;
    return o.str();
}

// Varistor (MOV): a controlled current from its clamping characteristic I = I_ref * sgn(v)*|v/V_ref|^alpha,
// odd in v (a varistor conducts symmetrically). alpha comes ONLY from two points the part states: the
// varistor voltage V_1mA, which RAS defines at the 1 mA reference current, and the clamping voltage at its
// stated test current: alpha = ln(I_c / 1 mA) / ln(V_c / V_1mA). A part (or seed) that states fewer than two
// points throws: nothing is assumed about the exponent.
json varistor_leaf(const json& peas, const PEAS::Fidelity& fidelity, const std::string& name) {
    using Origin = PEAS::Fidelity::Origin;
    const json& b = value_block(peas, "varistor", fidelity);
    if (fidelity.origin == Origin::REQUIREMENTS)
        throw RasConversionError(RasErrorReason::SeedNotRealizable, {}, "RAS ideal: a varistor seed states at most one point of its characteristic "
                                 "(designRequirements.maximumClampingVoltage, with no current) — the clamping "
                                 "exponent needs two stated points (varistor voltage at 1 mA and clamping voltage "
                                 "at its test current); bind a part");
    std::vector<std::string> missing;
    for (const char* k : {"varistorVoltage", "clampingVoltage", "clampingCurrent"})
        if (!b.contains(k) || b.at(k).is_null()) missing.push_back(k);
    if (!missing.empty()) {
        std::string m;
        for (const auto& k : missing) m += (m.empty() ? "" : ", ") + k;
        throw RasConversionError(RasErrorReason::MissingField, missing, "RAS real: varistor '" + name + "' states fewer than two points of its clamping "
                                 "characteristic (missing " + m + "); the exponent needs the varistor voltage "
                                 "at 1 mA and the clamping voltage at its stated test current");
    }
    constexpr double kVaristorReferenceCurrent = 1e-3;   // RAS varistorVoltage is defined at 1 mA
    const double v1 = PEAS::resolve_dimensional_values(b.at("varistorVoltage"));
    const double vc = PEAS::resolve_dimensional_values(b.at("clampingVoltage"));
    const double ic = PEAS::resolve_dimensional_values(b.at("clampingCurrent"));
    if (!(v1 > 0.0) || !(vc > v1) || !(ic > kVaristorReferenceCurrent))
        throw RasConversionError(RasErrorReason::NotRisingCharacteristic, {}, "RAS real: varistor '" + name + "' clamping points are not a rising "
                                 "characteristic (V_1mA=" + num17(v1) + " V, V_c=" + num17(vc) + " V at " +
                                 num17(ic) + " A)");
    const double alpha = std::log(ic / kVaristorReferenceCurrent) / std::log(vc / v1);

    json atom;
    atom["behavioral"]["nature"] = "controlled";
    atom["behavioral"]["output"] = json{
        {"quantity", "current"},
        {"across", json::array({"1", "2"})},
        // sgn(v)*pow(|v|/V1, alpha): odd in v. (pwrs() would say the same, but ngspice 42 has no pwrs.)
        {"expression", "(" + num17(kVaristorReferenceCurrent) + ")*sgn(v(1,2))*pow(abs(v(1,2))/(" + num17(v1) +
                           "),(" + num17(alpha) + "))"}};
    atom["inputs"]["designRequirements"] = json::object();

    json leaf;
    leaf["name"] = name;
    leaf["ports"] = json::array({json{{"name", "1"}}, json{{"name", "2"}}});
    leaf["components"] = json::array({json{{"name", "V"}, {"data", atom}}});
    leaf["connections"] = json::array({pin_port_net("1", "V", "1", "1"), pin_port_net("2", "V", "2", "2")});
    return leaf;
}

// Thermistor: its zero-power resistance at the operating point's ambient, from R25 and the B constant:
// R(T) = R25 * exp(B * (1/T - 1/T25)), T in kelvin. B is required only when the ambient differs from 25 degC
// (at 25 degC the value IS R25); the ambient itself is required. No self-heating.
double thermistor_resistance(const json& peas, const PEAS::Fidelity& fidelity, const std::string& name,
                             std::optional<double> ambient) {
    const json& b = value_block(peas, "thermistor", fidelity);
    if (!b.contains("resistanceAt25C") || b.at("resistanceAt25C").is_null())
        throw RasConversionError(RasErrorReason::MissingField, {"resistanceAt25C"},
                                 "RAS: thermistor '" + name + "' states no resistanceAt25C");
    const double r25 = PEAS::resolve_dimensional_values(b.at("resistanceAt25C"));
    if (!ambient)
        throw RasConversionError(RasErrorReason::AmbientRequired, {}, "RAS: thermistor '" + name + "' needs the operating point's ambientTemperature "
                                 "to take its resistance (none was given)");
    constexpr double kT25 = 25.0;
    if (*ambient == kT25) return r25;
    // The B law describes an NTC only; a ceramic PTC switches near its switchTemperature and states no B.
    // The technology is read from the bound part (a seed states none, so away from 25 degC it needs B, below).
    if (fidelity.origin != PEAS::Fidelity::Origin::REQUIREMENTS) {
        const json& mi = peas.at("thermistor").at("manufacturerInfo");
        const json* part = (mi.contains("datasheetInfo") && mi.at("datasheetInfo").contains("part"))
                               ? &mi.at("datasheetInfo").at("part") : nullptr;
        if (!part || !part->contains("technology") || !part->at("technology").is_string())
            throw RasConversionError(RasErrorReason::MissingField, {"datasheetInfo.part.technology"},
                                     "RAS: thermistor '" + name + "' states no technology (ntc/ptc)");
        if (part->at("technology").get<std::string>() != "ntc")
            throw RasConversionError(RasErrorReason::UnsupportedTechnology, {},
                                     "RAS: thermistor '" + name + "' is a " +
                                     part->at("technology").get<std::string>() + "; only an NTC's resistance "
                                     "away from 25 degC follows the B law");
    }
    if (!b.contains("bConstant") || !b.at("bConstant").is_number())
        throw RasConversionError(RasErrorReason::MissingField, {"bConstant"}, "RAS: thermistor '" + name + "' states no bConstant, so its resistance at " +
                                 num17(*ambient) + " degC (not 25 degC) cannot be taken");
    const double beta = b.at("bConstant").get<double>();
    constexpr double kKelvin = 273.15;
    return r25 * std::exp(beta * (1.0 / (*ambient + kKelvin) - 1.0 / (kT25 + kKelvin)));
}

} // namespace

json ras_to_cias(const json& peas, const PEAS::Fidelity& fidelity, const std::string& name,
                 std::optional<double> ambientTemperature) {
    if (peas.contains("varistor")) return varistor_leaf(peas, fidelity, name);
    const double r = peas.contains("thermistor")
        ? thermistor_resistance(peas, fidelity, name, ambientTemperature)
        : resolve_resistance(peas, fidelity);

    // Leaf: 2 ports ("1","2"), one ideal-resistor atom, two nets each exposing a port.
    // NOTE: real (DATASHEET) parasitic series-L / shunt-C synthesis is Phase 4 — to be added as
    // extra atoms + connections here; currently a real resistor's leaf is a single R (the dominant
    // term), tracked in PLAN.md, not a silent omission.
    json ports = json::array();
    ports.push_back(json{{"name", "1"}});
    ports.push_back(json{{"name", "2"}});

    json components = json::array();
    components.push_back(json{{"name", "R"}, {"data", make_resistor_atom(r)}});

    json connections = json::array();
    connections.push_back(pin_port_net("1", "R", "1", "1"));
    connections.push_back(pin_port_net("2", "R", "2", "2"));

    json leaf;
    leaf["name"] = name;
    leaf["ports"] = ports;
    leaf["components"] = components;
    leaf["connections"] = connections;
    return leaf;
}

} // namespace RAS
