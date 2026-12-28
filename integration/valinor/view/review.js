"use strict";
let current;
const byId = key => document.getElementById(key);
function item(tag, text) {
    const element = document.createElement(tag);
    element.textContent = text;
    return element;
}

function restore(state) {
    const model = JSON.parse(state.Text);
    if (model.format !== "willow-workspace/1" || !/^[0-9a-f]{64}$/.test(model.sha256))
        throw new Error("Unknown WILLOW summary");
    byId("title").textContent = model.label;
    const fields = [
        ["Rotor diameter", model.rotor_mm == null ? "Envelope only" : model.rotor_mm + " mm"],
        ["Blade count", model.blades ?? "—"],
        ["Shroud diameter", model.diameter_mm + " mm"],
        ["Shroud length", model.length_mm + " mm"],
        ["Mass assignments", model.components.length ? model.mass_assignments + " of " + model.components.length : "—"]
    ];
    byId("properties").replaceChildren(...fields.map(([key, value]) => {
        const group = document.createElement("div");
        group.append(item("dt", key), item("dd", value));
        return group;
    }));
    const parts = model.components.length ? model.components : ["Legacy envelope"];
    byId("parts").replaceChildren(...parts.map(name => item("li", name.replaceAll("_", " "))));
    byId("library").textContent = Object.entries(model.hardware)
        .map(([kind, count]) => count + " × " + kind).join("  ·  ") || "No saved records";
    byId("hash").textContent = model.sha256;
    byId("empty").hidden = true;
    document.querySelector("main").hidden = false;
    current = Object.freeze({...state});
    window.scrollTo(0, state.Scroll);
    return snapshot();
}

function snapshot() {
    if (!current) throw new Error("Open a WILLOW workspace first");
    return {...current, Scroll: Math.max(0, window.scrollY)};
}

function freeze() { return snapshot(); }
