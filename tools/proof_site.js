const faceFamily = document.querySelector("#proof-family");
const italicToggle = document.querySelector("#proof-italic");
const faceStatus = document.querySelector("#face-status");
const proofSample = document.querySelector("#sample-text");
const proofMode = document.querySelector("#proof-mode");
const groupPicker = document.querySelector("#proof-group");
const glyphPicker = document.querySelector("#proof-glyph");
const glyphFilters = document.querySelector("#glyph-filters");
const gallery = document.querySelector("#glyph-proof");
const typeProof = document.querySelector("#type-proof");
const textSamples = document.querySelector("#text-samples");
const featureList = document.querySelector("#proof-features");
const featureNote = document.querySelector("#feature-note");
const featureCount = document.querySelector("#feature-count");
const resetFeatures = document.querySelector("#reset-features");
const configurationHeading = document.querySelector("#configuration-heading");
const editorControl = document.querySelector("#editor-control");
const configurationEditor = document.querySelector("#configuration-editor");
const configurationAxis = document.querySelector("#configuration-axis");
const configurationPreset = document.querySelector("#configuration-preset");
const configurationOutput = document.querySelector("#configuration-output");
const configurationNote = document.querySelector("#configuration-note");
const copyStatus = document.querySelector("#copy-status");
const faceCache = new Map();
const featureOverrides = new Map();
const configurationPresets = new Map();
const params = new URLSearchParams(location.search);
let groups = {};
let comparison;
let activeFace;
let configurationKey;
let lastCopied = "";
let editedSample = false;
let selectedFace;

proofSample.addEventListener("input", () => { editedSample = true; });
if (Array.from(faceFamily.options).some(option => option.value === params.get("family"))) {
  faceFamily.value = params.get("family");
}
italicToggle.checked = params.get("italic") === "1";
if (params.get("view") === "glyphs") proofMode.value = "glyphs";
document.querySelector("#all-presets").checked = params.get("presets") === "all";

function visibleGroups() {
  return groupPicker.value ? [[groupPicker.value, groups[groupPicker.value]]] : Object.entries(groups);
}

function cssFeatures(overrides) {
  return Object.entries(overrides).map(([tag, enabled]) => `"${tag}" ${Number(enabled)}`).join(", ") || "normal";
}

function cssVariations(values) {
  return Object.entries(values).map(([tag, value]) => `"${tag}" ${value}`).join(", ");
}

function renderConfiguration(overrides) {
  const {family, italic, name, features} = activeFace;
  const code = family === "code";
  const {tag, spec, values} = comparison.getAxisSelection();
  const key = `${family}/${tag}`;
  if (configurationKey !== key) {
    configurationKey = key;
    configurationAxis.textContent = spec.label;
    configurationPreset.replaceChildren(...spec.stops.map(([value, label]) => new Option(label, value)));
    configurationPreset.value = configurationPresets.get(key) ?? spec.value;
  }
  values[tag] = Number(configurationPreset.value);
  const {wght, ...otherAxes} = values;
  configurationHeading.textContent = code ? "Editor configuration" : "CSS";
  editorControl.hidden = !code;
  let snippet;
  let note;
  if (code) {
    const flags = Object.fromEntries(features.filter(({tag}) => tag === "calt" || tag === "liga")
      .map(({tag, default: enabled}) => [tag, enabled]));
    Object.assign(flags, overrides);
    const editor = configurationEditor.value;
    if (editor === "zed") {
      snippet = JSON.stringify({
        buffer_font_family: name,
        buffer_font_weight: wght,
        buffer_font_features: flags,
      }, null, 2);
      note = "Merge into Zed’s settings.json. The snippet sets weight and features. Width uses the installed font’s default.";
    } else {
      snippet = JSON.stringify({
        "editor.fontFamily": `'${name}', monospace`,
        "editor.fontWeight": String(wght),
        "editor.fontVariations": otherAxes.wdth === 100 ? true : cssVariations(values),
        "editor.fontLigatures": cssFeatures(flags),
      }, null, 2);
      note = "Merge into VS Code’s settings.json. Use the variable font to select a width.";
    }
    if (italic) note += " Italic styling follows your editor theme.";
  } else {
    const declarations = [
      `font-family: "${name}", sans-serif;`,
      `font-style: ${italic ? "italic" : "normal"};`,
      `font-weight: ${wght};`,
      "font-kerning: normal;",
    ];
    if ("opsz" in otherAxes) declarations.push("font-optical-sizing: none;");
    if (Object.keys(otherAxes).length) declarations.push(`font-variation-settings: ${cssVariations(otherAxes)};`);
    declarations.push(`font-feature-settings: ${cssFeatures(overrides)};`);
    snippet = ".transit-text {\n  " + declarations.join("\n  ") + "\n}";
    note = "Apply this class where the font is installed or loaded as a web font.";
  }
  configurationNote.textContent = note;
  configurationOutput.textContent = snippet;
  if (lastCopied !== snippet) copyStatus.textContent = "";
}

function applyFeatures() {
  const saved = featureOverrides.get(activeFace.family);
  const overrides = Object.fromEntries(activeFace.features
    .filter(({tag}) => saved.has(tag)).map(({tag}) => [tag, saved.get(tag)]));
  textSamples.style.fontFeatureSettings = cssFeatures(overrides);
  const count = Object.keys(overrides).length;
  featureCount.textContent = count ? `· ${count} changed` : "";
  resetFeatures.disabled = !count;
  renderConfiguration(overrides);
}

function showFeatures() {
  const {family, features} = activeFace;
  if (!featureOverrides.has(family)) featureOverrides.set(family, new Map());
  const saved = featureOverrides.get(family);
  const positiveLabels = family === "code" ? {ss04: "Texture healing", ss07: "Hairlining"} : {};
  featureNote.textContent = family === "code"
    ? "Contextual alternates control syntax-sensitive forms. Texture healing and hairlining use inverse tags."
    : "Features apply where the font has a matching character or sequence.";
  featureList.replaceChildren(...features.map(feature => {
    const {tag} = feature;
    const positive = positiveLabels[tag];
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = "checkbox";
    input.dataset.feature = tag;
    input.checked = (saved.get(tag) ?? feature.default) !== Boolean(positive);
    const description = document.createElement("span");
    description.textContent = positive || feature.label;
    const detail = document.createElement("small");
    const defaultOn = feature.default !== Boolean(positive);
    detail.textContent = [tag, positive && "inverse", defaultOn ? "on by default" : "off by default"]
      .filter(Boolean).join(" · ");
    description.append(detail);
    label.append(input, description);
    input.addEventListener("change", () => {
      const enabled = input.checked !== Boolean(positive);
      if (enabled === feature.default) saved.delete(tag);
      else saved.set(tag, enabled);
      applyFeatures();
    });
    return label;
  }));
}

function renderProof() {
  if (!comparison) return;
  const typing = proofMode.value === "text";
  typeProof.hidden = !typing;
  glyphFilters.hidden = gallery.hidden = typing;
  comparison.setTextMode(typing);
  applyFeatures();
  if (!typing) {
    const glyph = glyphPicker.value;
    const sections = glyph
      ? visibleGroups().map(([title, rows]) => [title, rows.filter(row => row.name === glyph)])
          .filter(([, rows]) => rows.length)
      : visibleGroups();
    comparison.renderRows(gallery, sections);
  }
}

function updateGlyphs() {
  const selected = glyphPicker.value;
  const byName = new Map(visibleGroups().flatMap(([, rows]) => rows.map(row => [row.name, row.label])));
  glyphPicker.replaceChildren(new Option("All glyphs", ""),
    ...Array.from(byName, ([name, label]) => new Option(label, name)));
  if (byName.has(selected)) glyphPicker.value = selected;
  renderProof();
}

async function selectFace() {
  const family = faceFamily.value;
  const italic = italicToggle.checked;
  const face = {family, italic};
  selectedFace = face;
  const file = family + "/" + (italic ? "italic" : "upright") + "/proof.json";
  faceStatus.textContent = "Loading face…";
  try {
    if (!faceCache.has(file)) {
      const response = await fetch(file);
      if (!response.ok) throw new Error("Proof data could not be loaded");
      faceCache.set(file, await response.json());
    }
    if (selectedFace !== face) return;
    const data = faceCache.get(file);
    activeFace = {...face, name: data.comparison.family, features: data.features};
    if (!editedSample) proofSample.value = data.example;
    document.querySelector("#print-face").textContent = data.comparison.family + (italic ? " Italic" : "");
    comparison?.dispose();
    gallery.replaceChildren();
    groups = data.groups;
    const selectedGroup = groupPicker.value;
    groupPicker.replaceChildren(new Option("All groups", ""),
      ...Object.keys(groups).map(title => new Option(title, title)));
    if (Object.hasOwn(groups, selectedGroup)) groupPicker.value = selectedGroup;
    comparison = createAxisComparison(data.comparison, null, renderProof, {scrollLines: family === "code"});
    showFeatures();
    updateGlyphs();
    const url = new URL(location.href);
    url.searchParams.set("family", family);
    if (italic) url.searchParams.set("italic", "1");
    else url.searchParams.delete("italic");
    history.replaceState(null, "", url);
    faceStatus.textContent = "";
  } catch {
    if (selectedFace === face) {
      faceStatus.textContent = "This face could not load. Choose another face or reload the page to retry.";
    }
  }
}

faceFamily.addEventListener("change", selectFace);
italicToggle.addEventListener("change", selectFace);
resetFeatures.addEventListener("click", () => {
  const saved = featureOverrides.get(activeFace.family);
  for (const {tag} of activeFace.features) saved.delete(tag);
  showFeatures();
  applyFeatures();
  featureList.querySelector("input")?.focus();
});
configurationEditor.addEventListener("change", applyFeatures);
configurationPreset.addEventListener("change", () => {
  configurationPresets.set(configurationKey, configurationPreset.value);
  applyFeatures();
});
document.querySelector("#copy-configuration").addEventListener("click", async () => {
  const snippet = configurationOutput.textContent;
  try {
    await navigator.clipboard.writeText(snippet);
    lastCopied = snippet;
    copyStatus.textContent = "Copied";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(configurationOutput);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    copyStatus.textContent = "Selected for manual copy";
  }
});
groupPicker.addEventListener("change", updateGlyphs);
glyphPicker.addEventListener("change", renderProof);
gallery.addEventListener("click", event => {
  const button = event.target.closest("button[data-glyph]");
  if (!button) return;
  glyphPicker.value = glyphPicker.value === button.dataset.glyph ? "" : button.dataset.glyph;
  renderProof();
  glyphPicker.focus();
});
proofMode.addEventListener("change", () => {
  const url = new URL(location.href);
  url.searchParams.set("view", proofMode.value);
  history.replaceState(null, "", url);
  renderProof();
});
selectFace();
