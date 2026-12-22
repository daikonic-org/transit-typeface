const layerID = "daikonic.published-code-outline";

export function init(editor, pluginPath) {
  const reference = editor.fontController.customData?.["org.daikonic.transit.referenceSHA256"];
  if (!reference) return;

  const layers = editor.visualizationLayers;
  let current = null;
  let requestKey = "";
  let pending;
  const definition = {
    identifier: layerID,
    name: "Published Code outline",
    userSwitchable: true,
    defaultOn: true,
    zIndex: 850,
    screenParameters: { strokeWidth: 1.65 },
    colors: { strokeColor: "#a74413" },
    colorsDarkMode: { strokeColor: "#ffad66" },
    selectionFunc: (view) => view.glyphsBySelectionMode.editing ?? [],
    draw({ context, positionedGlyph, parameters }) {
      if (current?.name !== positionedGlyph.glyphName) return;
      context.strokeStyle = parameters.strokeColor;
      context.lineWidth = parameters.strokeWidth;
      context.stroke(current.path);
    },
  };
  const index = layers.definitions.findIndex((layer) => layer.zIndex > definition.zIndex);
  layers.definitions.splice(index < 0 ? layers.definitions.length : index, 0, definition);
  layers.toggle(layerID, true);

  async function refresh() {
    const name = editor.sceneSettings.selectedGlyphName;
    const params = new URLSearchParams({ reference, glyph: name ?? "" });
    const location = editor.sceneSettings.fontLocationUser ?? {};
    for (const axis of editor.fontController.fontAxes) {
      params.set(axis.tag, location[axis.name] ?? axis.defaultValue);
    }
    const key = params.toString();
    if (key === requestKey) return;
    requestKey = key;
    pending?.abort();
    current = null;
    editor.canvasController.requestUpdate();
    if (!name) return;
    const controller = new AbortController();
    pending = controller;
    try {
      const response = await fetch(`${pluginPath}/outline?${key}`, { signal: controller.signal });
      if (response.status === 404) return;
      if (!response.ok) throw new Error(`Reference outline request failed: ${response.status}`);
      const outline = await response.json();
      if (controller.signal.aborted) return;
      current = { name, path: new Path2D(outline.path) };
      layers.toggle("fontra.reference.font", false);
      editor.canvasController.requestUpdate();
    } catch (error) {
      if (!controller.signal.aborted) {
        requestKey = "";
        console.warn("Published Code outline:", error);
      }
    }
  }

  editor.sceneSettingsController.addKeyListener(["selectedGlyphName", "fontLocationUser"], refresh);
  refresh();
}
