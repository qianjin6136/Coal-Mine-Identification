"use strict";

function bindEvents() {
  byId("refresh-batches").addEventListener("click", loadOfflineBatches);

  ["detector-confidence", "fusion-iou"].forEach((id) => {
    byId(id).addEventListener("input", () => {
      byId(`${id}-output`).textContent = Number(byId(id).value).toFixed(2);
      markSettingsDirty();
    });
  });
  byId("save-settings").addEventListener("click", saveRuntimeSettings);
  byId("reset-settings").addEventListener("click", resetRuntimeSettings);
  byId("mode-noop").addEventListener("click", () => switchInferenceMode("noop"));
  byId("mode-gpu").addEventListener("click", () => switchInferenceMode("gpu"));

  byId("refresh-records").addEventListener("click", loadMonitoring);
  byId("select-all-records").addEventListener("change", (event) => {
    state.records.forEach((item) => {
      if (event.target.checked) {
        state.selectedRecordIds.add(item.capture_id);
      } else {
        state.selectedRecordIds.delete(item.capture_id);
      }
    });
    renderRecords();
  });
  byId("delete-selected-records").addEventListener("click", () => {
    deleteRecords([...state.selectedRecordIds]);
  });
  byId("capture-search").addEventListener("input", () => {
    window.clearTimeout(state.searchTimer);
    state.searchTimer = window.setTimeout(() => {
      state.page = 0;
      loadRecords();
    }, 250);
  });
  byId("station-filter").addEventListener("change", () => {
    state.page = 0;
    updateExportLinks();
    loadRecords();
  });
  byId("status-filter").addEventListener("change", () => {
    state.page = 0;
    updateExportLinks();
    loadRecords();
  });
  byId("batch-filter").addEventListener("change", () => {
    state.page = 0;
    updateExportLinks();
    loadRecords();
  });
  byId("previous-page").addEventListener("click", () => {
    if (state.page > 0) {
      state.page -= 1;
      loadRecords();
    }
  });
  byId("next-page").addEventListener("click", () => {
    state.page += 1;
    loadRecords();
  });

  byId("close-drawer").addEventListener("click", closeDrawer);
  byId("drawer-overlay").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeDrawer();
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && byId("auto-refresh").checked) loadMonitoring();
  });
}

async function initialize() {
  bindEvents();
  await Promise.all([loadRuntimeSettings(), loadMonitoring()]);
  const capture = new URLSearchParams(location.search).get("capture");
  if (capture) await openDetail(capture);
  state.pollTimer = window.setInterval(() => {
    if (!document.hidden && byId("auto-refresh").checked) {
      loadMonitoring();
    }
  }, 3000);
}

initialize();
