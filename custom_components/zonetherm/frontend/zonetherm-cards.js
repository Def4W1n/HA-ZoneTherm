const DEFAULT_DRY_RUN_ENTITY = "switch.zonetherm_dry_run";
const DEFAULT_DELTA_ON_ENTITY = "number.zonetherm_delta_on";
const DEFAULT_DELTA_OFF_ENTITY = "number.zonetherm_delta_off";
const DEFAULT_THRESHOLD_ENTITY = "number.zonetherm_rooms_threshold";

function isCzech(hass) {
  const lang =
    hass?.locale?.language ||
    hass?.language ||
    (typeof document !== "undefined" ? document.documentElement?.lang : "") ||
    "";
  return String(lang).toLowerCase().startsWith("cs");
}

function formatTemp(value, hass, decimals = 1) {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "--";
  }
  const fixed = value.toFixed(decimals);
  const cleaned = fixed.endsWith(".0") ? fixed.slice(0, -2) : fixed;
  return isCzech(hass) ? cleaned.replace(".", ",") : cleaned;
}

function escapeHtml(raw) {
  return String(raw ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function navigateToHash(hash) {
  if (!hash) return;
  history.pushState(null, "", hash);
  window.dispatchEvent(new Event("location-changed"));
}

function openMoreInfo(hostEl, entityId) {
  if (!hostEl || !entityId) return;
  hostEl.dispatchEvent(
    new CustomEvent("hass-more-info", {
      detail: { entityId },
      bubbles: true,
      composed: true,
    })
  );
}

function readNum(hass, entityId, fallback = null) {
  if (!hass || !entityId) return fallback;
  const st = hass.states[entityId];
  if (!st || st.state === "unavailable" || st.state === "unknown") {
    return fallback;
  }
  const num = parseFloat(st.state);
  return Number.isFinite(num) ? num : fallback;
}

function parseTimeMinutes(raw, fallbackMinutes) {
  if (typeof raw !== "string") return fallbackMinutes;
  const parts = raw.trim().split(":");
  if (parts.length < 2) return fallbackMinutes;
  const h = Number(parts[0]);
  const m = Number(parts[1]);
  if (!Number.isInteger(h) || !Number.isInteger(m) || h < 0 || h > 23 || m < 0 || m > 59) {
    return fallbackMinutes;
  }
  return h * 60 + m;
}

function isMinutesInWindow(nowMinutes, startMinutes, endMinutes) {
  if (startMinutes === endMinutes) return false;
  if (startMinutes < endMinutes) {
    return nowMinutes >= startMinutes && nowMinutes < endMinutes;
  }
  return nowMinutes >= startMinutes || nowMinutes < endMinutes;
}

function deriveZoneEntityId(cfg, explicitKey, domain, suffix) {
  if (explicitKey && cfg?.[explicitKey]) return cfg[explicitKey];
  if (cfg?.zone_id) return `${domain}.zonetherm_${cfg.zone_id}_${suffix}`;
  const vv = cfg?.virtual_valve_entity || cfg?.virtual_entity || "";
  const m = String(vv).match(/^sensor\.zonetherm_(.+)_virtual_valve$/);
  return m ? `${domain}.zonetherm_${m[1]}_${suffix}` : "";
}

function deriveBoostEntity(cfg) {
  return deriveZoneEntityId(cfg, "boost_entity", "button", "boost");
}

function deriveNightLossEntity(cfg) {
  return deriveZoneEntityId(
    cfg,
    "night_loss_rate_entity",
    "number",
    "night_loss_rate"
  );
}

function deriveMaintenanceValveEntity(cfg) {
  return deriveZoneEntityId(
    cfg,
    "maintenance_valve_entity",
    "number",
    "maintenance_valve_position"
  );
}

function deriveZoneHolidayEntity(cfg) {
  return deriveZoneEntityId(cfg, "holiday_entity", "switch", "holiday_mode");
}

const WEEKDAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const SLOTS_PER_DAY = 48;
const DEFAULT_WEEKLY_SCHEDULE = {
  mon: ["06:00-08:30", "16:00-22:00"],
  tue: ["06:00-08:30", "16:00-22:00"],
  wed: ["06:00-08:30", "16:00-22:00"],
  thu: ["06:00-08:30", "16:00-22:00"],
  fri: ["06:00-08:30", "16:00-22:00"],
  sat: ["07:30-22:30"],
  sun: ["07:30-22:00"],
};

function slotToTimeStr(slot) {
  if (slot >= SLOTS_PER_DAY) return "24:00";
  const h = String(Math.floor(Math.max(0, slot) / 2)).padStart(2, "0");
  const m = slot % 2 === 1 ? "30" : "00";
  return `${h}:${m}`;
}

function timeStrToSlot(raw, allowEnd = false) {
  const m = String(raw || "").trim().match(/^(\d{1,2}):(\d{2})$/);
  if (!m) return null;
  const h = Number(m[1]);
  const min = Number(m[2]);
  if (min !== 0 && min !== 30) return null;
  if (h === 24 && min === 0 && allowEnd) return SLOTS_PER_DAY;
  if (h < 0 || h > 23) return null;
  return h * 2 + (min === 30 ? 1 : 0);
}

function rangesToSlots(ranges) {
  const slots = new Array(SLOTS_PER_DAY).fill(false);
  for (const r of ranges || []) {
    const clean = String(r).replace(/[–—]/g, "-").trim();
    const parts = clean.split("-");
    if (parts.length !== 2) continue;
    const s = timeStrToSlot(parts[0], false);
    const e = timeStrToSlot(parts[1], true);
    if (s === null || e === null || e <= s) continue;
    for (let i = s; i < e; i += 1) slots[i] = true;
  }
  return slots;
}

function slotsToRanges(slots) {
  const out = [];
  let start = null;
  for (let i = 0; i < SLOTS_PER_DAY; i += 1) {
    const on = Boolean(slots?.[i]);
    if (on && start === null) start = i;
    else if (!on && start !== null) {
      out.push(`${slotToTimeStr(start)}-${slotToTimeStr(i)}`);
      start = null;
    }
  }
  if (start !== null) {
    out.push(`${slotToTimeStr(start)}-24:00`);
  }
  return out;
}

function scheduleToSlotMatrix(schedule) {
  const src = schedule || DEFAULT_WEEKLY_SCHEDULE;
  const matrix = {};
  for (const day of WEEKDAY_KEYS) {
    matrix[day] = rangesToSlots(src[day] || []);
  }
  return matrix;
}

function slotMatrixToSchedule(matrix) {
  const out = {};
  for (const day of WEEKDAY_KEYS) {
    out[day] = slotsToRanges(matrix[day]);
  }
  return out;
}

function isComfortAtSchedule(schedule, dt = new Date()) {
  const src = schedule || DEFAULT_WEEKLY_SCHEDULE;
  const jsDay = dt.getDay();
  const dayKey = WEEKDAY_KEYS[jsDay === 0 ? 6 : jsDay - 1];
  const slot = dt.getHours() * 2 + (dt.getMinutes() >= 30 ? 1 : 0);
  const slots = rangesToSlots(src[dayKey] || []);
  return Boolean(slots[slot]);
}

function collectEditableScheduleTargets(layout, cs) {
  const targets = [];
  if (!layout) return targets;
  for (const apt of layout.apartments || []) {
    targets.push({
      scope: "apartment",
      target_id: apt.apartment_id,
      label: `${cs ? "Byt" : "Apt"}: ${apt.name}`,
      schedule: apt.weekly_schedule || DEFAULT_WEEKLY_SCHEDULE,
    });
    for (const rm of apt.rooms || []) {
      const rmMode = rm.room_schedule_mode || rm.card?.room_schedule_mode;
      if (rmMode === "room") {
        targets.push({
          scope: "room",
          target_id: rm.zone_id,
          label: `${apt.name} • ${rm.zone_name}`,
          schedule:
            rm.card?.weekly_schedule ||
            rm.weekly_schedule ||
            DEFAULT_WEEKLY_SCHEDULE,
        });
      }
    }
  }
  for (const rm of layout.unassigned_rooms || []) {
    targets.push({
      scope: "room",
      target_id: rm.zone_id,
      label: rm.zone_name,
      schedule:
        rm.card?.weekly_schedule || rm.weekly_schedule || DEFAULT_WEEKLY_SCHEDULE,
    });
  }
  return targets;
}

const WEEKLY_SCHEDULE_STYLES = `
  .ws-wrap { display: flex; flex-direction: column; gap: 10px; }
  .ws-top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
  .ws-tabs { display: flex; flex-wrap: wrap; gap: 6px; }
  .ws-tab {
    padding: 5px 10px; border-radius: 999px;
    border: 1px solid rgba(255,255,255,0.12); background: #262626;
    color: #cfcfcf; font-size: 12px; font-weight: 500; cursor: pointer;
  }
  .ws-tab.active {
    border-color: #d4842a; background: rgba(212,132,42,0.18); color: #ffb74d; font-weight: 600;
  }
  .ws-presets { display: flex; flex-wrap: wrap; gap: 6px; }
  .ws-preset-btn {
    padding: 5px 10px; border-radius: 999px;
    border: 1px solid rgba(212,132,42,0.35); background: rgba(212,132,42,0.1);
    color: #ffd08a; font-size: 11px; font-weight: 500; cursor: pointer;
  }
  .ws-preset-btn:hover { background: rgba(212,132,42,0.22); }
  .ws-preset-btn.eco {
    border-color: rgba(102,187,106,0.35); background: rgba(102,187,106,0.1); color: #a5d6a7;
  }
  .ws-grid-card {
    background: #202020; border: 1px solid rgba(255,255,255,0.08);
    border-radius: 16px; padding: 10px 10px 12px;
    display: flex; flex-direction: column; gap: 4px;
    user-select: none; touch-action: none;
  }
  .ws-axis {
    display: grid; grid-template-columns: 32px 1fr; align-items: center; gap: 6px;
    padding-bottom: 2px;
  }
  .ws-axis-marks {
    display: grid; grid-template-columns: repeat(8, 1fr); font-size: 10px;
    color: #7d7d7d; font-variant-numeric: tabular-nums;
  }
  .ws-row {
    display: grid; grid-template-columns: 32px 1fr; align-items: center; gap: 6px;
  }
  .ws-day {
    font-size: 11px; font-weight: 600; color: #cccccc; text-align: left;
    background: transparent; border: none; padding: 0; cursor: pointer;
  }
  .ws-day.focused { color: #ffb74d; }
  .ws-slots {
    display: grid; grid-template-columns: repeat(48, 1fr);
    gap: 1px; background: #161616; padding: 2px; border-radius: 6px;
  }
  .ws-cell {
    height: 22px; background: #263428; border-radius: 2px; cursor: crosshair;
    transition: background 0.06s ease;
  }
  .ws-cell.hr-start { border-left: 1px solid rgba(255,255,255,0.08); }
  .ws-cell.major { border-left: 1px solid rgba(255,255,255,0.22); }
  .ws-cell.comfort { background: #d4842a; }
  .ws-cell:hover { filter: brightness(1.18); }
  .ws-legend {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 8px; font-size: 11px; color: #aaaaaa; padding: 2px 2px 0;
  }
  .ws-legend-items { display: flex; align-items: center; gap: 12px; }
  .ws-swatch {
    display: inline-block; width: 10px; height: 10px; border-radius: 3px;
    margin-right: 4px; vertical-align: -1px;
  }
  .ws-summary {
    background: #242424; border: 1px solid rgba(255,255,255,0.07);
    border-radius: 10px; padding: 8px 10px; font-size: 12px; color: #e2e2e2;
    font-variant-numeric: tabular-nums;
  }
  .ws-footer {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
  }
  .ws-status { font-size: 12px; color: #66bb6a; font-weight: 500; }
  .ws-status.err { color: #ff6b6b; }
  .ws-save-btn {
    padding: 8px 16px; border-radius: 10px; border: none;
    background: #d4842a; color: #ffffff; font-size: 13px; font-weight: 600; cursor: pointer;
  }
  .ws-save-btn:hover { background: #e09134; }
  .ws-save-btn:disabled { opacity: 0.55; cursor: not-allowed; }
`;

function renderWeeklyScheduleEditor(hostEl, {
  hass,
  shadowRoot,
  layout,
  initialScope,
  initialTargetId,
  onSaved,
  onBack,
}) {
  const cs = isCzech(hass);
  hostEl.innerHTML = "";
  const targets = collectEditableScheduleTargets(layout, cs);
  const wrap = document.createElement("div");
  wrap.className = "ws-wrap";

  if (targets.length === 0) {
    const empty = document.createElement("div");
    empty.className = "ws-summary";
    empty.textContent = cs
      ? "Pro toto nastavení není žádný byt ani místnost s týdenním rozvrhem."
      : "No apartment or room weekly schedule is configured yet.";
    if (onBack) {
      const top = document.createElement("div");
      top.className = "ws-top";
      const backBtn = document.createElement("button");
      backBtn.type = "button";
      backBtn.className = "cal-back";
      backBtn.innerHTML = `<ha-icon icon="mdi:arrow-left" style="--mdc-icon-size:15px;"></ha-icon><span>${cs ? "Zpět" : "Back"}</span>`;
      backBtn.addEventListener("click", onBack);
      top.appendChild(backBtn);
      wrap.appendChild(top);
    }
    wrap.appendChild(empty);
    hostEl.appendChild(wrap);
    return;
  }

  let activeIdx = targets.findIndex(
    (t) => t.scope === initialScope && t.target_id === initialTargetId
  );
  if (activeIdx < 0) activeIdx = 0;

  let matrix = scheduleToSlotMatrix(targets[activeIdx].schedule);
  let focusedDay = WEEKDAY_KEYS[0];
  let dirty = false;
  let painting = false;
  let paintValue = true;

  const dayLabels = cs
    ? ["Po", "Út", "St", "Čt", "Pá", "So", "Ne"]
    : ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

  // Top bar (back + target selector tabs when > 1)
  const topRow = document.createElement("div");
  topRow.className = "ws-top";
  if (onBack) {
    const backBtn = document.createElement("button");
    backBtn.type = "button";
    backBtn.className = "cal-back";
    backBtn.innerHTML = `<ha-icon icon="mdi:arrow-left" style="--mdc-icon-size:15px;"></ha-icon><span>${cs ? "Zpět" : "Back"}</span>`;
    backBtn.addEventListener("click", onBack);
    topRow.appendChild(backBtn);
  }
  const tabsDiv = document.createElement("div");
  tabsDiv.className = "ws-tabs";
  topRow.appendChild(tabsDiv);
  wrap.appendChild(topRow);

  // Quick preset buttons
  const presetsDiv = document.createElement("div");
  presetsDiv.className = "ws-presets";
  const summaryDiv = document.createElement("div");
  summaryDiv.className = "ws-summary";
  const gridCard = document.createElement("div");
  gridCard.className = "ws-grid-card";
  const footerDiv = document.createElement("div");
  footerDiv.className = "ws-footer";
  const statusEl = document.createElement("span");
  statusEl.className = "ws-status";
  const saveBtn = document.createElement("button");
  saveBtn.type = "button";
  saveBtn.className = "ws-save-btn";
  saveBtn.textContent = cs ? "Uložit kalendář" : "Save Schedule";
  footerDiv.appendChild(statusEl);
  footerDiv.appendChild(saveBtn);

  wrap.appendChild(presetsDiv);
  wrap.appendChild(gridCard);
  wrap.appendChild(summaryDiv);
  wrap.appendChild(footerDiv);
  hostEl.appendChild(wrap);

  const updateSummary = () => {
    const dIdx = WEEKDAY_KEYS.indexOf(focusedDay);
    const lbl = dayLabels[dIdx] || focusedDay;
    const ranges = slotsToRanges(matrix[focusedDay]);
    summaryDiv.textContent =
      ranges.length > 0
        ? `${lbl} (${cs ? "Comfort" : "Comfort"}): ${ranges.join(", ")}`
        : `${lbl}: ${cs ? "Celý den Eco" : "All day Eco"}`;
  };

  const renderTabs = () => {
    tabsDiv.innerHTML = "";
    if (targets.length <= 1 && !onBack) {
      const singleLbl = document.createElement("span");
      singleLbl.style.cssText = "font-size:13px;font-weight:600;color:#fff;";
      singleLbl.textContent = targets[0].label;
      tabsDiv.appendChild(singleLbl);
      return;
    }
    targets.forEach((t, idx) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = `ws-tab${idx === activeIdx ? " active" : ""}`;
      b.textContent = t.label;
      b.addEventListener("click", () => {
        activeIdx = idx;
        matrix = scheduleToSlotMatrix(targets[activeIdx].schedule);
        dirty = false;
        statusEl.textContent = "";
        renderTabs();
        renderGrid();
      });
      tabsDiv.appendChild(b);
    });
  };

  const applyCellVisual = (cellEl, on) => {
    cellEl.classList.toggle("comfort", on);
  };

  const renderGrid = () => {
    gridCard.innerHTML = "";

    const axis = document.createElement("div");
    axis.className = "ws-axis";
    axis.appendChild(document.createElement("div"));
    const marks = document.createElement("div");
    marks.className = "ws-axis-marks";
    for (const h of ["00", "03", "06", "09", "12", "15", "18", "21"]) {
      const s = document.createElement("span");
      s.textContent = h;
      marks.appendChild(s);
    }
    axis.appendChild(marks);
    gridCard.appendChild(axis);

    WEEKDAY_KEYS.forEach((day, dIdx) => {
      const row = document.createElement("div");
      row.className = "ws-row";
      const dBtn = document.createElement("button");
      dBtn.type = "button";
      dBtn.className = `ws-day${day === focusedDay ? " focused" : ""}`;
      dBtn.textContent = dayLabels[dIdx];
      dBtn.addEventListener("click", () => {
        focusedDay = day;
        renderGrid();
      });
      row.appendChild(dBtn);

      const slotsWrap = document.createElement("div");
      slotsWrap.className = "ws-slots";
      for (let i = 0; i < SLOTS_PER_DAY; i += 1) {
        const cell = document.createElement("div");
        cell.className = "ws-cell";
        if (i % 12 === 0 && i > 0) cell.classList.add("major");
        else if (i % 2 === 0 && i > 0) cell.classList.add("hr-start");
        if (matrix[day][i]) cell.classList.add("comfort");
        cell.dataset.wsDay = day;
        cell.dataset.wsSlot = String(i);
        cell.title = `${dayLabels[dIdx]} ${slotToTimeStr(i)}–${slotToTimeStr(i + 1)}`;
        slotsWrap.appendChild(cell);
      }
      row.appendChild(slotsWrap);
      gridCard.appendChild(row);
    });

    const legend = document.createElement("div");
    legend.className = "ws-legend";
    legend.innerHTML = `
      <div class="ws-legend-items">
        <span><span class="ws-swatch" style="background:#d4842a;"></span>Comfort</span>
        <span><span class="ws-swatch" style="background:#263428;border:1px solid #48634c;"></span>Eco</span>
      </div>
      <span>${cs ? "Klikej nebo táhni přes půlhodiny" : "Click or drag across 30-min slots"}</span>
    `;
    gridCard.appendChild(legend);
    updateSummary();
  };

  const paintTargetCell = (cell) => {
    if (!cell?.dataset?.wsDay) return;
    const day = cell.dataset.wsDay;
    const slot = Number(cell.dataset.wsSlot);
    if (!Number.isInteger(slot) || slot < 0 || slot >= SLOTS_PER_DAY) return;
    focusedDay = day;
    if (matrix[day][slot] !== paintValue) {
      matrix[day][slot] = paintValue;
      dirty = true;
      statusEl.textContent = "";
      statusEl.className = "ws-status";
      applyCellVisual(cell, paintValue);
    }
    updateSummary();
  };

  gridCard.addEventListener("pointerdown", (ev) => {
    const cell = ev.target?.closest?.(".ws-cell");
    if (!cell) return;
    ev.preventDefault();
    const day = cell.dataset.wsDay;
    const slot = Number(cell.dataset.wsSlot);
    painting = true;
    paintValue = !matrix[day][slot];
    gridCard.setPointerCapture?.(ev.pointerId);
    paintTargetCell(cell);
  });
  gridCard.addEventListener("pointermove", (ev) => {
    if (!painting) return;
    const hit = shadowRoot?.elementFromPoint?.(ev.clientX, ev.clientY);
    const cell = hit?.closest?.(".ws-cell");
    if (cell) paintTargetCell(cell);
  });
  const stopPaint = () => {
    painting = false;
  };
  gridCard.addEventListener("pointerup", stopPaint);
  gridCard.addEventListener("pointercancel", stopPaint);

  const addPreset = (label, fn, ecoStyle = false) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `ws-preset-btn${ecoStyle ? " eco" : ""}`;
    btn.textContent = label;
    btn.addEventListener("click", () => {
      fn();
      dirty = true;
      statusEl.textContent = "";
      statusEl.className = "ws-status";
      renderGrid();
    });
    presetsDiv.appendChild(btn);
  };

  addPreset(cs ? "Ráno + Večer" : "Morning + Evening", () => {
    matrix = scheduleToSlotMatrix(DEFAULT_WEEKLY_SCHEDULE);
  });
  addPreset(cs ? "Po → Po–Pá" : "Copy Mon → Mon–Fri", () => {
    const monCopy = [...matrix.mon];
    for (const d of ["tue", "wed", "thu", "fri"]) matrix[d] = [...monCopy];
  });
  addPreset(cs ? "Vše Comfort" : "All Comfort", () => {
    for (const d of WEEKDAY_KEYS) matrix[d] = new Array(SLOTS_PER_DAY).fill(true);
  });
  addPreset(
    cs ? "Vše Eco" : "All Eco",
    () => {
      for (const d of WEEKDAY_KEYS) matrix[d] = new Array(SLOTS_PER_DAY).fill(false);
    },
    true
  );

  saveBtn.addEventListener("click", async () => {
    const target = targets[activeIdx];
    const nextSched = slotMatrixToSchedule(matrix);
    saveBtn.disabled = true;
    statusEl.className = "ws-status";
    statusEl.textContent = cs ? "Ukládání…" : "Saving…";
    try {
      const resp = await hass.callWS({
        type: "zonetherm/set_weekly_schedule",
        scope: target.scope,
        target_id: target.target_id,
        schedule: nextSched,
      });
      target.schedule = resp.schedule || nextSched;
      dirty = false;
      statusEl.textContent = cs ? "Rozvrh uložen" : "Schedule saved";
      if (resp.layout && typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("zonetherm-layout-updated", { detail: resp.layout })
        );
      }
      if (onSaved && resp.layout) {
        onSaved(resp.layout, target);
      }
    } catch (err) {
      statusEl.className = "ws-status err";
      statusEl.textContent = err?.message || (cs ? "Chyba uložení" : "Save error");
    } finally {
      saveBtn.disabled = false;
    }
  });

  renderTabs();
  renderGrid();
}

function toggleZoneBoost(hass, cfg, boostActive, options = {}) {
  if (!hass) return;
  const virtualEnt = cfg?.virtual_valve_entity || cfg?.virtual_entity;
  const boostEnt = deriveBoostEntity(cfg);
  const targetEnt = virtualEnt || boostEnt;
  if (boostActive && !options.forceStart) {
    hass.callService("zonetherm", "boost_zone", {
      entity_id: targetEnt,
      duration_minutes: 0,
    });
  } else if (
    options.indefinite ||
    options.duration_minutes !== undefined ||
    options.temp_offset !== undefined
  ) {
    const data = { entity_id: targetEnt };
    if (options.indefinite) {
      data.indefinite = true;
    } else if (options.duration_minutes !== undefined) {
      data.duration_minutes = options.duration_minutes;
    }
    if (options.temp_offset !== undefined) {
      data.temp_offset = options.temp_offset;
    }
    hass.callService("zonetherm", "boost_zone", data);
  } else if (boostEnt) {
    hass.callService("button", "press", { entity_id: boostEnt });
  } else if (virtualEnt) {
    hass.callService("zonetherm", "boost_zone", { entity_id: virtualEnt });
  }
}

function getZoneThermSig(hass) {
  if (!hass || !hass.states) return "";
  const keys = Object.keys(hass.states)
    .filter((k) => k.includes("zonetherm_"))
    .sort();
  const dryAttrs = hass.states[DEFAULT_DRY_RUN_ENTITY]?.attributes || {};
  return [
    keys.join(","),
    dryAttrs.boiler_entity || "",
    dryAttrs.season_entity || "",
    hass.language || "",
  ].join("|");
}

/* ============================================================================
 * HeatingPillCard & HeatingPillCardEditor
 * ========================================================================== */

const PILL_CARD_SCHEMA = [
  { name: "room_name", selector: { text: {} } },
  { name: "icon", selector: { icon: {} } },
  { name: "temp_entity", selector: { entity: { domain: "sensor" } } },
  {
    name: "temp_battery_entity",
    selector: { entity: { domain: "sensor", device_class: "battery" } },
  },
  {
    name: "comfort_entity",
    selector: { entity: { domain: ["input_number", "number"] } },
  },
  {
    name: "eco_entity",
    selector: { entity: { domain: ["input_number", "number"] } },
  },
  {
    name: "valve_entity",
    selector: { entity: { domain: ["number", "sensor"] } },
  },
  {
    name: "valve_entity_2",
    selector: { entity: { domain: ["number", "sensor"] } },
  },
  {
    name: "virtual_valve_entity",
    selector: { entity: { domain: "sensor" } },
  },
  {
    name: "battery_entity",
    selector: { entity: { domain: "sensor", device_class: "battery" } },
  },
  {
    name: "battery_entity_2",
    selector: { entity: { domain: "sensor", device_class: "battery" } },
  },
  {
    name: "holiday_entity",
    selector: { entity: { domain: ["input_boolean", "switch"] } },
  },
  {
    name: "apt_holiday_entity",
    selector: { entity: { domain: ["input_boolean", "switch"] } },
  },
  {
    name: "boiler_entity",
    selector: { entity: { domain: "switch" } },
  },
  {
    name: "delta_on_entity",
    selector: { entity: { domain: ["number", "input_number"] } },
  },
  {
    name: "delta_off_entity",
    selector: { entity: { domain: ["number", "input_number"] } },
  },
  { name: "night_lock_enabled", selector: { boolean: {} } },
  { name: "night_start", selector: { text: {} } },
  { name: "night_end", selector: { text: {} } },
  {
    name: "night_lock_entity",
    selector: {
      entity: { domain: ["input_boolean", "switch", "binary_sensor"] },
    },
  },
  { name: "chart_url", selector: { text: {} } },
  { name: "popup_hash", selector: { text: {} } },
];

const PILL_EDITOR_LABELS = {
  room_name: "Zone Name",
  icon: "Room Icon",
  temp_entity: "Room Temperature Sensor",
  temp_battery_entity: "Thermometer Battery (Optional)",
  comfort_entity: "Comfort Target Temperature",
  eco_entity: "Eco Target Temperature",
  valve_entity: "Primary TRV Valve",
  valve_entity_2: "Secondary TRV Valve (Optional)",
  virtual_valve_entity: "Virtual Valve Demand Sensor",
  battery_entity: "Primary TRV Battery (Optional)",
  battery_entity_2: "Secondary TRV Battery (Optional)",
  holiday_entity: "Room Away / Holiday Toggle (Optional)",
  apt_holiday_entity: "Apartment Away / Holiday Toggle (Optional)",
  boiler_entity: "Boiler / Heating Switch",
  delta_on_entity: "Boiler Start Hysteresis (Delta On)",
  delta_off_entity: "Boiler Stop Hysteresis (Delta Off)",
  night_lock_enabled: "Enable Night Silent Lock",
  night_start: "Night Lock Start (HH:MM, Optional)",
  night_end: "Night Lock End (HH:MM, Optional)",
  night_lock_entity: "Night Lock State Entity (Optional)",
  chart_url: "External Chart / Dashboard URL (Optional)",
  popup_hash: "Custom Tap Navigation Hash (Optional override)",
};

class HeatingPillCardEditor extends HTMLElement {
  constructor() {
    super();
    this._rooms = [];
    this._roomsLoaded = false;
  }

  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._form) {
      this._form.hass = hass;
    }
    if (hass && !this._roomsLoaded) {
      this._fetchRooms();
    }
  }

  async _fetchRooms() {
    this._roomsLoaded = true;
    try {
      const layout = await this._hass.callWS({
        type: "zonetherm/dashboard_config",
      });
      const list = [];
      for (const apt of layout?.apartments || []) {
        for (const rm of apt.rooms || []) {
          list.push({
            id: rm.zone_id,
            label: `${apt.name} — ${rm.zone_name}`,
            card: rm.card,
          });
        }
      }
      for (const rm of layout?.unassigned_rooms || []) {
        list.push({
          id: rm.zone_id,
          label: rm.zone_name,
          card: rm.card,
        });
      }
      this._rooms = list;
      this._updatePresetSelect();
    } catch (_err) {
      this._rooms = [];
    }
  }

  _updatePresetSelect() {
    if (!this._presetSelect) return;
    const cs = isCzech(this._hass);
    const placeholder = cs
      ? "— Předvyplnit z místnosti ZoneTherm —"
      : "— Pre-fill from ZoneTherm Room —";
    this._presetSelect.innerHTML = "";
    const defOpt = document.createElement("option");
    defOpt.value = "";
    defOpt.textContent = placeholder;
    this._presetSelect.appendChild(defOpt);
    for (const item of this._rooms) {
      const opt = document.createElement("option");
      opt.value = item.id;
      opt.textContent = item.label;
      this._presetSelect.appendChild(opt);
    }
  }

  _render() {
    if (!this._form) {
      this.innerHTML = "";
      const wrapper = document.createElement("div");
      wrapper.style.cssText =
        "display:flex;flex-direction:column;gap:12px;margin-bottom:8px;";

      const prefillBox = document.createElement("div");
      prefillBox.style.cssText =
        "display:flex;flex-direction:column;gap:6px;padding:10px 12px;border-radius:10px;background:var(--secondary-background-color,rgba(255,255,255,0.05));border:1px solid var(--divider-color,rgba(255,255,255,0.12));";

      const label = document.createElement("label");
      label.textContent = isCzech(this._hass)
        ? "Rychlé předvyplnění z ZoneTherm"
        : "Quick Pre-fill from ZoneTherm";
      label.style.cssText =
        "font-size:12px;font-weight:600;color:var(--secondary-text-color);";

      this._presetSelect = document.createElement("select");
      this._presetSelect.style.cssText =
        "padding:8px 10px;border-radius:8px;background:var(--card-background-color,#1c1c1c);color:var(--primary-text-color,#fff);border:1px solid var(--divider-color,rgba(255,255,255,0.18));font-size:14px;";
      this._presetSelect.addEventListener("change", (ev) => {
        const picked = this._rooms.find((r) => r.id === ev.target.value);
        if (!picked) return;
        const { type: _omit, ...roomFields } = picked.card;
        this._config = {
          type: this._config?.type || "custom:zonetherm-pill-card",
          ...roomFields,
          ...(this._config?.popup_hash ? { popup_hash: this._config.popup_hash } : {}),
        };
        if (this._form) {
          this._form.data = this._config;
        }
        this.dispatchEvent(
          new CustomEvent("config-changed", {
            detail: { config: this._config },
            bubbles: true,
            composed: true,
          })
        );
        ev.target.value = "";
      });

      prefillBox.appendChild(label);
      prefillBox.appendChild(this._presetSelect);
      wrapper.appendChild(prefillBox);

      this._form = document.createElement("ha-form");
      this._form.schema = PILL_CARD_SCHEMA;
      this._form.computeLabel = (schema) =>
        PILL_EDITOR_LABELS[schema.name] || schema.name;
      this._form.addEventListener("value-changed", (ev) => {
        ev.stopPropagation();
        this._config = {
          type: "custom:zonetherm-pill-card",
          ...(this._config || {}),
          ...(ev.detail.value || {}),
        };
        this.dispatchEvent(
          new CustomEvent("config-changed", {
            detail: { config: this._config },
            bubbles: true,
            composed: true,
          })
        );
      });
      wrapper.appendChild(this._form);
      this.appendChild(wrapper);
      this._updatePresetSelect();
    }
    this._form.hass = this._hass;
    this._form.data = {
      night_lock_enabled: true,
      ...(this._config || {}),
    };
  }
}

const MDI_FIRE_PATH =
  "M17.66 11.2C17.43 10.9 17.15 10.64 16.89 10.38C16.22 9.78 15.46 9.35 14.82 8.72C13.33 7.26 13 4.85 13.95 3C13 3.23 12.17 3.75 11.46 4.32C8.87 6.4 7.85 10.07 9.07 13.22C9.11 13.32 9.15 13.42 9.15 13.55C9.15 13.77 9 13.97 8.8 14.05C8.57 14.15 8.33 14.09 8.14 13.93C8.08 13.88 8.04 13.83 8 13.76C6.87 12.33 6.69 10.28 7.45 8.64C5.78 10 4.87 12.3 5 14.47C5.06 14.97 5.12 15.47 5.29 15.97C5.43 16.57 5.7 17.17 6 17.7C7.08 19.43 8.95 20.67 10.96 20.92C13.1 21.19 15.39 20.8 17.03 19.32C18.86 17.66 19.5 15 18.56 12.72L18.43 12.46C18.22 12 17.66 11.2 17.66 11.2M14.5 17.5C14.22 17.74 13.76 18 13.4 18.1C12.28 18.5 11.16 17.94 10.5 17.28C11.69 17 12.4 16.12 12.61 15.23C12.78 14.43 12.46 13.77 12.33 13C12.21 12.26 12.23 11.63 12.5 10.94C12.69 11.32 12.89 11.7 13.13 12C13.9 13 15.11 13.44 15.37 14.8C15.41 14.94 15.43 15.08 15.43 15.23C15.46 16.05 15.1 16.95 14.5 17.5H14.5Z";

const SMALL_FLAME_PATH =
  "M12 5.2 C12 5.2 16.6 10.1 16.6 14.4 C16.6 17.2 14.6 19.3 12 19.3 C9.4 19.3 7.4 17.2 7.4 14.4 C7.4 10.1 12 5.2 12 5.2 Z M12 11.4 C12 11.4 10.1 13.7 10.1 15.2 C10.1 16.4 10.95 17.3 12 17.3 C13.05 17.3 13.9 16.4 13.9 15.2 C13.9 13.7 12 11.4 12 11.4 Z";

const MDI_RADIATOR_PATH =
  "M7.95,3L6.53,5.19L7.95,7.4H7.94L5.95,10.5L4.22,9.6L5.64,7.39L4.22,5.19L6.22,2.09L7.95,3M13.95,2.89L12.53,5.1L13.95,7.3L13.94,7.31L11.95,10.4L10.22,9.5L11.64,7.3L10.22,5.1L12.22,2L13.95,2.89M20,2.89L18.56,5.1L20,7.3V7.31L18,10.4L16.25,9.5L17.67,7.3L16.25,5.1L18.25,2L20,2.89M2,22V14A2,2 0 0,1 4,12H20A2,2 0 0,1 22,14V22H20V20H4V22H2M6,14A1,1 0 0,0 5,15V17A1,1 0 0,0 6,18A1,1 0 0,0 7,17V15A1,1 0 0,0 6,14M10,14A1,1 0 0,0 9,15V17A1,1 0 0,0 10,18A1,1 0 0,0 11,17V15A1,1 0 0,0 10,14M14,14A1,1 0 0,0 13,15V17A1,1 0 0,0 14,18A1,1 0 0,0 15,17V15A1,1 0 0,0 14,14M18,14A1,1 0 0,0 17,15V17A1,1 0 0,0 18,18A1,1 0 0,0 19,17V15A1,1 0 0,0 18,14Z";

let _flameMaskCounter = 0;

class HeatingPillCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._offMaskId = `zt-fire-off-${++_flameMaskCounter}`;
    this._lastFlameVariant = null;
  }

  static getConfigElement() {
    return document.createElement("zonetherm-pill-card-editor");
  }

  static getStubConfig(hass) {
    const dryAttrs = hass?.states?.[DEFAULT_DRY_RUN_ENTITY]?.attributes || {};
    const states = hass?.states || {};
    const virtualEntity = Object.keys(states).find(
      (eid) => eid.startsWith("sensor.zonetherm_") && eid.endsWith("_virtual_valve")
    );
    const stub = {
      room_name: isCzech(hass) ? "Obývací pokoj" : "Living Room",
      temp_entity: "sensor.living_room_temperature",
      comfort_entity: "number.zonetherm_living_room_comfort_temp",
      eco_entity: "number.zonetherm_living_room_eco_temp",
      valve_entity: "number.living_room_valve_position",
      virtual_valve_entity:
        virtualEntity || "sensor.zonetherm_living_room_virtual_valve",
      delta_on_entity: DEFAULT_DELTA_ON_ENTITY,
      delta_off_entity: DEFAULT_DELTA_OFF_ENTITY,
    };
    if (dryAttrs.boiler_entity) stub.boiler_entity = dryAttrs.boiler_entity;
    return stub;
  }

  setConfig(config) {
    if (!config) {
      throw new Error("Invalid configuration for HeatingPillCard");
    }
    this._config = { ...config };
    this._ensureDom();
    this._update();
  }

  set hass(hass) {
    this._hass = hass;
    this._ensureDom();
    this._update();
    syncActivePopupHass(hass);
  }

  disconnectedCallback() {
    this._stopCountdown();
  }

  _stopCountdown() {
    if (this._countdownTimer) {
      clearInterval(this._countdownTimer);
      this._countdownTimer = null;
    }
    this._countdownUntilIso = null;
    const cdEl = this.shadowRoot?.querySelector(".post-vent-countdown");
    if (cdEl) {
      cdEl.style.display = "none";
      cdEl.textContent = "";
    }
  }

  _startCountdown(untilIso) {
    const targetMs = Date.parse(untilIso);
    const cdEl = this.shadowRoot?.querySelector(".post-vent-countdown");
    if (!Number.isFinite(targetMs) || !cdEl) {
      this._stopCountdown();
      return;
    }
    const render = () => {
      const remSec = Math.max(0, Math.ceil((targetMs - Date.now()) / 1000));
      const mm = String(Math.floor(remSec / 60)).padStart(2, "0");
      const ss = String(remSec % 60).padStart(2, "0");
      cdEl.textContent = `${mm}:${ss}`;
      cdEl.style.display = "inline";
      if (remSec <= 0 && this._countdownTimer) {
        clearInterval(this._countdownTimer);
        this._countdownTimer = null;
      }
    };
    if (this._countdownUntilIso !== untilIso || !this._countdownTimer) {
      if (this._countdownTimer) {
        clearInterval(this._countdownTimer);
      }
      this._countdownUntilIso = untilIso;
      render();
      this._countdownTimer = setInterval(render, 1000);
    } else {
      render();
    }
  }

  getCardSize() {
    return 2;
  }

  _ensureDom() {
    if (this._initialized) return;
    this._initialized = true;
    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          font-family: var(--primary-font-family, Roboto, sans-serif);
        }
        .pill-card {
          display: grid;
          grid-template-columns: 175px 1fr 56px;
          align-items: center;
          gap: 10px;
          height: 102px;
          padding: 14px 18px;
          background: #1e1e1e;
          border-radius: 22px;
          border: 1px solid rgba(255, 255, 255, 0.06);
          box-sizing: border-box;
          color: #f2f2f2;
          cursor: pointer;
          user-select: none;
          transition: border-color 0.2s ease, background 0.2s ease, transform 0.1s ease;
        }
        .pill-card:hover {
          border-color: rgba(255, 255, 255, 0.14);
        }
        .pill-card.heating {
          border-color: rgba(212, 132, 42, 0.72);
          background: linear-gradient(135deg, #2b1e10 0%, #1e1e1e 65%);
        }
        .pill-card.heating:hover {
          border-color: #ff9800;
        }
        .pill-card.eco-heating {
          border-color: rgba(102, 187, 106, 0.72);
          background: linear-gradient(135deg, #172b19 0%, #1e1e1e 65%);
        }
        .pill-card.eco-heating:hover {
          border-color: #66bb6a;
        }
        .pill-card.holiday {
          border-color: rgba(186, 104, 200, 0.68);
          background: linear-gradient(135deg, #271a2d 0%, #1e1e1e 65%);
        }
        .pill-card.holiday:hover {
          border-color: #ba68c8;
        }
        .pill-card.boost {
          border-color: rgba(255, 213, 79, 0.75);
          background: linear-gradient(135deg, #2e2912 0%, #1e1e1e 65%);
        }
        .pill-card.boost:hover {
          border-color: #ffd54f;
        }
        .pill-card.window-open {
          border-color: rgba(79, 195, 247, 0.68);
          background: linear-gradient(135deg, #162636 0%, #1e1e1e 65%);
        }
        .pill-card.window-open:hover {
          border-color: #4fc3f7;
        }
        .pill-card.anti-freeze {
          border-color: rgba(77, 208, 225, 0.78);
          background: linear-gradient(135deg, #122c33 0%, #1e1e1e 65%);
        }
        .pill-card.anti-freeze:hover {
          border-color: #4dd0e1;
        }
        .pill-card.sensor-disconnected {
          border-color: rgba(255, 82, 82, 0.72);
          background: linear-gradient(135deg, #2b1818 0%, #1e1e1e 65%);
        }
        .pill-card.sensor-disconnected:hover {
          border-color: #ff5252;
        }
        .pill-card:active {
          transform: scale(0.99);
        }
        .left-col {
          display: flex;
          flex-direction: column;
          justify-content: space-between;
          height: 100%;
          min-width: 0;
          overflow: hidden;
        }
        .room-row {
          display: flex;
          align-items: center;
          gap: 6px;
          min-width: 0;
          overflow: hidden;
        }
        .room-icon {
          --mdc-icon-size: 15px;
          color: #9e9e9e;
          flex-shrink: 0;
          display: none;
        }
        .room-icon.visible {
          display: inline-flex;
        }
        .room-name {
          font-size: 15px;
          font-weight: 600;
          color: #e6e6e6;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
          min-width: 0;
        }
        .valves-block {
          display: flex;
          flex-direction: column;
          gap: 2px;
          min-width: 0;
        }
        .meta-row {
          display: flex;
          align-items: center;
          gap: 5px;
          font-size: 12px;
          color: #9e9e9e;
        }
        .valve-subtitle {
          font-size: 11px;
          color: #777777;
          letter-spacing: 0.01em;
          line-height: 1.1;
        }
        .valve-readout {
          font-size: 15px;
          font-weight: 600;
          color: #888888;
          line-height: 1.15;
        }
        .valve-readout.active {
          color: #b87324;
        }
        .valve-readout.eco-heating {
          color: #66bb6a;
        }
        .valve-readout.boost {
          color: #ffd54f;
        }
        .valve-readout.anti-freeze {
          color: #4dd0e1;
        }
        .valve-readout.holiday {
          color: #ba68c8;
        }
        .battery-badge {
          display: inline-flex;
          align-items: center;
          gap: 1px;
          color: #888888;
          font-size: 11px;
          font-weight: 500;
          white-space: nowrap;
          flex-shrink: 0;
        }
        .battery-badge.low {
          color: #ff6b6b;
          font-weight: 600;
        }
        .battery-badge ha-icon {
          --mdc-icon-size: 13px;
        }
        .boost-alert-icon {
          display: none;
          color: #ffd54f;
          --mdc-icon-size: 15px;
        }
        .boost-alert-icon.visible {
          display: inline-flex;
        }
        .boost-countdown {
          color: #ffd54f;
          font-size: 12px;
          font-weight: 600;
          font-variant-numeric: tabular-nums;
          white-space: nowrap;
        }
        .lock-icon {
          display: none;
          color: #888888;
          --mdc-icon-size: 14px;
        }
        .lock-icon.visible {
          display: inline-flex;
        }
        .heating-alert-icon {
          display: none;
          color: #ff9800;
          --mdc-icon-size: 15px;
        }
        .heating-alert-icon.eco {
          color: #66bb6a;
        }
        .heating-alert-icon.visible {
          display: inline-flex;
        }
        .holiday-alert-icon {
          display: none;
          color: #ba68c8;
          --mdc-icon-size: 14px;
        }
        .holiday-alert-icon.visible {
          display: inline-flex;
        }
        .sensor-alert-icon {
          display: none;
          color: #ff5252;
          --mdc-icon-size: 15px;
        }
        .sensor-alert-icon.visible {
          display: inline-flex;
        }
        .battery-alert-icon {
          display: none;
          color: #ff5252;
          --mdc-icon-size: 15px;
        }
        .battery-alert-icon.visible {
          display: inline-flex;
        }
        .temp-battery-badge {
          display: none;
          align-items: center;
          gap: 1px;
          color: #ff5252;
          font-size: 11px;
          font-weight: 600;
          white-space: nowrap;
        }
        .temp-battery-badge.visible {
          display: inline-flex;
        }
        .temp-battery-badge ha-icon {
          --mdc-icon-size: 13px;
        }
        .flow-alert-icon {
          display: none;
          color: #64b5f6;
          --mdc-icon-size: 15px;
        }
        .flow-alert-icon.visible {
          display: inline-flex;
        }
        .maintenance-alert-icon {
          display: none;
          color: #ff9800;
          --mdc-icon-size: 15px;
        }
        .maintenance-alert-icon.visible {
          display: inline-flex;
        }
        .trv-alert-icon {
          display: none;
          color: #ff5252;
          --mdc-icon-size: 15px;
        }
        .trv-alert-icon.visible {
          display: inline-flex;
        }
        .window-sensor-alert-icon {
          display: none;
          color: #ff7043;
          --mdc-icon-size: 15px;
        }
        .window-sensor-alert-icon.visible {
          display: inline-flex;
        }
        .window-alert-icon {
          display: none;
          color: #4fc3f7;
          --mdc-icon-size: 15px;
        }
        .window-alert-icon.visible {
          display: inline-flex;
        }
        .anti-freeze-alert-icon {
          display: none;
          color: #4dd0e1;
          --mdc-icon-size: 15px;
        }
        .anti-freeze-alert-icon.visible {
          display: inline-flex;
        }
        .post-vent-countdown {
          color: #4fc3f7;
          font-size: 12px;
          font-weight: 600;
          font-variant-numeric: tabular-nums;
          white-space: nowrap;
        }
        .center-col {
          position: relative;
          width: 100%;
          height: 74px;
          display: flex;
          align-items: center;
          padding: 0 8px;
          box-sizing: border-box;
        }
        .axis-track {
          position: relative;
          height: 4px;
          width: 100%;
          border-radius: 999px;
          background: linear-gradient(
            90deg,
            rgba(79, 140, 255, 0.48) 0%,
            rgba(255, 255, 255, 0.16) 50%,
            rgba(212, 132, 42, 0.55) 100%
          );
        }
        .target-tick {
          position: absolute;
          left: 50%;
          bottom: 4px;
          transform: translateX(-50%);
          display: flex;
          flex-direction: column;
          align-items: center;
          pointer-events: none;
        }
        .target-label {
          font-size: 16px;
          font-weight: 700;
          color: #d4842a;
          margin-bottom: 3px;
          line-height: 1;
          white-space: nowrap;
        }
        .target-bar {
          width: 2px;
          height: 10px;
          border-radius: 1px;
          background: #d4842a;
        }
        .current-tick {
          position: absolute;
          top: -2px;
          transform: translateX(-50%);
          display: flex;
          flex-direction: column;
          align-items: center;
          transition: left 0.4s ease;
          pointer-events: none;
        }
        .current-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: #ffffff;
          box-shadow: 0 0 6px rgba(255, 255, 255, 0.5);
          margin-bottom: 4px;
        }
        .current-label {
          font-size: 13px;
          font-weight: 500;
          color: #cccccc;
          line-height: 1;
          white-space: nowrap;
        }
        .current-tick.heating .current-dot {
          background: #ff9800;
          box-shadow: 0 0 8px rgba(255, 152, 0, 0.65);
        }
        .current-tick.heating .current-label {
          color: #ffb74d;
          font-weight: 600;
        }
        .current-tick.eco-heating .current-dot {
          background: #66bb6a;
          box-shadow: 0 0 8px rgba(102, 187, 106, 0.65);
        }
        .current-tick.eco-heating .current-label {
          color: #81c784;
          font-weight: 600;
        }
        .current-tick.holiday .current-dot {
          background: #ba68c8;
          box-shadow: 0 0 8px rgba(186, 104, 200, 0.6);
        }
        .current-tick.holiday .current-label {
          color: #ce93d8;
          font-weight: 600;
        }
        .current-tick.boost .current-dot {
          background: #ffd54f;
          box-shadow: 0 0 8px rgba(255, 213, 79, 0.7);
        }
        .current-tick.boost .current-label {
          color: #ffe082;
          font-weight: 700;
        }
        .current-tick.window-open .current-dot {
          background: #4fc3f7;
          box-shadow: 0 0 8px rgba(79, 195, 247, 0.65);
        }
        .current-tick.window-open .current-label {
          color: #4fc3f7;
          font-weight: 600;
        }
        .current-tick.anti-freeze .current-dot {
          background: #4dd0e1;
          box-shadow: 0 0 8px rgba(77, 208, 225, 0.7);
        }
        .current-tick.anti-freeze .current-label {
          color: #80deea;
          font-weight: 700;
        }
        .current-tick.sensor-disconnected .current-dot {
          background: #ff5252;
          box-shadow: 0 0 8px rgba(255, 82, 82, 0.7);
        }
        .current-tick.sensor-disconnected .current-label {
          color: #ff6b6b;
          font-weight: 700;
        }
        .right-col {
          display: flex;
          justify-content: flex-end;
          align-items: center;
        }
        .status-circle {
          width: 50px;
          height: 50px;
          border-radius: 50%;
          background: #2a2a2a;
          border: 2px solid #b87324;
          display: flex;
          align-items: center;
          justify-content: center;
          box-sizing: border-box;
          transition: all 0.25s ease;
          cursor: pointer;
        }
        .status-circle:hover {
          transform: scale(1.05);
        }
        .status-circle svg.status-svg {
          width: 24px;
          height: 24px;
          display: none;
        }
        .status-circle.boiler-on svg.status-svg {
          display: block;
          color: #ff9800;
        }
        .status-circle.flame-small svg.status-svg {
          width: 21px;
          height: 21px;
        }
        .status-circle.flame-normal svg.status-svg {
          width: 24px;
          height: 24px;
        }
        .status-circle.flame-large svg.status-svg {
          width: 34px;
          height: 34px;
        }
        .status-circle.flame-off svg.status-svg {
          width: 23px;
          height: 23px;
        }
        .status-circle.mode-comfort {
          border-color: #b87324;
        }
        .status-circle.mode-comfort.boiler-on svg.status-svg {
          color: #ff9800;
        }
        .status-circle.mode-comfort.want-heat {
          background: #966126;
          box-shadow: 0 0 12px rgba(150, 97, 38, 0.45);
        }
        .status-circle.mode-eco {
          border-color: #66bb6a;
        }
        .status-circle.mode-eco.boiler-on svg.status-svg {
          color: #66bb6a;
        }
        .status-circle.mode-eco.want-heat {
          background: #235c27;
          box-shadow: 0 0 12px rgba(102, 187, 106, 0.45);
        }
        .status-circle.mode-holiday {
          border-color: #ba68c8;
        }
        .status-circle.mode-holiday.boiler-on svg.status-svg {
          color: #ba68c8;
        }
        .status-circle.mode-holiday.want-heat {
          background: #5b2c6f;
          box-shadow: 0 0 12px rgba(186, 104, 200, 0.45);
        }
        .status-circle.mode-boost {
          border-color: #ffd54f;
        }
        .status-circle.mode-boost.boiler-on svg.status-svg {
          color: #ffd54f;
        }
        .status-circle.mode-boost.want-heat {
          background: #8a6d14;
          box-shadow: 0 0 12px rgba(255, 213, 79, 0.5);
        }
        .status-circle.mode-window {
          border-color: #4fc3f7;
        }
        .status-circle.mode-window.boiler-on svg.status-svg {
          color: #4fc3f7;
        }
        .status-circle.mode-anti-freeze {
          border-color: #4dd0e1;
        }
        .status-circle.mode-anti-freeze.boiler-on svg.status-svg {
          color: #4dd0e1;
        }
        .status-circle.mode-anti-freeze.want-heat {
          background: #135a68;
          box-shadow: 0 0 12px rgba(77, 208, 225, 0.5);
        }
        .status-circle.mode-sensor {
          border-color: #ff5252;
        }
        .status-circle.mode-sensor.boiler-on svg.status-svg {
          color: #ff5252;
        }
        .status-circle.boiler-on.want-heat svg.status-svg {
          color: #ffffff;
        }
        .status-circle.maintaining svg.status-svg,
        .status-circle[class*="mode-"].boiler-on.maintaining svg.status-svg {
          display: block;
          width: 24px;
          height: 24px;
          color: #ff9800;
        }
      </style>
      <div class="pill-card" role="button" tabindex="0">
        <div class="left-col">
          <div class="room-row">
            <ha-icon class="room-icon"></ha-icon>
            <span class="room-name"></span>
            <span class="battery-badge" style="display:none;">
              <ha-icon class="battery-icon" icon="mdi:battery"></ha-icon>
              <span class="battery-text"></span>
            </span>
          </div>
          <div class="valves-block">
            <span class="valve-subtitle">Real (Virtual)</span>
            <div class="meta-row">
              <span class="valve-readout" title="Real (Virtual)"></span>
              <ha-icon
                class="lock-icon"
                icon="mdi:lock"
                title="Night Silent Lock (21:00–07:00)"
              ></ha-icon>
              <ha-icon
                class="heating-alert-icon"
                icon="mdi:fire"
                title="Heating active"
              ></ha-icon>
              <ha-icon
                class="holiday-alert-icon"
                icon="mdi:airplane"
                title="Holiday mode"
              ></ha-icon>
              <ha-icon
                class="boost-alert-icon"
                icon="mdi:rocket-launch"
                title="Boost active"
              ></ha-icon>
              <span class="boost-countdown" style="display:none;"></span>
              <ha-icon
                class="window-alert-icon"
                icon="mdi:window-open-variant"
                title="Window open (ventilation)"
              ></ha-icon>
              <span class="post-vent-countdown" style="display:none;"></span>
              <ha-icon
                class="anti-freeze-alert-icon"
                icon="mdi:snowflake-alert"
                title="Anti-Freeze protection active"
              ></ha-icon>
              <ha-icon
                class="sensor-alert-icon"
                icon="mdi:thermometer-alert"
                title="Temperature sensor disconnected (> 15 min)"
              ></ha-icon>
              <ha-icon
                class="battery-alert-icon"
                icon="mdi:battery-alert"
                title="Low TRV battery"
              ></ha-icon>
              <span class="temp-battery-badge" title="Low thermometer battery">
                <ha-icon icon="mdi:thermometer"></ha-icon>
                <span class="temp-battery-text"></span>
              </span>
              <ha-icon
                class="trv-alert-icon"
                icon="mdi:radiator-off"
                title="TRV valve unavailable"
              ></ha-icon>
              <ha-icon
                class="window-sensor-alert-icon"
                icon="mdi:window-shutter-alert"
                title="Window sensor unavailable"
              ></ha-icon>
              <ha-icon
                class="flow-alert-icon"
                icon="mdi:waves"
                title="Opened for boiler minimum flow"
              ></ha-icon>
              <ha-icon
                class="maintenance-alert-icon"
                icon="mdi:radiator"
                title="Maintaining temperature"
              ></ha-icon>
            </div>
          </div>
        </div>
        <div class="center-col">
          <div class="axis-track">
            <div class="target-tick">
              <span class="target-label"></span>
              <span class="target-bar"></span>
            </div>
            <div class="current-tick">
              <span class="current-dot"></span>
              <span class="current-label"></span>
            </div>
          </div>
        </div>
        <div class="right-col">
          <div class="status-circle">
            <svg class="status-svg" viewBox="0 0 24 24" aria-hidden="true"></svg>
          </div>
        </div>
      </div>
    `;

    const handleActivate = () => {
      if (this._config.popup_hash) {
        navigateToHash(this._config.popup_hash);
      } else {
        openZoneThermPopup("room", this._config, this._hass);
      }
    };

    const card = this.shadowRoot.querySelector(".pill-card");
    card.addEventListener("click", handleActivate);
    card.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        handleActivate();
      }
    });

    const circleBtn = this.shadowRoot.querySelector(".status-circle");
    circleBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      toggleZoneBoost(this._hass, this._config, this._boostActive);
    });
  }

  _update() {
    if (!this._initialized || !this._hass || !this._config) return;
    const cfg = this._config;
    const hass = this._hass;

    const virtualValveEntity = cfg.virtual_valve_entity || cfg.virtual_entity;
    const virtualState = virtualValveEntity
      ? hass.states[virtualValveEntity]
      : null;
    const virtualAttrs = virtualState?.attributes || {};
    const vReq = readNum(hass, virtualValveEntity, 0);

    const hasBackendHoliday = virtualAttrs.holiday_active !== undefined;
    const isAptHoliday = hasBackendHoliday
      ? virtualAttrs.holiday_scope === "apartment"
      : Boolean(
          cfg.apt_holiday_entity &&
            hass.states[cfg.apt_holiday_entity]?.state === "on"
        );
    const isHoliday = hasBackendHoliday
      ? Boolean(virtualAttrs.holiday_active)
      : Boolean(
          (cfg.external_holiday_entity &&
            hass.states[cfg.external_holiday_entity]?.state === "on") ||
            (deriveZoneHolidayEntity(cfg) &&
              hass.states[deriveZoneHolidayEntity(cfg)]?.state === "on") ||
            isAptHoliday
        );

    const roomIconEl = this.shadowRoot.querySelector(".room-icon");
    if (cfg.icon) {
      roomIconEl.setAttribute("icon", cfg.icon);
      roomIconEl.classList.add("visible");
    } else {
      roomIconEl.classList.remove("visible");
    }

    const roomName =
      cfg.room_name ||
      cfg.name ||
      (isCzech(hass) ? "Místnost" : "Room");
    this.shadowRoot.querySelector(".room-name").textContent = roomName;

    // Valves: Real (or Simulated when dry-run active) vs Virtual Demand
    const dryRunEntity = cfg.dry_run_entity || DEFAULT_DRY_RUN_ENTITY;
    const dryRunState = hass.states[dryRunEntity];
    const dryRunOn = dryRunState?.state === "on";
    const dryAttrs = dryRunState?.attributes || {};

    const secondValveEntity = cfg.valve_entity_2 || cfg.valve_right_entity;
    const simValve = virtualState?.attributes?.simulated_valve;
    const useSimValve =
      dryRunOn && simValve !== undefined && simValve !== null && Number.isFinite(Number(simValve));

    const vLeft = useSimValve
      ? Number(simValve)
      : readNum(hass, cfg.valve_entity, 0);
    const vRight = secondValveEntity
      ? useSimValve
        ? Number(simValve)
        : readNum(hass, secondValveEntity, null)
      : null;

    const valveEl = this.shadowRoot.querySelector(".valve-readout");
    const realText =
      vRight !== null
        ? `${Math.round(vLeft)}/${Math.round(vRight)}%`
        : `${Math.round(vLeft)}%`;
    valveEl.textContent = `${realText} (${Math.round(vReq)}%)`;
    valveEl.classList.toggle("active", vReq > 0 || vLeft > 0);

    const boostActive = Boolean(virtualAttrs.boost_active);
    const boostIndefinite = Boolean(
      boostActive &&
        (virtualAttrs.boost_indefinite ||
          virtualAttrs.boost_until === null ||
          virtualAttrs.boost_until === undefined)
    );
    const boostRemaining = Math.max(
      1,
      Math.round(Number(virtualAttrs.boost_remaining_minutes || 0))
    );
    this._boostActive = boostActive;

    const nightStartStr = String(
      virtualAttrs.night_start || cfg.night_start || "21:00"
    ).slice(0, 5);
    const nightEndStr = String(
      virtualAttrs.night_end || cfg.night_end || "07:00"
    ).slice(0, 5);
    const nightWindowLabel = `${nightStartStr}–${nightEndStr}`;

    const lockEl = this.shadowRoot.querySelector(".lock-icon");
    lockEl.setAttribute(
      "title",
      isCzech(hass)
        ? `Noční klid (${nightWindowLabel})`
        : `Night Silent Lock (${nightWindowLabel})`
    );

    const nowDate = new Date();
    const nowMinutes = nowDate.getHours() * 60 + nowDate.getMinutes();
    const startMinutes = parseTimeMinutes(nightStartStr, 21 * 60);
    const endMinutes = parseTimeMinutes(nightEndStr, 7 * 60);
    const hasCustomSchedule = Boolean(cfg.night_start || cfg.night_end);

    let showNightLock;
    if (virtualAttrs.night_lock_active !== undefined) {
      showNightLock = Boolean(virtualAttrs.night_lock_active);
    } else {
      let isNightWindow;
      if (
        hasCustomSchedule ||
        virtualAttrs.night_start !== undefined ||
        virtualAttrs.night_end !== undefined
      ) {
        isNightWindow = isMinutesInWindow(nowMinutes, startMinutes, endMinutes);
      } else if (dryAttrs.night_lock_active !== undefined) {
        isNightWindow = Boolean(dryAttrs.night_lock_active);
      } else {
        isNightWindow = isMinutesInWindow(nowMinutes, startMinutes, endMinutes);
      }

      let roomNightLock = true;
      if (cfg.night_lock_entity && hass.states[cfg.night_lock_entity]) {
        roomNightLock = hass.states[cfg.night_lock_entity].state === "on";
      } else if (virtualAttrs.night_lock_enabled !== undefined) {
        roomNightLock = Boolean(virtualAttrs.night_lock_enabled);
      } else if (cfg.night_lock_enabled !== undefined) {
        roomNightLock = Boolean(cfg.night_lock_enabled);
      }
      showNightLock = isNightWindow && roomNightLock;
    }
    lockEl.classList.toggle("visible", showNightLock);

    // Batteries (1 or 2 TRV batteries + optional thermometer battery)
    const b1 = cfg.battery_entity
      ? readNum(hass, cfg.battery_entity, null)
      : null;
    const secondBatEntity = cfg.battery_entity_2 || cfg.battery_right_entity;
    const b2 = secondBatEntity
      ? readNum(hass, secondBatEntity, null)
      : null;
    const tBat = cfg.temp_battery_entity
      ? readNum(hass, cfg.temp_battery_entity, null)
      : null;
    const batBadge = this.shadowRoot.querySelector(".battery-badge");
    const batIconEl = this.shadowRoot.querySelector(".battery-icon");
    const batText = this.shadowRoot.querySelector(".battery-text");
    const batAlertEl = this.shadowRoot.querySelector(".battery-alert-icon");
    const tempBatBadge = this.shadowRoot.querySelector(".temp-battery-badge");
    const tempBatText = this.shadowRoot.querySelector(".temp-battery-text");
    const hasTrvBat = b1 !== null || b2 !== null;
    const pickBatteryIcon = (pct) => {
      if (pct <= 15) return "mdi:battery-alert-variant-outline";
      if (pct <= 30) return "mdi:battery-20";
      if (pct <= 60) return "mdi:battery-50";
      if (pct <= 85) return "mdi:battery-80";
      return "mdi:battery";
    };
    if (hasTrvBat) {
      batBadge.style.display = "inline-flex";
      let minTrvBat = 100;
      if (b1 !== null && b2 !== null) {
        batText.textContent = `${Math.round(b1)}/${Math.round(b2)}%`;
        minTrvBat = Math.min(b1, b2);
      } else {
        const single = b1 !== null ? b1 : b2;
        batText.textContent = `${Math.round(single)}%`;
        minTrvBat = single;
      }
      batIconEl.setAttribute("icon", pickBatteryIcon(minTrvBat));
      const isLowTrvBattery = minTrvBat <= 20;
      batBadge.classList.toggle("low", isLowTrvBattery);
      batBadge.setAttribute(
        "title",
        tBat !== null
          ? isCzech(hass)
            ? `Baterie hlavice: ${batText.textContent} • Teploměr: ${Math.round(tBat)}%`
            : `TRV battery: ${batText.textContent} • Thermometer: ${Math.round(tBat)}%`
          : isCzech(hass)
            ? `Baterie hlavice: ${batText.textContent}`
            : `TRV battery: ${batText.textContent}`
      );
      if (batAlertEl) {
        batAlertEl.setAttribute(
          "title",
          isCzech(hass)
            ? `Nízká baterie hlavice (${batText.textContent})`
            : `Low TRV battery (${batText.textContent})`
        );
        batAlertEl.classList.toggle("visible", isLowTrvBattery);
      }
    } else if (tBat !== null) {
      batBadge.style.display = "inline-flex";
      batText.textContent = `${Math.round(tBat)}%`;
      batIconEl.setAttribute("icon", pickBatteryIcon(tBat));
      batBadge.classList.toggle("low", tBat <= 20);
      batBadge.setAttribute(
        "title",
        isCzech(hass)
          ? `Baterie teploměru (${Math.round(tBat)} %)`
          : `Thermometer battery (${Math.round(tBat)}%)`
      );
      batAlertEl?.classList.remove("visible");
    } else {
      batBadge.style.display = "none";
      batBadge.removeAttribute("title");
      batAlertEl?.classList.remove("visible");
    }
    if (tempBatBadge && tempBatText) {
      const isLowTempBattery = tBat !== null && tBat <= 20;
      tempBatText.textContent = tBat !== null ? `${Math.round(tBat)}%` : "";
      tempBatBadge.setAttribute(
        "title",
        isCzech(hass)
          ? `Nízká baterie teploměru (${Math.round(tBat ?? 0)} %)`
          : `Low thermometer battery (${Math.round(tBat ?? 0)}%)`
      );
      tempBatBadge.classList.toggle("visible", isLowTempBattery);
    }

    // Target & current temperatures
    const modeState = virtualAttrs.active_mode || "Comfort";
    const isComfort = !isHoliday && modeState.toLowerCase() === "comfort";
    const comfortFallback = Number.isFinite(Number(cfg.comfort_target))
      ? Number(cfg.comfort_target)
      : 21.0;
    const ecoFallback = Number.isFinite(Number(cfg.eco_target))
      ? Number(cfg.eco_target)
      : 18.0;
    const baseTargetRaw = isComfort
      ? readNum(hass, cfg.comfort_entity, comfortFallback)
      : readNum(hass, cfg.eco_entity, ecoFallback);
    const antiFreezeActive = Boolean(virtualAttrs.anti_freeze_active);
    const targetRaw =
      virtualAttrs.target_temp !== undefined &&
      virtualAttrs.target_temp !== null &&
      Number.isFinite(Number(virtualAttrs.target_temp))
        ? Number(virtualAttrs.target_temp)
        : baseTargetRaw;
    const rawSensorTemp = readNum(hass, cfg.temp_entity, null);
    const heldTemp = Number.isFinite(Number(virtualAttrs.current_temp))
      ? Number(virtualAttrs.current_temp)
      : null;
    const sensorDisconnected =
      virtualAttrs.sensor_disconnected !== undefined
        ? Boolean(virtualAttrs.sensor_disconnected)
        : Boolean(cfg.temp_entity && rawSensorTemp === null);
    const currentRaw =
      rawSensorTemp !== null
        ? rawSensorTemp
        : !sensorDisconnected
          ? heldTemp
          : null;

    this.shadowRoot.querySelector(".target-label").textContent =
      targetRaw !== null ? formatTemp(targetRaw, hass) : "--";

    const boilerOn = dryRunOn
      ? Boolean(dryAttrs.simulated_boiler_on)
      : cfg.boiler_entity
        ? hass.states[cfg.boiler_entity]?.state === "on"
        : false;
    const deltaOn = readNum(
      hass,
      cfg.delta_on_entity || DEFAULT_DELTA_ON_ENTITY,
      0.2
    );
    const deltaOff = readNum(
      hass,
      cfg.delta_off_entity || DEFAULT_DELTA_OFF_ENTITY,
      0.0
    );
    const activeDelta = boilerOn ? deltaOff : deltaOn;
    const thresholdTarget =
      targetRaw !== null ? Math.round((targetRaw - activeDelta) * 100) / 100 : null;

    const windowOpen = Boolean(virtualAttrs.window_open);
    const postVentActive = Boolean(virtualAttrs.post_ventilation_active);
    const postVentUntil = virtualAttrs.post_ventilation_until || null;
    const rawMaintaining = Boolean(virtualAttrs.maintaining_temp);
    const isEcoMode = !isComfort;
    const hasBackendWantHeat = virtualAttrs.want_heat !== undefined;
    const wantHeat = hasBackendWantHeat
      ? Boolean(virtualAttrs.want_heat)
      : !sensorDisconnected &&
        !windowOpen &&
        !postVentActive &&
        (antiFreezeActive ||
          (!rawMaintaining &&
            currentRaw !== null &&
            thresholdTarget !== null &&
            currentRaw < thresholdTarget &&
            vReq > 0));
    const heatingActive = wantHeat && boilerOn;

    // Unified mode priority (drives circle border & flame style):
    // 1. Thermometer outage, 2. Anti-Freeze, 3. Open window / Post-ventilation,
    // 4. Boost, 5. Holiday, 6. Eco, 7. Comfort
    const circleMode = sensorDisconnected
      ? "sensor"
      : antiFreezeActive
        ? "anti_freeze"
        : windowOpen
          ? "window"
          : postVentActive
            ? "post_ventilation"
            : boostActive
              ? "boost"
              : isHoliday
                ? "holiday"
                : isEcoMode
                  ? "eco"
                  : "comfort";

    const stateKind =
      circleMode === "sensor" ||
      circleMode === "anti_freeze" ||
      circleMode === "window" ||
      circleMode === "post_ventilation" ||
      circleMode === "boost" ||
      circleMode === "holiday"
        ? circleMode
        : heatingActive
          ? "heating"
          : "idle";
    const isWindowBlue =
      stateKind === "window" || stateKind === "post_ventilation";
    const isComfortHeating = stateKind === "heating" && !isEcoMode;
    const isEcoHeating = stateKind === "heating" && isEcoMode;

    valveEl.classList.toggle(
      "active",
      (vReq > 0 || vLeft > 0) &&
        !isEcoHeating &&
        circleMode !== "anti_freeze" &&
        circleMode !== "holiday"
    );
    valveEl.classList.toggle("eco-heating", isEcoHeating);
    valveEl.classList.toggle(
      "holiday",
      circleMode === "holiday" && (vReq > 0 || vLeft > 0)
    );
    valveEl.classList.toggle("boost", stateKind === "boost");
    valveEl.classList.toggle("anti-freeze", stateKind === "anti_freeze");
    const cardEl = this.shadowRoot.querySelector(".pill-card");
    cardEl?.classList.toggle("heating", isComfortHeating);
    cardEl?.classList.toggle("eco-heating", isEcoHeating);
    cardEl?.classList.toggle("holiday", stateKind === "holiday");
    cardEl?.classList.toggle("boost", stateKind === "boost");
    cardEl?.classList.toggle("window-open", isWindowBlue);
    cardEl?.classList.toggle("anti-freeze", stateKind === "anti_freeze");
    cardEl?.classList.toggle("sensor-disconnected", stateKind === "sensor");

    const heatingAlertEl = this.shadowRoot.querySelector(".heating-alert-icon");
    if (heatingAlertEl) {
      heatingAlertEl.setAttribute(
        "icon",
        isEcoHeating ? "mdi:leaf" : "mdi:fire"
      );
      heatingAlertEl.classList.toggle("eco", isEcoHeating);
      heatingAlertEl.setAttribute(
        "title",
        isEcoHeating
          ? isCzech(hass)
            ? "Topí se v Eco režimu"
            : "Heating active (Eco mode)"
          : isCzech(hass)
            ? "Topí se"
            : "Heating active"
      );
      heatingAlertEl.classList.toggle("visible", stateKind === "heating");
    }
    const holidayAlertEl = this.shadowRoot.querySelector(".holiday-alert-icon");
    if (holidayAlertEl) {
      holidayAlertEl.setAttribute(
        "title",
        isAptHoliday
          ? isCzech(hass)
            ? "Dovolená bytu (Eco)"
            : "Apartment holiday (Eco)"
          : isCzech(hass)
            ? "Dovolená místnosti (Eco)"
            : "Room holiday (Eco)"
      );
      holidayAlertEl.classList.toggle("visible", isHoliday);
    }
    const boostAlertEl = this.shadowRoot.querySelector(".boost-alert-icon");
    const boostCountdownEl = this.shadowRoot.querySelector(".boost-countdown");
    const boostStatusTitle = boostIndefinite
      ? isCzech(hass)
        ? "Boost aktivní (ručně, bez limitu)"
        : "Boost active (manual, indefinite)"
      : isCzech(hass)
        ? `Boost aktivní (zbývá ${boostRemaining} min)`
        : `Boost active (${boostRemaining}m left)`;
    if (boostAlertEl) {
      boostAlertEl.setAttribute("title", boostStatusTitle);
      boostAlertEl.classList.toggle("visible", stateKind === "boost");
    }
    if (boostCountdownEl) {
      if (stateKind === "boost") {
        boostCountdownEl.textContent = boostIndefinite
          ? isCzech(hass)
            ? "Ručně"
            : "Manual"
          : `${boostRemaining}m`;
        boostCountdownEl.style.display = "inline";
        boostCountdownEl.setAttribute("title", boostStatusTitle);
      } else {
        boostCountdownEl.textContent = "";
        boostCountdownEl.style.display = "none";
      }
    }
    const windowAlertEl = this.shadowRoot.querySelector(".window-alert-icon");
    if (windowAlertEl) {
      windowAlertEl.setAttribute(
        "icon",
        stateKind === "post_ventilation"
          ? "mdi:window-closed-variant"
          : "mdi:window-open-variant"
      );
      windowAlertEl.setAttribute(
        "title",
        stateKind === "post_ventilation"
          ? isCzech(hass)
            ? "Po větrání – čekání na ustálení teploty"
            : "Post-ventilation settling delay"
          : isCzech(hass)
            ? "Otevřené okno (větrání)"
            : "Window open (ventilation)"
      );
      windowAlertEl.classList.toggle("visible", isWindowBlue);
    }
    if (stateKind === "post_ventilation" && postVentUntil) {
      this._startCountdown(postVentUntil);
    } else {
      this._stopCountdown();
    }
    const antiFreezeAlertEl = this.shadowRoot.querySelector(
      ".anti-freeze-alert-icon"
    );
    if (antiFreezeAlertEl) {
      antiFreezeAlertEl.setAttribute(
        "title",
        isCzech(hass)
          ? "Ochrana proti mrazu (topení aktivní)"
          : "Anti-Freeze protection (heating active)"
      );
      antiFreezeAlertEl.classList.toggle(
        "visible",
        stateKind === "anti_freeze"
      );
    }
    const sensorAlertEl = this.shadowRoot.querySelector(".sensor-alert-icon");
    if (sensorAlertEl) {
      sensorAlertEl.setAttribute(
        "title",
        isCzech(hass)
          ? "Senzor teploty odpojen (> 15 min)"
          : "Temperature sensor disconnected (> 15 min)"
      );
      sensorAlertEl.classList.toggle("visible", stateKind === "sensor");
    }
    const isUnavail = (eid) => {
      if (!eid) return false;
      const st = hass.states[eid];
      return !st || st.state === "unavailable" || st.state === "unknown";
    };
    const trvUnavailable =
      Boolean(virtualAttrs.trv_unavailable) ||
      (Boolean(cfg.valve_entity) && isUnavail(cfg.valve_entity)) ||
      (Boolean(secondValveEntity) && isUnavail(secondValveEntity));
    const trvAlertEl = this.shadowRoot.querySelector(".trv-alert-icon");
    if (trvAlertEl) {
      trvAlertEl.setAttribute(
        "title",
        isCzech(hass)
          ? "TRV hlavice odpojena / nedostupná"
          : "TRV valve unavailable"
      );
      trvAlertEl.classList.toggle("visible", trvUnavailable);
    }
    const winSensorUnavail = Boolean(virtualAttrs.window_sensor_unavailable);
    const winSensorAlertEl = this.shadowRoot.querySelector(
      ".window-sensor-alert-icon"
    );
    if (winSensorAlertEl) {
      winSensorAlertEl.setAttribute(
        "title",
        isCzech(hass)
          ? "Okenní senzor nedostupný"
          : "Window sensor unavailable"
      );
      winSensorAlertEl.classList.toggle("visible", winSensorUnavail);
    }
    const flowZoneActive = Boolean(virtualAttrs.flow_protection_active);
    const flowAlertEl = this.shadowRoot.querySelector(".flow-alert-icon");
    if (flowAlertEl) {
      flowAlertEl.setAttribute(
        "title",
        isCzech(hass)
          ? "Pootevřeno pro ochranu průtoku kotle"
          : "Opened for boiler minimum flow protection"
      );
      flowAlertEl.classList.toggle("visible", flowZoneActive);
    }
    const maintainingTemp = hasBackendWantHeat
      ? rawMaintaining
      : rawMaintaining &&
        !heatingActive &&
        !wantHeat &&
        !isWindowBlue &&
        !sensorDisconnected &&
        !antiFreezeActive &&
        !flowZoneActive &&
        stateKind !== "boost";
    const maintenanceAlertEl = this.shadowRoot.querySelector(
      ".maintenance-alert-icon"
    );
    if (maintenanceAlertEl) {
      maintenanceAlertEl.setAttribute(
        "title",
        isCzech(hass)
          ? `Udržování teploty (${vLeft}%)`
          : `Maintaining temperature (${vLeft}%)`
      );
      maintenanceAlertEl.classList.toggle("visible", maintainingTemp);
    }

    const currentTick = this.shadowRoot.querySelector(".current-tick");
    const currentLabel = this.shadowRoot.querySelector(".current-label");
    currentTick.classList.toggle("heating", isComfortHeating);
    currentTick.classList.toggle("eco-heating", isEcoHeating);
    currentTick.classList.toggle("holiday", stateKind === "holiday");
    currentTick.classList.toggle("boost", stateKind === "boost");
    currentTick.classList.toggle("window-open", isWindowBlue);
    currentTick.classList.toggle("anti-freeze", stateKind === "anti_freeze");
    currentTick.classList.toggle("sensor-disconnected", stateKind === "sensor");
    if (currentRaw !== null && targetRaw !== null) {
      const pct = Math.max(
        0,
        Math.min(100, 50 + ((currentRaw - targetRaw) / 3.0) * 50)
      );
      currentTick.style.left = `${pct}%`;
      currentLabel.textContent = formatTemp(currentRaw, hass);
    } else {
      currentTick.style.left = "50%";
      currentLabel.textContent = "--";
    }

    // Status circle:
    // - Border = mode color (always visible)
    // - Fill = room wants to heat (want-heat)
    // - Icon = boiler running (boiler-on): flame size/crossed-out variant per mode
    const circleEl = this.shadowRoot.querySelector(".status-circle");
    const statusSvgEl = this.shadowRoot.querySelector(".status-svg");
    const isFlameOffMode =
      circleMode === "sensor" ||
      circleMode === "window" ||
      circleMode === "post_ventilation";
    const isSmallFlameMode =
      circleMode === "eco" ||
      circleMode === "holiday" ||
      circleMode === "anti_freeze";
    circleEl.classList.toggle("mode-comfort", circleMode === "comfort");
    circleEl.classList.toggle("mode-eco", circleMode === "eco");
    circleEl.classList.toggle("mode-holiday", circleMode === "holiday");
    circleEl.classList.toggle("mode-boost", circleMode === "boost");
    circleEl.classList.toggle(
      "mode-window",
      circleMode === "window" || circleMode === "post_ventilation"
    );
    circleEl.classList.toggle("mode-anti-freeze", circleMode === "anti_freeze");
    circleEl.classList.toggle("mode-sensor", circleMode === "sensor");
    const showMaintainingInCircle = maintainingTemp && !isFlameOffMode;
    circleEl.classList.toggle("want-heat", wantHeat);
    circleEl.classList.toggle("boiler-on", boilerOn);
    circleEl.classList.toggle("maintaining", showMaintainingInCircle);
    circleEl.classList.toggle("flame-off", isFlameOffMode);
    circleEl.classList.toggle("flame-maintaining", showMaintainingInCircle);
    circleEl.classList.toggle(
      "flame-small",
      !showMaintainingInCircle && isSmallFlameMode
    );
    circleEl.classList.toggle(
      "flame-normal",
      !showMaintainingInCircle && circleMode === "comfort"
    );
    circleEl.classList.toggle(
      "flame-large",
      !showMaintainingInCircle && circleMode === "boost"
    );
    const flameVariant = isFlameOffMode
      ? "off"
      : showMaintainingInCircle
        ? "maintaining"
        : isSmallFlameMode
          ? "small"
          : circleMode === "boost"
            ? "large"
            : "normal";
    if (statusSvgEl && this._lastFlameVariant !== flameVariant) {
      this._lastFlameVariant = flameVariant;
      if (flameVariant === "maintaining") {
        statusSvgEl.innerHTML = `<path d="${MDI_RADIATOR_PATH}" fill="currentColor" />`;
      } else if (flameVariant === "small") {
        statusSvgEl.innerHTML = `<path d="${SMALL_FLAME_PATH}" fill="currentColor" fill-rule="evenodd" />`;
      } else if (flameVariant === "off") {
        statusSvgEl.innerHTML = `<defs><mask id="${this._offMaskId}"><rect width="24" height="24" fill="white" /><line x1="20.2" y1="4.2" x2="3.8" y2="20.6" stroke="black" stroke-width="4.0" stroke-linecap="round" /></mask></defs><path d="${MDI_FIRE_PATH}" fill="currentColor" mask="url(#${this._offMaskId})" /><line x1="20.0" y1="4.4" x2="4.0" y2="20.4" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" />`;
      } else {
        statusSvgEl.innerHTML = `<path d="${MDI_FIRE_PATH}" fill="currentColor" />`;
      }
    }
    const boostHint = boostActive
      ? boostIndefinite
        ? isCzech(hass)
          ? "Boost aktivní (ručně) – kliknutím zrušíte"
          : "Boost active (manual) – click to cancel"
        : isCzech(hass)
          ? `Boost aktivní (${boostRemaining} min) – kliknutím zrušíte`
          : `Boost active (${boostRemaining}m) – click to cancel`
      : isCzech(hass)
        ? "Kliknutím spustíte Boost (60 min)"
        : "Click to start Boost (60 min)";
    circleEl.setAttribute(
      "title",
      stateKind === "sensor"
        ? isCzech(hass)
          ? "Senzor teploty odpojen (> 15 min)"
          : "Temperature sensor disconnected (> 15 min)"
        : stateKind === "anti_freeze"
          ? isCzech(hass)
            ? "Ochrana proti mrazu aktivní"
            : "Anti-Freeze protection active"
          : stateKind === "window"
          ? isCzech(hass)
            ? "Otevřené okno (větrání)"
            : "Window open (ventilation)"
          : stateKind === "post_ventilation"
            ? isCzech(hass)
              ? "Po větrání – čekání na ustálení teploty"
              : "Post-ventilation settling delay"
            : wantHeat || maintainingTemp || boostActive || stateKind === "holiday"
              ? `${
                  wantHeat
                    ? isCzech(hass)
                      ? boilerOn
                        ? "Topí se"
                        : "Místnost chce topit (kotel stojí)"
                      : boilerOn
                        ? "Heating active"
                        : "Room requests heat (boiler idle)"
                    : maintainingTemp
                      ? isCzech(hass)
                        ? `Udržování teploty (${vLeft}%)`
                        : `Maintaining temperature (${vLeft}%)`
                      : ""
                }${wantHeat || maintainingTemp ? " • " : ""}${boostHint}`
              : boostHint
    );
  }
}

/* ============================================================================
 * HeatingHeaderCard & HeatingHeaderCardEditor
 * ========================================================================== */

const HEADER_CARD_SCHEMA = [
  { name: "title", selector: { text: {} } },
  { name: "boiler_entity", selector: { entity: { domain: "switch" } } },
  { name: "season_entity", selector: { entity: { domain: "input_boolean" } } },
  { name: "outdoor_temp_entity", selector: { entity: { domain: "sensor" } } },
  { name: "dry_run_entity", selector: { entity: { domain: "switch" } } },
  { name: "popup_hash", selector: { text: {} } },
];

const HEADER_EDITOR_LABELS = {
  title: "Header Title",
  boiler_entity: "Boiler / Heating Switch",
  season_entity: "Heating Season Toggle (Optional)",
  outdoor_temp_entity: "Outdoor Temperature Sensor (Optional)",
  dry_run_entity: "Simulation Mode Switch (Dry Run)",
  popup_hash: "Tap Navigation Hash (e.g., #heating-settings)",
};

class HeatingHeaderCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (this._form) {
      this._form.hass = hass;
    }
  }

  _render() {
    if (!this._form) {
      this.innerHTML = "";
      this._form = document.createElement("ha-form");
      this._form.schema = HEADER_CARD_SCHEMA;
      this._form.computeLabel = (schema) =>
        HEADER_EDITOR_LABELS[schema.name] || schema.name;
      this._form.addEventListener("value-changed", (ev) => {
        ev.stopPropagation();
        this._config = {
          type: "custom:zonetherm-header-card",
          ...(this._config || {}),
          ...(ev.detail.value || {}),
        };
        this.dispatchEvent(
          new CustomEvent("config-changed", {
            detail: { config: this._config },
            bubbles: true,
            composed: true,
          })
        );
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.data = this._config || {};
  }
}

class HeatingHeaderCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._timer = null;
  }

  static getConfigElement() {
    return document.createElement("zonetherm-header-card-editor");
  }

  static getStubConfig(hass) {
    const dryAttrs = hass?.states?.[DEFAULT_DRY_RUN_ENTITY]?.attributes || {};
    const stub = {
      title: isCzech(hass) ? "Vytápění" : "Heating",
      boiler_entity: dryAttrs.boiler_entity || "",
      dry_run_entity: DEFAULT_DRY_RUN_ENTITY,
    };
    if (dryAttrs.season_entity) stub.season_entity = dryAttrs.season_entity;
    if (dryAttrs.outdoor_temp_entity) {
      stub.outdoor_temp_entity = dryAttrs.outdoor_temp_entity;
    }
    if (dryAttrs.weather_entity) stub.weather_entity = dryAttrs.weather_entity;
    return stub;
  }

  connectedCallback() {
    if (!this._timer) {
      this._timer = setInterval(() => this._update(), 30000);
    }
  }

  disconnectedCallback() {
    if (this._timer) {
      clearInterval(this._timer);
      this._timer = null;
    }
  }

  setConfig(config) {
    if (!config) {
      throw new Error("Invalid configuration for HeatingHeaderCard");
    }
    this._config = { ...config };
    this._ensureDom();
    this._update();
  }

  set hass(hass) {
    this._hass = hass;
    this._ensureDom();
    this._update();
    syncActivePopupHass(hass);
  }

  getCardSize() {
    return 1;
  }

  _ensureDom() {
    if (this._initialized) return;
    this._initialized = true;
    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          font-family: var(--primary-font-family, Roboto, sans-serif);
        }
        .header-card {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
          min-height: 66px;
          padding: 10px 16px;
          background: #1e1e1e;
          border-radius: 22px;
          border: 1px solid rgba(255, 255, 255, 0.06);
          box-sizing: border-box;
          color: #f2f2f2;
          cursor: pointer;
          user-select: none;
          transition: border-color 0.25s ease, box-shadow 0.25s ease, background 0.25s ease;
        }
        .header-card:hover {
          border-color: rgba(255, 255, 255, 0.14);
        }
        .header-card.boiler-on {
          border-color: rgba(212, 132, 42, 0.72);
          background: linear-gradient(135deg, #2b1e10 0%, #1e1e1e 65%);
          box-shadow: 0 0 14px rgba(212, 132, 42, 0.35);
        }
        .header-card.boiler-on:hover {
          border-color: #ff9800;
        }
        .header-card.summer {
          border-color: rgba(255, 183, 77, 0.25);
          background: linear-gradient(135deg, #2b2416 0%, #1e1e1e 65%);
        }
        .header-card.anti-freeze {
          border-color: rgba(77, 208, 225, 0.78);
          background: linear-gradient(135deg, #122c33 0%, #1e1e1e 65%);
          box-shadow: 0 0 14px rgba(77, 208, 225, 0.35);
        }
        .header-card.anti-freeze:hover {
          border-color: #4dd0e1;
        }
        .header-card.boiler-unavailable {
          border-color: rgba(255, 82, 82, 0.72);
          background: linear-gradient(135deg, #2b1818 0%, #1e1e1e 65%);
          box-shadow: 0 0 14px rgba(255, 82, 82, 0.35);
        }
        .header-card.boiler-unavailable:hover {
          border-color: #ff5252;
        }
        .left-group {
          display: flex;
          align-items: center;
          gap: 12px;
          min-width: 0;
        }
        .flame-circle {
          width: 44px;
          height: 44px;
          flex-shrink: 0;
          border-radius: 50%;
          background: #2a2a2a;
          color: #888888;
          display: flex;
          align-items: center;
          justify-content: center;
          transition: background 0.25s ease, color 0.25s ease;
        }
        .header-card.boiler-on .flame-circle {
          background: #966126;
          color: #ffffff;
        }
        .header-card.summer .flame-circle {
          background: #2a2a2a;
          color: #ffb74d;
        }
        .header-card.anti-freeze .flame-circle {
          background: #13343d;
          color: #4dd0e1;
        }
        .header-card.boiler-unavailable .flame-circle {
          background: rgba(255, 82, 82, 0.2);
          color: #ff5252;
        }
        .flame-circle ha-icon {
          --mdc-icon-size: 22px;
        }
        .title-stack {
          display: flex;
          flex-direction: column;
          min-width: 0;
        }
        .title {
          font-size: 15px;
          font-weight: 600;
          color: #ffffff;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .main-time {
          font-weight: 400;
          color: #9e9e9e;
        }
        .header-card.boiler-on .main-status {
          color: #ffe2bd;
        }
        .header-card.boiler-on .main-time {
          color: #d4842a;
        }
        .header-card.summer .main-status {
          color: #ffe0b2;
        }
        .header-card.anti-freeze .main-status {
          color: #80deea;
        }
        .header-card.anti-freeze .main-time {
          color: #4dd0e1;
        }
        .header-card.boiler-unavailable .main-status {
          color: #ff8a8a;
        }
        .header-card.boiler-unavailable .main-time {
          color: #ff5252;
        }
        .duration {
          display: none;
          font-size: 12px;
          color: #9e9e9e;
          margin-top: 2px;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .duration.visible {
          display: block;
        }
        .header-card.boiler-on .duration {
          color: #d4842a;
        }
        .header-card.summer .duration {
          color: #ffb74d;
        }
        .header-card.anti-freeze .duration {
          color: #4dd0e1;
        }
        .header-card.boiler-unavailable .duration {
          color: #ff5252;
        }
        .right-group {
          display: flex;
          align-items: center;
          gap: 8px;
          flex-shrink: 0;
        }
        .dry-run-badge {
          display: none;
          padding: 4px 8px;
          border-radius: 999px;
          background: rgba(212, 132, 42, 0.14);
          border: 1px solid rgba(212, 132, 42, 0.35);
          color: #d4842a;
          font-size: 10px;
          font-weight: 700;
          letter-spacing: 0.05em;
        }
        .dry-run-badge.visible {
          display: inline-flex;
        }
        .outdoor-pill {
          display: none;
          align-items: center;
          gap: 4px;
          padding: 5px 10px;
          border-radius: 999px;
          background: #282828;
          border: 1px solid rgba(255, 255, 255, 0.08);
          color: #d0d0d0;
          font-size: 12px;
          font-weight: 500;
        }
        .outdoor-pill.visible {
          display: inline-flex;
        }
        .outdoor-pill ha-icon {
          --mdc-icon-size: 14px;
          color: #9e9e9e;
        }
      </style>
      <div class="header-card" role="button" tabindex="0">
        <div class="left-group">
          <div class="flame-circle">
            <ha-icon icon="mdi:fire"></ha-icon>
          </div>
          <div class="title-stack">
            <span class="title"><span class="main-status"></span><span class="main-time"></span></span>
            <span class="duration"></span>
          </div>
        </div>
        <div class="right-group">
          <span class="dry-run-badge">SIMULATION</span>
          <span class="outdoor-pill">
            <ha-icon icon="mdi:thermometer"></ha-icon>
            <span class="outdoor-val"></span>
          </span>
        </div>
      </div>
    `;

    const handleActivate = () => {
      if (this._config.popup_hash) {
        navigateToHash(this._config.popup_hash);
      } else {
        openZoneThermPopup("header", this._config, this._hass);
      }
    };

    const card = this.shadowRoot.querySelector(".header-card");
    card.addEventListener("click", handleActivate);
    card.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        handleActivate();
      }
    });
  }

  _formatDuration(lastChanged, cs) {
    if (!lastChanged) return "< 1 min";
    const diffMs = Math.max(0, Date.now() - new Date(lastChanged).getTime());
    const totalMinutes = Math.floor(diffMs / 60000);
    if (totalMinutes < 1) return "< 1 min";
    const hours = Math.floor(totalMinutes / 60);
    const mins = totalMinutes % 60;
    if (hours > 0) {
      return cs ? `${hours} h ${mins} min` : `${hours} h ${mins} m`;
    }
    return cs ? `${mins} min` : `${mins} m`;
  }

  _update() {
    if (!this._initialized || !this._hass || !this._config) return;
    const cfg = this._config;
    const hass = this._hass;
    const cs = isCzech(hass);
    const dryRunEntity = cfg.dry_run_entity || DEFAULT_DRY_RUN_ENTITY;
    const dryAttrs = hass.states[dryRunEntity]?.attributes || {};

    const boilerEntity = cfg.boiler_entity || dryAttrs.boiler_entity;
    const seasonEntity = cfg.season_entity || dryAttrs.season_entity;
    const seasonOn = seasonEntity
      ? hass.states[seasonEntity]?.state === "on"
      : true;

    const dryRunStateObj = hass.states[dryRunEntity];
    const dryRunOn = dryRunStateObj?.state === "on";
    const boilerStateObj = boilerEntity ? hass.states[boilerEntity] : null;
    const boilerUnavailable =
      Boolean(dryAttrs.boiler_unavailable ?? cfg.boiler_unavailable) ||
      (Boolean(boilerEntity) &&
        (!boilerStateObj ||
          boilerStateObj.state === "unavailable" ||
          boilerStateObj.state === "unknown"));
    const boilerOn = dryRunOn
      ? Boolean(dryAttrs.simulated_boiler_on)
      : boilerStateObj?.state === "on";
    const antiFreezeActive = Boolean(
      dryAttrs.anti_freeze_active ?? cfg.anti_freeze_active
    );
    const antiSeizeActive = Boolean(
      dryAttrs.anti_seize_active ?? cfg.anti_seize_active
    );
    const summerMode =
      !seasonOn && !boilerUnavailable && !antiFreezeActive && !boilerOn;

    const cardEl = this.shadowRoot.querySelector(".header-card");
    cardEl.classList.toggle(
      "boiler-on",
      boilerOn && !boilerUnavailable && !antiFreezeActive
    );
    cardEl.classList.toggle("boiler-unavailable", boilerUnavailable);
    cardEl.classList.toggle(
      "anti-freeze",
      antiFreezeActive && !boilerUnavailable
    );
    cardEl.classList.toggle("summer", summerMode);

    const changedSince = dryRunOn
      ? dryAttrs.simulated_boiler_last_changed || dryRunStateObj?.last_changed
      : boilerStateObj?.last_changed;
    const durationText = this._formatDuration(changedSince, cs);

    let mainStatus = cs ? "Vypnuto" : "Idle";
    let mainTime = ` · ${durationText}`;
    let subText = "";
    let flameIcon = "mdi:fire";

    if (boilerUnavailable) {
      mainStatus = cs ? "Kotel nedostupný" : "Boiler unavailable";
      subText = cs ? "Entita kotle neodpovídá" : "Boiler entity unavailable";
      flameIcon = "mdi:fire-off";
    } else if (antiFreezeActive) {
      mainStatus = cs ? "Ochrana proti mrazu" : "Anti-freeze";
      flameIcon = "mdi:snowflake-alert";
    } else if (summerMode) {
      mainStatus = cs ? "Letní režim" : "Summer mode";
      mainTime = "";
      flameIcon = "mdi:white-balance-sunny";
      if (antiSeizeActive) {
        subText = cs
          ? "Protočení ventilů proti zatuhnutí"
          : "Anti-seize valve exercise";
      }
    } else if (boilerOn) {
      mainStatus = cs ? "Topí" : "Heating";
    }

    this.shadowRoot.querySelector(".main-status").textContent = mainStatus;
    this.shadowRoot.querySelector(".main-time").textContent = mainTime;

    const durationEl = this.shadowRoot.querySelector(".duration");
    durationEl.textContent = subText;
    durationEl.classList.toggle("visible", Boolean(subText));

    const flameIconEl = this.shadowRoot.querySelector(".flame-circle ha-icon");
    if (flameIconEl) {
      flameIconEl.setAttribute("icon", flameIcon);
    }

    // Dry run badge
    const badgeEl = this.shadowRoot.querySelector(".dry-run-badge");
    badgeEl.textContent = cs ? "SIMULACE" : "SIMULATION";
    badgeEl.classList.toggle("visible", dryRunOn);

    // Outdoor temperature pill
    const outdoorEnt = cfg.outdoor_temp_entity || dryAttrs.outdoor_temp_entity;
    const weatherEnt = cfg.weather_entity || dryAttrs.weather_entity;
    let outdoorTempVal = null;
    if (outdoorEnt && hass.states[outdoorEnt]) {
      const parsed = Number(hass.states[outdoorEnt].state);
      if (Number.isFinite(parsed)) {
        outdoorTempVal = parsed;
      }
    } else if (weatherEnt && hass.states[weatherEnt]?.attributes) {
      const parsed = Number(hass.states[weatherEnt].attributes.temperature);
      if (Number.isFinite(parsed)) {
        outdoorTempVal = parsed;
      }
    }
    const outdoorPill = this.shadowRoot.querySelector(".outdoor-pill");
    const outdoorValEl = this.shadowRoot.querySelector(".outdoor-val");
    if (outdoorTempVal !== null) {
      outdoorValEl.textContent = `${formatTemp(outdoorTempVal, hass)} °C`;
      outdoorPill.classList.add("visible");
    } else {
      outdoorValEl.textContent = "";
      outdoorPill.classList.remove("visible");
    }
  }
}

/* ============================================================================
 * ZoneThermOverviewCard & ZoneThermOverviewCardEditor
 * ========================================================================== */

class ZoneThermOverviewCardEditor extends HTMLElement {
  constructor() {
    super();
    this._layout = null;
    this._loading = false;
  }

  setConfig(config) {
    this._config = {
      show_header: true,
      show_headings: true,
      ...config,
    };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (hass && !this._layout && !this._loading) {
      this._fetchLayout();
    } else if (this._form) {
      this._form.hass = hass;
    }
  }

  async _fetchLayout() {
    if (!this._hass) return;
    this._loading = true;
    try {
      this._layout = await this._hass.callWS({
        type: "zonetherm/dashboard_config",
      });
    } catch (_err) {
      this._layout = null;
    } finally {
      this._loading = false;
    }
    this._renderForm();
  }

  _buildSchema() {
    const cs = isCzech(this._hass);
    const options = [
      {
        value: "",
        label: cs
          ? "Všechny byty (celý přehled)"
          : "All Apartments (Full House Overview)",
      },
      ...(this._layout?.apartments || []).map((apt) => ({
        value: apt.apartment_id,
        label: apt.name,
      })),
    ];

    return [
      {
        name: "apartment_id",
        selector: {
          select: {
            options,
            mode: "dropdown",
          },
        },
      },
      { name: "title", selector: { text: {} } },
      { name: "show_header", selector: { boolean: {} } },
      { name: "show_headings", selector: { boolean: {} } },
    ];
  }

  _emitConfig(newConfig) {
    const cleaned = {
      type: "custom:zonetherm-overview-card",
      ...(this._config || {}),
      ...(newConfig || {}),
    };
    if (!cleaned.apartment_id) {
      delete cleaned.apartment_id;
    }
    if (!cleaned.title) {
      delete cleaned.title;
    }
    this._config = cleaned;
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config: this._config },
        bubbles: true,
        composed: true,
      })
    );
  }

  _renderForm() {
    if (!this._form) return;
    const cs = isCzech(this._hass);
    const labels = {
      apartment_id: cs ? "Rozsah (Byt)" : "Scope (Apartment)",
      title: cs ? "Vlastní nadpis (volitelné)" : "Custom Header Title (Optional)",
      show_header: cs
        ? "Zobrazit hlavičku kotle a režimu"
        : "Show Boiler & Mode Header Card",
      show_headings: cs
        ? "Zobrazit nadpisy sekcí (Byty)"
        : "Show Section Headings (Apartments)",
    };
    this._form.hass = this._hass;
    this._form.schema = this._buildSchema();
    this._form.computeLabel = (s) => labels[s.name] || s.name;
    this._form.data = {
      apartment_id: this._config?.apartment_id || "",
      title: this._config?.title || "",
      show_header: this._config?.show_header !== false,
      show_headings: this._config?.show_headings !== false,
    };
  }

  _render() {
    if (!this._form) {
      this.innerHTML = "";
      const wrapper = document.createElement("div");
      wrapper.style.cssText = "display:flex;flex-direction:column;gap:14px;";

      this._form = document.createElement("ha-form");
      this._form.addEventListener("value-changed", (ev) => {
        ev.stopPropagation();
        this._emitConfig(ev.detail.value);
      });
      wrapper.appendChild(this._form);
      this.appendChild(wrapper);
    }
    this._renderForm();
  }
}

class ZoneThermOverviewCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = { show_header: true, show_headings: true };
    this._hass = null;
    this._layout = null;
    this._layoutJson = "";
    this._lastSig = null;
    this._fetching = false;
    this._childCards = [];
    this._holidayEls = [];
    this._aptModeHeadings = [];
  }

  static getConfigElement() {
    return document.createElement("zonetherm-overview-card-editor");
  }

  static getStubConfig() {
    return {
      show_header: true,
      show_headings: true,
    };
  }

  setConfig(config) {
    this._config = {
      show_header: true,
      show_headings: true,
      ...(config || {}),
    };
    this._ensureDom();
    this._renderLayout(true);
  }

  set hass(hass) {
    const firstHass = !this._hass && Boolean(hass);
    this._hass = hass;
    this._ensureDom();

    const sig = getZoneThermSig(hass);
    if ((firstHass || (sig && sig !== this._lastSig)) && !this._fetching) {
      this._lastSig = sig;
      this._fetchLayout();
    }

    this._syncChildrenHass();
  }

  getCardSize() {
    const roomsCount =
      (this._layout?.apartments || []).reduce(
        (acc, apt) => acc + (apt.rooms?.length || 0),
        0
      ) + (this._layout?.unassigned_rooms?.length || 0);
    return Math.max(3, 2 + roomsCount * 2);
  }

  _ensureDom() {
    if (this._initialized) return;
    this._initialized = true;
    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          font-family: var(--primary-font-family, Roboto, sans-serif);
        }
        .overview-root {
          display: flex;
          flex-direction: column;
          gap: 18px;
        }
        .section-block {
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .section-heading {
          display: flex;
          align-items: center;
          flex-wrap: wrap;
          gap: 8px;
          padding: 0 4px;
          font-size: 16px;
          font-weight: 500;
          color: var(--primary-text-color, #e1e1e1);
        }
        .section-heading ha-icon {
          --mdc-icon-size: 20px;
          color: var(--primary-text-color, #e1e1e1);
          opacity: 0.9;
        }
        .apt-holiday {
          display: none;
          --mdc-icon-size: 18px;
          color: #ba68c8;
        }
        .apt-holiday.visible {
          display: inline-flex;
        }
        .apt-pill {
          display: inline-flex;
          align-items: center;
          gap: 7px;
          padding: 3px 10px 3px 9px;
          border-radius: 999px;
          background: rgba(212, 132, 42, 0.16);
          border: 1px solid rgba(212, 132, 42, 0.42);
          font-size: 13px;
        }
        .apt-pill.eco {
          background: rgba(102, 187, 106, 0.16);
          border-color: rgba(102, 187, 106, 0.42);
        }
        .apt-pill-title {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          color: #e6e6e6;
          font-weight: 500;
        }
        .apt-pill-title ha-icon {
          --mdc-icon-size: 16px;
          color: #e6e6e6;
          opacity: 0.9;
        }
        .apt-pill-sep {
          width: 1px;
          height: 12px;
          background: rgba(212, 132, 42, 0.42);
        }
        .apt-pill.eco .apt-pill-sep {
          background: rgba(102, 187, 106, 0.42);
        }
        .apt-pill-mode {
          color: #d4842a;
          font-size: 11px;
          font-weight: 700;
        }
        .apt-pill.eco .apt-pill-mode {
          color: #66bb6a;
        }
        .apt-pill-holiday {
          display: none;
          align-items: center;
          gap: 7px;
        }
        .apt-pill-holiday.visible {
          display: inline-flex;
        }
        .apt-pill-holiday ha-icon {
          --mdc-icon-size: 14px;
          color: #ba68c8;
          opacity: 1;
        }
        .room-diff-badge {
          display: none;
          align-items: center;
          gap: 4px;
          padding: 3px 8px;
          border-radius: 999px;
          font-size: 11px;
          font-weight: 600;
          line-height: 1.3;
          white-space: nowrap;
          background: #242424;
          border: 1px solid rgba(212, 132, 42, 0.42);
          color: #d4842a;
        }
        .room-diff-badge.visible {
          display: inline-flex;
        }
        .room-diff-badge ha-icon {
          --mdc-icon-size: 13px;
          color: inherit;
          opacity: 1;
        }
        .room-diff-badge.eco {
          border-color: rgba(102, 187, 106, 0.42);
          color: #66bb6a;
        }
        .cards-stack {
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .empty-state {
          padding: 20px;
          border-radius: 18px;
          background: #1e1e1e;
          border: 1px dashed rgba(255, 255, 255, 0.14);
          color: #9e9e9e;
          font-size: 13px;
          text-align: center;
        }
      </style>
      <div class="overview-root"></div>
    `;
  }

  async _fetchLayout() {
    if (!this._hass || this._fetching) return;
    this._fetching = true;
    try {
      const layout = await this._hass.callWS({
        type: "zonetherm/dashboard_config",
      });
      const json = JSON.stringify(layout);
      if (json !== this._layoutJson) {
        this._layout = layout;
        this._layoutJson = json;
        this._renderLayout(true);
      }
    } catch (_err) {
      if (!this._layout) {
        this._renderLayout(true);
      }
    } finally {
      this._fetching = false;
    }
  }

  _syncChildrenHass() {
    if (!this._hass) return;
    const hass = this._hass;
    for (const child of this._childCards) {
      child.hass = hass;
    }
    for (const item of this._holidayEls) {
      const active = hass.states?.[item.entityId]?.state === "on";
      item.el.classList.toggle("visible", active);
    }
    const now = new Date();
    for (const entry of this._aptModeHeadings) {
      const { grp, pillEl, modeLabel, diffItems } = entry;
      const aptHolidayOn = Boolean(
        grp.holidayEntity && hass.states?.[grp.holidayEntity]?.state === "on"
      );
      let aptMode = null;
      if (aptHolidayOn) {
        aptMode = "Eco";
      } else {
        for (const rm of grp.rooms || []) {
          const rmSchedMode =
            rm.room_schedule_mode || rm.card?.room_schedule_mode || "apartment";
          if (rmSchedMode === "room") continue;
          const vObj = rm.card?.virtual_valve_entity
            ? hass.states?.[rm.card.virtual_valve_entity]
            : null;
          if (
            vObj?.attributes?.active_mode &&
            !vObj.attributes?.holiday_active
          ) {
            aptMode = vObj.attributes.active_mode;
            break;
          }
        }
        if (!aptMode) {
          aptMode = grp.weeklySchedule
            ? isComfortAtSchedule(grp.weeklySchedule, now)
              ? "Comfort"
              : "Eco"
            : grp.activeMode || "Comfort";
        }
      }
      const aptIsEco = String(aptMode).toLowerCase() !== "comfort";
      const normalizedAptMode = aptIsEco ? "Eco" : "Comfort";
      pillEl.classList.toggle("eco", aptIsEco);
      modeLabel.textContent = normalizedAptMode;

      for (const diff of diffItems) {
        const rm = diff.room;
        const vObj = rm.card?.virtual_valve_entity
          ? hass.states?.[rm.card.virtual_valve_entity]
          : null;
        const vAttrs = vObj?.attributes || {};
        const rmHoliday = Boolean(
          vAttrs.holiday_active ||
            (rm.card?.holiday_entity &&
              hass.states?.[rm.card.holiday_entity]?.state === "on")
        );
        const rawRmMode = rmHoliday
          ? "Eco"
          : vAttrs.active_mode ||
            (rm.card?.weekly_schedule
              ? isComfortAtSchedule(rm.card.weekly_schedule, now)
                ? "Comfort"
                : "Eco"
              : normalizedAptMode);
        const rmIsEco = String(rawRmMode).toLowerCase() !== "comfort";
        const normalizedRmMode = rmIsEco ? "Eco" : "Comfort";
        const diverges = normalizedRmMode !== normalizedAptMode;
        diff.el.classList.toggle("visible", diverges);
        diff.el.classList.toggle("eco", rmIsEco);
        diff.labelEl.textContent = normalizedRmMode;
        diff.el.setAttribute("title", `${rm.zone_name}: ${normalizedRmMode}`);
      }
    }
  }

  _createHeading(icon, text, holidayEntityId = null, aptGroup = null) {
    const row = document.createElement("div");
    row.className = "section-heading";

    if (aptGroup) {
      const pillEl = document.createElement("span");
      pillEl.className = "apt-pill";

      const pillTitle = document.createElement("span");
      pillTitle.className = "apt-pill-title";
      const iconEl = document.createElement("ha-icon");
      iconEl.setAttribute("icon", icon || "mdi:home");
      const titleEl = document.createElement("span");
      titleEl.textContent = text;
      pillTitle.appendChild(iconEl);
      pillTitle.appendChild(titleEl);

      const sepEl = document.createElement("span");
      sepEl.className = "apt-pill-sep";

      const modeLabel = document.createElement("span");
      modeLabel.className = "apt-pill-mode";
      modeLabel.textContent = "Comfort";

      pillEl.appendChild(pillTitle);
      pillEl.appendChild(sepEl);
      pillEl.appendChild(modeLabel);

      if (holidayEntityId) {
        const holWrap = document.createElement("span");
        holWrap.className = "apt-pill-holiday";
        const holSep = document.createElement("span");
        holSep.className = "apt-pill-sep";
        const holidayIcon = document.createElement("ha-icon");
        holidayIcon.setAttribute("icon", "mdi:airplane");
        holWrap.appendChild(holSep);
        holWrap.appendChild(holidayIcon);
        pillEl.appendChild(holWrap);
        this._holidayEls.push({ el: holWrap, entityId: holidayEntityId });
      }

      row.appendChild(pillEl);

      const diffItems = [];
      for (const rm of aptGroup.rooms || []) {
        const rmSchedMode =
          rm.room_schedule_mode || rm.card?.room_schedule_mode || "apartment";
        if (rmSchedMode !== "room") continue;
        const diffEl = document.createElement("span");
        diffEl.className = "room-diff-badge";
        const diffIcon = document.createElement("ha-icon");
        diffIcon.setAttribute("icon", rm.card?.icon || rm.icon || "mdi:door");
        const diffLabel = document.createElement("span");
        diffEl.appendChild(diffIcon);
        diffEl.appendChild(diffLabel);
        row.appendChild(diffEl);
        diffItems.push({ room: rm, el: diffEl, labelEl: diffLabel });
      }

      this._aptModeHeadings.push({
        grp: aptGroup,
        pillEl,
        modeLabel,
        diffItems,
      });
    } else {
      const iconEl = document.createElement("ha-icon");
      iconEl.setAttribute("icon", icon || "mdi:home");

      const titleEl = document.createElement("span");
      titleEl.textContent = text;

      row.appendChild(iconEl);
      row.appendChild(titleEl);
    }
    return row;
  }

  _renderLayout(force = false) {
    if (!this._initialized) return;
    const root = this.shadowRoot.querySelector(".overview-root");
    if (!root) return;
    if (!force && this._childCards.length > 0) return;

    root.innerHTML = "";
    this._childCards = [];
    this._holidayEls = [];
    this._aptModeHeadings = [];

    const cs = isCzech(this._hass);
    if (!this._layout) {
      const loading = document.createElement("div");
      loading.className = "empty-state";
      loading.textContent = cs
        ? "Načítání přehledu ZoneTherm…"
        : "Loading ZoneTherm heating overview…";
      root.appendChild(loading);
      return;
    }

    const cfg = this._config || {};
    const layout = this._layout;
    const showHeader = cfg.show_header !== false;
    const showHeadings = cfg.show_headings !== false;
    const filterAptId = cfg.apartment_id || "";

    if (showHeader && layout.header) {
      const headerSection = document.createElement("div");
      headerSection.className = "section-block";

      const headerTitle = cfg.title || layout.title || (cs ? "Vytápění" : "Heating");
      if (showHeadings) {
        headerSection.appendChild(this._createHeading("mdi:fire", headerTitle));
      }

      const headerCard = document.createElement("zonetherm-header-card");
      headerCard.setConfig({
        ...layout.header,
        title: headerTitle,
      });
      headerSection.appendChild(headerCard);
      this._childCards.push(headerCard);
      root.appendChild(headerSection);
    }

    const groups = [];
    const apartments = filterAptId
      ? (layout.apartments || []).filter((a) => a.apartment_id === filterAptId)
      : layout.apartments || [];

    for (const apt of apartments) {
      groups.push({
        isApartment: true,
        name: apt.name,
        icon: apt.icon || "mdi:home",
        holidayEntity: apt.holiday_entity,
        weeklySchedule: apt.weekly_schedule || null,
        activeMode: apt.active_mode || null,
        rooms: apt.rooms || [],
      });
    }

    if (!filterAptId && (layout.unassigned_rooms || []).length > 0) {
      groups.push({
        isApartment: false,
        name: cs ? "Ostatní místnosti" : "Other Rooms",
        icon: "mdi:radiator",
        holidayEntity: null,
        weeklySchedule: null,
        activeMode: null,
        rooms: layout.unassigned_rooms,
      });
    }

    if (groups.length === 0 || groups.every((g) => g.rooms.length === 0)) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = cs
        ? "Zatím nejsou přidány žádné místnosti v integraci ZoneTherm."
        : "No rooms configured in ZoneTherm yet.";
      root.appendChild(empty);
    } else {
      for (const grp of groups) {
        if (!grp.rooms.length) continue;
        const sec = document.createElement("div");
        sec.className = "section-block";

        if (showHeadings) {
          sec.appendChild(
            this._createHeading(
              grp.icon,
              grp.name,
              grp.holidayEntity,
              grp.isApartment ? grp : null
            )
          );
        }

        const stack = document.createElement("div");
        stack.className = "cards-stack";
        for (const room of grp.rooms) {
          const pill = document.createElement("zonetherm-pill-card");
          pill.setConfig(room.card);
          stack.appendChild(pill);
          this._childCards.push(pill);
        }
        sec.appendChild(stack);
        root.appendChild(sec);
      }
    }

    this._syncChildrenHass();
  }
}

/* ============================================================================
 * ZoneThermPopupDialog (Built-in Header & Room Settings Popups)
 * ========================================================================== */

function sanitizeChartUrl(rawUrl) {
  const s = String(rawUrl || "").trim();
  if (!s) return "";
  if (/^https?:\/\//i.test(s) || s.startsWith("/")) {
    return s;
  }
  return "";
}

function inferRoomControlScope(cfg) {
  if (cfg.temp_control_mode) {
    return cfg.temp_control_mode;
  }
  const cEnt = String(cfg.comfort_entity || "");
  const vEnt = String(cfg.virtual_valve_entity || cfg.virtual_entity || "");
  const zoneMatch = vEnt.match(/^sensor\.zonetherm_(.+)_virtual_valve$/);
  const zoneId = zoneMatch ? zoneMatch[1] : "";
  if (zoneId && cEnt === `number.zonetherm_${zoneId}_comfort_temp`) {
    return "room";
  }
  if (/^number\.zonetherm_.+_comfort_temp$/.test(cEnt)) {
    return "apartment";
  }
  return "room";
}

function callNumberStep(hass, entityId, direction, fallbackStep = 0.5) {
  if (!hass || !entityId) return;
  const st = hass.states[entityId];
  if (st?.attributes?.editable === false) return;
  const attrs = st?.attributes || {};
  const step = Number.isFinite(Number(attrs.step)) ? Number(attrs.step) : fallbackStep;
  const min = Number.isFinite(Number(attrs.min)) ? Number(attrs.min) : -50;
  const max = Number.isFinite(Number(attrs.max)) ? Number(attrs.max) : 100;
  const cur = readNum(hass, entityId, min);
  const decimals = step < 1 ? (String(step).split(".")[1]?.length || 1) : 0;
  const next = Number(
    Math.min(max, Math.max(min, cur + direction * step)).toFixed(decimals)
  );
  const domain = entityId.split(".")[0];
  hass.callService(domain, "set_value", { entity_id: entityId, value: next });
}

function callEntityToggle(hass, entityId) {
  if (!hass || !entityId) return;
  const domain = entityId.split(".")[0];
  hass.callService(domain, "toggle", { entity_id: entityId });
}

class ZoneThermPopupDialog extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._mode = "room";
    this._config = {};
    this._hass = null;
    this._apartments = null;
    this._historyData = null;
    this._historyLoaded = false;
    this._holidayPicker = null;
    this._boostPicker = null;
    this._schedulePicker = null;
    this._notifPicker = null;
    this._layout = null;
    this._expandedChartState = null;
    this._onKeyDown = (ev) => {
      if (this.shadowRoot?.querySelector(".chart-modal-backdrop")) {
        if (ev.key === "Escape") {
          this._closeExpandedChart();
          return;
        }
        if (ev.key === "ArrowLeft") {
          ev.preventDefault();
          this._panExpandedChart(1);
          return;
        }
        if (ev.key === "ArrowRight") {
          ev.preventDefault();
          this._panExpandedChart(-1);
          return;
        }
      } else if (ev.key === "Escape") {
        this.close();
      }
    };
  }

  open(mode, config, hass) {
    this._mode = mode;
    this._config = { ...(config || {}) };
    this._hass = hass;
    this._historyLoaded = false;
    this._historyData = null;
    this._expandedChartState = null;
    this._holidayPicker = null;
    this._boostPicker = null;
    this._schedulePicker = null;
    this._notifPicker = null;
    this._apartments = Array.isArray(config?.apartments) ? config.apartments : null;
    this._renderSkeleton();
    this._bindEvents();
    this._update();

    if (hass && (mode === "header" || mode === "room")) {
      this._fetchApartments();
    }
    if (mode === "room" && !sanitizeChartUrl(this._config.chart_url) && hass) {
      this._fetchHistory();
    }
    document.addEventListener("keydown", this._onKeyDown);
  }

  close() {
    document.removeEventListener("keydown", this._onKeyDown);
    if (window.__zoneThermActivePopup === this) {
      window.__zoneThermActivePopup = null;
    }
    this.remove();
  }

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  async _fetchApartments() {
    if (!this._hass) return;
    try {
      const layout = await this._hass.callWS({
        type: "zonetherm/dashboard_config",
      });
      this._layout = layout;
      this._apartments = (layout?.apartments || []).map((a) => ({
        apartment_id: a.apartment_id,
        name: a.name,
        icon: a.icon,
        holiday_entity: a.holiday_entity,
        weekly_schedule: a.weekly_schedule,
      }));
      if (this._schedulePicker) {
        this._schedulePicker.loading = false;
      }
      if (!this._holidayPicker && !this._boostPicker && !this._notifPicker) {
        this._renderBody();
        this._update();
      }
      if (this._expandedChartState) {
        this._refreshExpandedChartModal();
      }
    } catch (_err) {
      this._apartments = [];
    }
  }

  async _fetchHistory() {
    if (!this._hass || this._historyLoaded) return;
    this._historyLoaded = true;
    const tempEnt = this._config.temp_entity;
    const realValveEnt = this._config.valve_entity;
    const secondValveEnt =
      this._config.valve_entity_2 || this._config.valve_right_entity;
    const virtualEnt =
      this._config.virtual_valve_entity || this._config.virtual_entity;
    const dryRunEnt = this._config.dry_run_entity || DEFAULT_DRY_RUN_ENTITY;
    const dryAttrs = this._hass.states?.[dryRunEnt]?.attributes || {};
    const boilerEnt = this._config.boiler_entity || dryAttrs.boiler_entity;
    const entityIds = [
      tempEnt,
      realValveEnt,
      secondValveEnt,
      virtualEnt,
      boilerEnt,
      dryRunEnt,
    ].filter((e, i, arr) => Boolean(e) && arr.indexOf(e) === i);
    if (entityIds.length === 0) return;

    const end = new Date();
    const start = new Date(end.getTime() - 24 * 3600 * 1000);
    this._historyRange = { start: start.getTime(), end: end.getTime() };
    try {
      const res = await this._hass.callWS({
        type: "history/history_during_period",
        start_time: start.toISOString(),
        end_time: end.toISOString(),
        entity_ids: entityIds,
        include_start_time_state: true,
        significant_changes_only: false,
        minimal_response: false,
        no_attributes: false,
      });
      this._historyData = res || {};
    } catch (_err) {
      this._historyData = {};
    }
    this._renderHistoryChart();
  }

  _renderSkeleton() {
    this.shadowRoot.innerHTML = `
      <style>
        :host {
          position: fixed;
          inset: 0;
          z-index: 9999;
          display: flex;
          align-items: center;
          justify-content: center;
          padding: 16px;
          box-sizing: border-box;
          font-family: var(--primary-font-family, Roboto, sans-serif);
        }
        .backdrop {
          position: fixed;
          inset: 0;
          background: rgba(0, 0, 0, 0.62);
          backdrop-filter: blur(5px);
        }
        .dialog {
          position: relative;
          width: 100%;
          max-width: 560px;
          max-height: 90vh;
          overflow-y: auto;
          background: #1c1c1c;
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 24px;
          padding: 16px;
          box-sizing: border-box;
          color: #f2f2f2;
          box-shadow: 0 24px 60px rgba(0, 0, 0, 0.55);
          display: flex;
          flex-direction: column;
          gap: 12px;
        }
        .top-bar {
          display: flex;
          align-items: center;
          gap: 10px;
        }
        .title-pill {
          flex: 1;
          min-width: 0;
          display: flex;
          align-items: center;
          gap: 10px;
          padding: 6px 14px 6px 8px;
          height: 46px;
          box-sizing: border-box;
          background: #252525;
          border-radius: 999px;
          border: 1px solid rgba(255, 255, 255, 0.06);
        }
        .title-icon-wrap {
          width: 34px;
          height: 34px;
          border-radius: 50%;
          background: #333333;
          display: flex;
          align-items: center;
          justify-content: center;
          color: #e8e8e8;
          flex-shrink: 0;
        }
        .title-icon-wrap ha-icon {
          --mdc-icon-size: 18px;
        }
        .title-text {
          font-size: 15px;
          font-weight: 600;
          color: #ffffff;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .close-btn {
          width: 46px;
          height: 46px;
          border-radius: 50%;
          border: 1px solid rgba(255, 255, 255, 0.06);
          background: #252525;
          color: #d8d8d8;
          display: flex;
          align-items: center;
          justify-content: center;
          cursor: pointer;
          flex-shrink: 0;
          transition: background 0.2s ease;
        }
        .close-btn:hover {
          background: #333333;
          color: #ffffff;
        }
        .body-stack {
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .grid-2 {
          display: grid;
          grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
          gap: 10px;
        }
        @media (max-width: 480px) {
          .grid-2 {
            grid-template-columns: minmax(0, 1fr);
          }
          .tile-row {
            flex-wrap: wrap;
          }
        }
        .tile {
          background: #222222;
          border: 1px solid rgba(255, 255, 255, 0.07);
          border-radius: 16px;
          padding: 12px 14px;
          display: flex;
          flex-direction: column;
          gap: 10px;
          min-width: 0;
          box-sizing: border-box;
        }
        .tile.clickable {
          cursor: pointer;
          transition: border-color 0.2s ease, background 0.2s ease;
        }
        .tile.clickable:hover {
          border-color: rgba(255, 255, 255, 0.16);
          background: #272727;
        }
        .tile-row {
          flex-direction: row;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
        }
        .tile-head {
          display: flex;
          align-items: center;
          gap: 10px;
          min-width: 0;
        }
        .badge-circle {
          width: 36px;
          height: 36px;
          border-radius: 50%;
          display: flex;
          align-items: center;
          justify-content: center;
          flex-shrink: 0;
          background: #333333;
          color: #9e9e9e;
        }
        .badge-circle ha-icon {
          --mdc-icon-size: 19px;
        }
        .badge-circle.blue {
          background: rgba(33, 150, 243, 0.18);
          color: #42a5f5;
        }
        .badge-circle.amber {
          background: rgba(212, 132, 42, 0.22);
          color: #f09d3d;
        }
        .badge-circle.green {
          background: rgba(102, 187, 106, 0.2);
          color: #66bb6a;
        }
        .badge-circle.red {
          background: rgba(229, 57, 53, 0.2);
          color: #ef5350;
        }
        .badge-circle.teal {
          background: rgba(38, 166, 154, 0.2);
          color: #26a69a;
        }
        .badge-circle.yellow {
          background: rgba(255, 213, 79, 0.2);
          color: #ffd54f;
        }
        .badge-circle.purple {
          background: rgba(186, 104, 200, 0.2);
          color: #ba68c8;
        }
        .tile.tile-comfort {
          border-color: rgba(240, 157, 61, 0.42);
        }
        .tile.tile-eco {
          border-color: rgba(102, 187, 106, 0.42);
        }
        .tile.boost-tile {
          border-color: rgba(255, 213, 79, 0.42);
          background: #222222;
        }
        .tile.boost-tile:hover {
          border-color: rgba(255, 213, 79, 0.72);
          background: #272727;
        }
        .tile.boost-tile.active {
          border-color: #ffd54f;
          background: rgba(255, 213, 79, 0.16);
          box-shadow: 0 0 12px rgba(255, 213, 79, 0.16);
        }
        .tile.holiday-tile {
          border-color: rgba(186, 104, 200, 0.42);
          background: #222222;
        }
        .tile.holiday-tile:hover {
          border-color: rgba(186, 104, 200, 0.72);
          background: #272727;
        }
        .tile.holiday-tile.scheduled {
          border-color: rgba(186, 104, 200, 0.75);
          border-style: dashed;
          background: rgba(186, 104, 200, 0.08);
        }
        .tile.holiday-tile.active {
          border-color: #ba68c8;
          border-style: solid;
          background: rgba(186, 104, 200, 0.18);
          box-shadow: 0 0 12px rgba(186, 104, 200, 0.16);
        }
        .tile-clear-btn {
          display: none;
          align-items: center;
          justify-content: center;
          padding: 4px 9px;
          border-radius: 999px;
          border: 1px solid rgba(255, 255, 255, 0.18);
          background: rgba(0, 0, 0, 0.28);
          color: #f0f0f0;
          font-size: 11px;
          font-weight: 600;
          cursor: pointer;
          flex-shrink: 0;
        }
        .tile-clear-btn:hover {
          background: rgba(0, 0, 0, 0.45);
          border-color: rgba(255, 255, 255, 0.35);
        }
        .tile-clear-btn.visible {
          display: inline-flex;
        }
        .tile-meta {
          display: flex;
          flex-direction: column;
          min-width: 0;
        }
        .tile-title {
          font-size: 13px;
          font-weight: 600;
          color: #f0f0f0;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .tile-sub {
          font-size: 12px;
          color: #9e9e9e;
          margin-top: 2px;
        }
        .tile-lock-badge {
          display: none;
          align-items: center;
          gap: 3px;
          margin-top: 4px;
          padding: 1px 6px;
          border-radius: 999px;
          background: rgba(144, 202, 249, 0.14);
          border: 1px solid rgba(144, 202, 249, 0.35);
          color: #90caf9;
          font-size: 10px;
          font-weight: 600;
          width: fit-content;
        }
        .tile-lock-badge ha-icon {
          --mdc-icon-size: 11px;
        }
        .stepper {
          display: flex;
          align-items: center;
          justify-content: space-between;
          background: #2b2b2b;
          border-radius: 12px;
          padding: 4px 6px;
          gap: 6px;
          min-width: 140px;
        }
        .stepper.locked {
          opacity: 0.68;
          background: #242424;
        }
        .step-btn {
          width: 34px;
          height: 30px;
          border: none;
          border-radius: 9px;
          background: transparent;
          color: #e0e0e0;
          font-size: 18px;
          font-weight: 500;
          cursor: pointer;
          display: flex;
          align-items: center;
          justify-content: center;
        }
        .step-btn:hover:not(:disabled) {
          background: rgba(255, 255, 255, 0.08);
          color: #ffffff;
        }
        .step-btn:disabled {
          opacity: 0.35;
          cursor: not-allowed;
        }
        .step-val {
          font-size: 14px;
          font-weight: 600;
          color: #ffffff;
          min-width: 44px;
          text-align: center;
        }
        .select-box {
          width: 100%;
          padding: 8px 10px;
          border-radius: 10px;
          background: #2b2b2b;
          color: #f0f0f0;
          border: 1px solid rgba(255, 255, 255, 0.08);
          font-size: 13px;
          outline: none;
        }
        .section-card {
          background: #222222;
          border: 1px solid rgba(255, 255, 255, 0.07);
          border-radius: 16px;
          padding: 14px 16px;
          display: flex;
          flex-direction: column;
          gap: 12px;
        }
        .section-card-title {
          font-size: 15px;
          font-weight: 500;
          color: #e8e8e8;
        }
        .switch-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
        }
        .switch-left {
          display: flex;
          align-items: center;
          gap: 10px;
          min-width: 0;
        }
        .switch-left ha-icon {
          --mdc-icon-size: 20px;
          color: #9e9e9e;
        }
        .switch-left ha-icon.on {
          color: #ffb300;
        }
        .ha-toggle {
          position: relative;
          width: 42px;
          height: 24px;
          border-radius: 999px;
          background: #444444;
          border: none;
          cursor: pointer;
          padding: 0;
          flex-shrink: 0;
          transition: background 0.2s ease;
        }
        .ha-toggle.on {
          background: #29b6f6;
        }
        .ha-toggle.boost.on {
          background: #f0a52b;
        }
        .ha-toggle.holiday.on {
          background: #ab47bc;
        }
        .ha-toggle::after {
          content: "";
          position: absolute;
          top: 3px;
          left: 3px;
          width: 18px;
          height: 18px;
          border-radius: 50%;
          background: #ffffff;
          transition: transform 0.2s ease;
        }
        .ha-toggle.on::after {
          transform: translateX(18px);
        }
        .popup-section {
          background: rgba(255, 255, 255, 0.025);
          border: 1px solid rgba(255, 255, 255, 0.07);
          border-radius: 18px;
          padding: 12px 14px;
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .popup-section-head {
          display: flex;
          align-items: center;
          gap: 7px;
          font-size: 12px;
          font-weight: 600;
          letter-spacing: 0.04em;
          text-transform: uppercase;
          color: #a6a6a6;
          padding: 0 2px;
        }
        .popup-section-head ha-icon {
          --mdc-icon-size: 16px;
          color: #b8b8b8;
        }
        .scope-banner {
          display: flex;
          align-items: center;
          gap: 10px;
          padding: 10px 14px;
          border-radius: 14px;
          font-size: 12px;
          line-height: 1.35;
          border: 1px solid rgba(255, 255, 255, 0.08);
          background: #23262b;
          color: #d4dce6;
        }
        .scope-banner.apartment {
          background: rgba(212, 132, 42, 0.12);
          border-color: rgba(212, 132, 42, 0.35);
          color: #f3c48a;
        }
        .scope-banner.room {
          background: rgba(102, 187, 106, 0.12);
          border-color: rgba(102, 187, 106, 0.32);
          color: #b7e6b9;
        }
        .scope-banner.boost {
          background: rgba(255, 213, 79, 0.1);
          border-color: rgba(255, 213, 79, 0.35);
          color: #ffe082;
        }
        .scope-banner ha-icon {
          --mdc-icon-size: 18px;
          flex-shrink: 0;
        }
        .stats-chips {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
          align-items: center;
        }
        .chip {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          padding: 6px 10px;
          border-radius: 999px;
          background: #262626;
          border: 1px solid rgba(255, 255, 255, 0.07);
          font-size: 12px;
          color: #cccccc;
        }
        .chip.btn {
          cursor: pointer;
        }
        .chip.btn.active {
          background: rgba(33, 150, 243, 0.18);
          border-color: rgba(33, 150, 243, 0.45);
          color: #90caf9;
        }
        .chip.btn.boost-active {
          background: rgba(255, 213, 79, 0.2);
          border-color: rgba(255, 213, 79, 0.58);
          color: #ffd54f;
          font-weight: 600;
        }
        .chip ha-icon {
          --mdc-icon-size: 15px;
        }
        .chart-panel {
          background: #14181e;
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 16px;
          padding: 12px;
          display: flex;
          flex-direction: column;
          gap: 8px;
        }
        .chart-head {
          display: flex;
          align-items: center;
          justify-content: space-between;
          font-size: 12px;
          color: #9e9e9e;
        }
        .chart-link {
          color: #64b5f6;
          text-decoration: none;
          font-weight: 600;
        }
        .chart-link:hover {
          text-decoration: underline;
        }
        .chart-iframe {
          width: 100%;
          height: 270px;
          border: none;
          border-radius: 10px;
          background: #101419;
        }
        .chart-svg-wrap {
          width: 100%;
          min-height: 185px;
          display: flex;
          flex-direction: column;
          align-items: stretch;
          justify-content: center;
          gap: 6px;
        }
        .chart-panel.expandable .chart-svg-wrap,
        .chart-panel.expandable .chart-head {
          cursor: pointer;
        }
        .chart-panel.expandable:hover {
          border-color: rgba(100, 181, 246, 0.35);
        }
        .chart-head-right {
          display: inline-flex;
          align-items: center;
          gap: 8px;
        }
        .chart-expand-icon {
          --mdc-icon-size: 16px;
          color: #64b5f6;
          opacity: 0.85;
        }
        .chart-modal-backdrop {
          position: fixed;
          inset: 0;
          z-index: 30;
          background: rgba(0, 0, 0, 0.78);
          backdrop-filter: blur(6px);
          display: flex;
          align-items: center;
          justify-content: center;
          padding: 16px;
          box-sizing: border-box;
        }
        .chart-modal {
          width: min(95vw, 1080px);
          max-height: 92vh;
          overflow-y: auto;
          background: #181a1f;
          border: 1px solid rgba(255, 255, 255, 0.12);
          border-radius: 22px;
          padding: 18px 20px;
          box-sizing: border-box;
          box-shadow: 0 28px 80px rgba(0, 0, 0, 0.72);
          display: flex;
          flex-direction: column;
          gap: 12px;
        }
        .chart-modal-head {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
        }
        .chart-modal-title {
          display: flex;
          flex-direction: column;
          gap: 2px;
          min-width: 0;
        }
        .chart-modal-title strong {
          font-size: 16px;
          color: #f5f5f5;
        }
        .chart-modal-title span {
          font-size: 12px;
          color: #9e9e9e;
        }
        .chart-hover-bar {
          position: sticky;
          top: 0;
          z-index: 2;
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          gap: 8px 14px;
          min-height: 24px;
          padding: 6px 12px;
          border-radius: 10px;
          background: rgba(24, 26, 31, 0.94);
          backdrop-filter: blur(8px);
          border: 1px solid rgba(255, 255, 255, 0.08);
          font-size: 12px;
          color: #b4becb;
        }
        .chart-hover-bar strong {
          color: #f2f2f2;
        }
        .chart-toolbar {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: space-between;
          gap: 8px 12px;
        }
        .chart-toolbar-group {
          display: inline-flex;
          flex-wrap: wrap;
          align-items: center;
          gap: 6px;
        }
        .chart-seg {
          display: inline-flex;
          align-items: center;
          gap: 2px;
          background: #23262d;
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 10px;
          padding: 3px;
        }
        .chart-seg-btn {
          border: none;
          border-radius: 7px;
          padding: 4px 9px;
          font-size: 11px;
          font-weight: 600;
          cursor: pointer;
          background: transparent;
          color: #9aa5b4;
          transition: background 0.15s ease, color 0.15s ease;
        }
        .chart-seg-btn:hover:not(:disabled) {
          color: #ffffff;
          background: rgba(255, 255, 255, 0.07);
        }
        .chart-seg-btn.active {
          background: #353b47;
          color: #ffffff;
        }
        .chart-seg-btn:disabled {
          opacity: 0.35;
          cursor: not-allowed;
        }
        .chart-nav-btn {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          min-width: 28px;
          height: 26px;
          padding: 0 8px;
          border-radius: 8px;
          border: 1px solid rgba(255, 255, 255, 0.1);
          background: #23262d;
          color: #d6dde6;
          font-size: 12px;
          font-weight: 600;
          cursor: pointer;
          transition: background 0.15s ease, border-color 0.15s ease;
        }
        .chart-nav-btn:hover:not(:disabled) {
          background: #2f343e;
          border-color: rgba(255, 255, 255, 0.22);
        }
        .chart-nav-btn:disabled {
          opacity: 0.35;
          cursor: not-allowed;
        }
        .chart-nav-btn ha-icon {
          --mdc-icon-size: 16px;
        }
        .chart-window-label {
          font-size: 11px;
          font-weight: 500;
          color: #b4becb;
          padding: 0 4px;
          white-space: nowrap;
        }
        .chart-loading-pill {
          font-size: 11px;
          color: #64b5f6;
          padding: 2px 8px;
          border-radius: 999px;
          background: rgba(100, 181, 246, 0.12);
          border: 1px solid rgba(100, 181, 246, 0.3);
        }
        .chart-rooms-row {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: space-between;
          gap: 8px 12px;
        }
        .chart-rooms-chips {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          gap: 6px;
        }
        .chart-room-chip {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          padding: 4px 10px;
          border-radius: 999px;
          border: 1px solid rgba(255, 255, 255, 0.1);
          background: #22252c;
          color: #9aa5b4;
          font-size: 11px;
          font-weight: 600;
          cursor: pointer;
          transition: background 0.15s ease, border-color 0.15s ease, color 0.15s ease;
        }
        .chart-room-chip:hover {
          background: #2b2f38;
          color: #e4e9f0;
        }
        .chart-room-chip.selected {
          color: #f5f5f5;
          background: rgba(255, 255, 255, 0.08);
        }
        .chart-room-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          flex-shrink: 0;
        }
        .chart-stack-list {
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .chart-stack-item {
          background: rgba(255, 255, 255, 0.025);
          border: 1px solid rgba(255, 255, 255, 0.07);
          border-radius: 14px;
          padding: 10px 12px 8px;
          display: flex;
          flex-direction: column;
          gap: 6px;
        }
        .chart-stack-head {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 10px;
          padding: 0 4px;
        }
        .chart-stack-title {
          display: inline-flex;
          align-items: center;
          gap: 7px;
          font-size: 13px;
          font-weight: 600;
          color: #f0f0f0;
        }
        .chart-stack-stats {
          font-size: 11px;
          color: #9aa5b4;
          font-weight: 500;
        }
        .chart-modal svg {
          cursor: crosshair;
          touch-action: none;
        }
        .chart-legend {
          display: flex;
          flex-wrap: wrap;
          gap: 12px;
          align-items: center;
          padding: 2px 4px 0;
          font-size: 11px;
          color: #b4becb;
        }
        .legend-item {
          display: inline-flex;
          align-items: center;
          gap: 5px;
        }
        .legend-swatch {
          width: 11px;
          height: 3px;
          border-radius: 2px;
          display: inline-block;
        }
        .legend-swatch.band {
          height: 10px;
          width: 10px;
          border-radius: 2px;
        }
        .chart-empty {
          font-size: 12px;
          color: #777777;
          padding: 28px 12px;
          text-align: center;
        }
        .tile.scheduled {
          border-color: rgba(186, 104, 200, 0.48);
          border-style: dashed;
        }
        .cal-wrap {
          display: flex;
          flex-direction: column;
          gap: 12px;
        }
        .cal-top {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
        }
        .cal-back {
          display: inline-flex;
          align-items: center;
          gap: 4px;
          padding: 6px 10px;
          border-radius: 10px;
          border: 1px solid rgba(255, 255, 255, 0.1);
          background: #282828;
          color: #e0e0e0;
          font-size: 12px;
          font-weight: 600;
          cursor: pointer;
        }
        .cal-back:hover {
          background: #333333;
        }
        .cal-presets {
          display: flex;
          flex-wrap: wrap;
          gap: 6px;
        }
        .cal-preset-btn {
          padding: 6px 10px;
          border-radius: 999px;
          border: 1px solid rgba(186, 104, 200, 0.35);
          background: rgba(186, 104, 200, 0.1);
          color: #e1bee7;
          font-size: 12px;
          font-weight: 500;
          cursor: pointer;
        }
        .cal-preset-btn:hover {
          background: rgba(186, 104, 200, 0.22);
        }
        .cal-card {
          background: #222222;
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 16px;
          padding: 12px;
          display: flex;
          flex-direction: column;
          gap: 10px;
        }
        .cal-nav {
          display: flex;
          align-items: center;
          justify-content: space-between;
        }
        .cal-nav-btn {
          width: 30px;
          height: 30px;
          border-radius: 9px;
          border: none;
          background: #2d2d2d;
          color: #e0e0e0;
          cursor: pointer;
          font-size: 16px;
          display: flex;
          align-items: center;
          justify-content: center;
        }
        .cal-nav-btn:hover {
          background: #3a3a3a;
        }
        .cal-month-lbl {
          font-size: 14px;
          font-weight: 600;
          color: #ffffff;
          text-transform: capitalize;
        }
        .cal-grid {
          display: grid;
          grid-template-columns: repeat(7, 1fr);
          gap: 3px;
          text-align: center;
        }
        .cal-dow {
          font-size: 11px;
          font-weight: 600;
          color: #888888;
          padding-bottom: 4px;
        }
        .cal-day {
          height: 34px;
          border: none;
          border-radius: 10px;
          background: transparent;
          color: #e8e8e8;
          font-size: 13px;
          font-weight: 500;
          cursor: pointer;
          display: flex;
          align-items: center;
          justify-content: center;
        }
        .cal-day:hover:not(:disabled) {
          background: rgba(255, 255, 255, 0.08);
        }
        .cal-day:disabled {
          color: #525252;
          cursor: default;
        }
        .cal-day.today:not(.endpoint) {
          border: 1px solid rgba(186, 104, 200, 0.55);
        }
        .cal-day.in-range {
          background: rgba(186, 104, 200, 0.22);
          color: #f3e5f5;
          border-radius: 6px;
        }
        .cal-day.endpoint {
          background: #ab47bc;
          color: #ffffff;
          font-weight: 700;
          border-radius: 10px;
        }
        .cal-time-row {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
          background: #222222;
          border: 1px solid rgba(255, 255, 255, 0.08);
          border-radius: 14px;
          padding: 10px 12px;
          font-size: 12px;
          color: #cccccc;
        }
        .cal-time-controls {
          display: flex;
          align-items: center;
          gap: 6px;
        }
        .cal-time-pill {
          padding: 4px 8px;
          border-radius: 8px;
          border: 1px solid rgba(255, 255, 255, 0.09);
          background: #2b2b2b;
          color: #cccccc;
          font-size: 11px;
          cursor: pointer;
        }
        .cal-time-pill.active {
          background: rgba(186, 104, 200, 0.28);
          border-color: #ba68c8;
          color: #ffffff;
          font-weight: 600;
        }
        .cal-time-input {
          background: #2b2b2b;
          color: #ffffff;
          border: 1px solid rgba(255, 255, 255, 0.12);
          border-radius: 8px;
          padding: 4px 6px;
          font-size: 12px;
        }
        .cal-summary {
          font-size: 12px;
          color: #e1bee7;
          background: rgba(186, 104, 200, 0.12);
          border: 1px solid rgba(186, 104, 200, 0.32);
          border-radius: 12px;
          padding: 9px 12px;
        }
        .cal-actions {
          display: flex;
          justify-content: flex-end;
          gap: 8px;
        }
        .cal-btn-cancel {
          padding: 9px 14px;
          border-radius: 12px;
          border: 1px solid rgba(255, 255, 255, 0.12);
          background: #2a2a2a;
          color: #e0e0e0;
          font-size: 13px;
          font-weight: 600;
          cursor: pointer;
        }
        .cal-btn-confirm {
          padding: 9px 16px;
          border-radius: 12px;
          border: none;
          background: #ab47bc;
          color: #ffffff;
          font-size: 13px;
          font-weight: 600;
          cursor: pointer;
        }
        .cal-btn-confirm:disabled {
          opacity: 0.45;
          cursor: not-allowed;
        }
        ${WEEKLY_SCHEDULE_STYLES}
        .nf-wrap { display: flex; flex-direction: column; gap: 12px; }
        .nf-top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
        .nf-seg {
          display: inline-grid; grid-template-columns: 1fr 1fr; gap: 4px;
          background: #1b1b1b; border: 1px solid rgba(255,255,255,0.08);
          border-radius: 12px; padding: 3px; width: 100%;
        }
        .nf-seg-btn {
          padding: 8px 12px; border-radius: 9px; border: none;
          background: transparent; color: #aaaaaa; font-size: 13px; font-weight: 600;
          cursor: pointer; transition: background 0.15s ease, color 0.15s ease;
        }
        .nf-seg-btn.active {
          background: rgba(212, 132, 42, 0.24); color: #ffb74d;
        }
        .nf-box {
          background: #202020; border: 1px solid rgba(255,255,255,0.08);
          border-radius: 16px; padding: 12px 14px;
          display: flex; flex-direction: column; gap: 10px;
        }
        .nf-box-title {
          font-size: 13px; font-weight: 700; color: #f0f0f0;
          display: flex; align-items: center; gap: 8px;
        }
        .nf-url-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
        .nf-input {
          flex: 1; min-width: 150px; padding: 8px 10px; border-radius: 10px;
          border: 1px solid rgba(255,255,255,0.12); background: #2a2a2a;
          color: #ffffff; font-size: 13px; outline: none;
        }
        .nf-mini-btn {
          padding: 7px 10px; border-radius: 10px;
          border: 1px solid rgba(255,255,255,0.12); background: #2b2b2b;
          color: #e0e0e0; font-size: 12px; font-weight: 600; cursor: pointer;
          white-space: nowrap;
        }
        .nf-mini-btn:hover { background: #363636; }
        .nf-person-card {
          background: #262626; border: 1px solid rgba(255,255,255,0.07);
          border-radius: 14px; padding: 10px 12px;
          display: flex; flex-direction: column; gap: 8px;
        }
        .nf-person-head {
          display: flex; align-items: center; justify-content: space-between; gap: 8px;
        }
        .nf-person-name { font-size: 14px; font-weight: 600; color: #ffffff; }
        .nf-dev-row { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; margin-top: 2px; }
        .nf-dev-chip {
          font-size: 11px; padding: 2px 7px; border-radius: 999px;
          background: rgba(255,255,255,0.06); color: #cccccc;
          display: inline-flex; align-items: center; gap: 4px;
        }
        .nf-dev-chip.warn {
          background: rgba(255, 82, 82, 0.14); color: #ff8a80;
        }
        .nf-cat-row {
          display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px;
        }
        @media (max-width: 520px) {
          .nf-cat-row { grid-template-columns: 1fr; }
        }
        .nf-cat-btn {
          display: flex; align-items: center; justify-content: center; gap: 6px;
          padding: 7px 8px; border-radius: 10px;
          border: 1px solid rgba(255,255,255,0.1); background: #1e1e1e;
          color: #9e9e9e; font-size: 12px; font-weight: 600; cursor: pointer;
        }
        .nf-cat-btn ha-icon { --mdc-icon-size: 15px; }
        .nf-cat-btn.live.active {
          border-color: rgba(212,132,42,0.75); background: rgba(212,132,42,0.2); color: #ffb74d;
        }
        .nf-cat-btn.warn.active {
          border-color: rgba(255,152,0,0.75); background: rgba(255,152,0,0.18); color: #ffd180;
        }
        .nf-cat-btn.crit.active {
          border-color: rgba(255,82,82,0.75); background: rgba(255,82,82,0.2); color: #ff8a80;
        }
      </style>
      <div class="backdrop"></div>
      <div class="dialog" role="dialog" aria-modal="true">
        <div class="top-bar">
          <div class="title-pill">
            <div class="title-icon-wrap">
              <ha-icon class="popup-icon"></ha-icon>
            </div>
            <span class="title-text"></span>
          </div>
          <button class="close-btn" type="button" aria-label="Close">
            <ha-icon icon="mdi:close"></ha-icon>
          </button>
        </div>
        <div class="body-stack"></div>
      </div>
    `;
    this._renderBody();
  }

  _bindEvents() {
    this.shadowRoot
      .querySelector(".backdrop")
      .addEventListener("click", () => this.close());
    this.shadowRoot
      .querySelector(".close-btn")
      .addEventListener("click", () => this.close());
  }

  _renderBody() {
    const body = this.shadowRoot.querySelector(".body-stack");
    const iconEl = this.shadowRoot.querySelector(".popup-icon");
    const titleEl = this.shadowRoot.querySelector(".title-text");
    if (!body || !iconEl || !titleEl) return;

    const cs = isCzech(this._hass);
    body.innerHTML = "";

    if (this._holidayPicker) {
      iconEl.setAttribute("icon", "mdi:airplane");
      titleEl.textContent = this._holidayPicker.title;
      this._renderHolidayCalendar(body, cs);
      return;
    }

    if (this._boostPicker) {
      iconEl.setAttribute("icon", "mdi:rocket-launch");
      titleEl.textContent = this._boostPicker.title;
      this._renderBoostPicker(body, cs);
      return;
    }

    if (this._schedulePicker) {
      iconEl.setAttribute("icon", "mdi:calendar-clock");
      titleEl.textContent = this._schedulePicker.title;
      this._renderWeeklySchedulePicker(body, cs);
      return;
    }

    if (this._notifPicker) {
      iconEl.setAttribute("icon", "mdi:bell-ring");
      titleEl.textContent = cs ? "Nastavení notifikací" : "Notification Settings";
      this._renderNotificationPicker(body, cs);
      return;
    }

    if (this._mode === "header") {
      iconEl.setAttribute("icon", "mdi:radiator");
      titleEl.textContent = cs
        ? "Ovládací centrum topení"
        : "Heating Control Center";
      this._buildHeaderPopupBody(body, cs);
    } else {
      const cfg = this._config;
      iconEl.setAttribute("icon", cfg.icon || "mdi:chart-line");
      titleEl.textContent =
        cfg.room_name || cfg.name || (cs ? "Místnost" : "Room");
      this._buildRoomPopupBody(body, cs);
      if (this._historyData && !sanitizeChartUrl(cfg.chart_url)) {
        this._renderHistoryChart();
      }
    }
  }

  _toLocalDateStr(d) {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  _parseDateStr(ds) {
    const [y, m, d] = String(ds).split("-").map(Number);
    return new Date(y, (m || 1) - 1, d || 1);
  }

  _formatShortDate(d, withTime = false) {
    if (!d || Number.isNaN(d.getTime())) return "";
    const datePart = `${d.getDate()}. ${d.getMonth() + 1}.`;
    if (!withTime) return datePart;
    const hh = String(d.getHours()).padStart(2, "0");
    const mm = String(d.getMinutes()).padStart(2, "0");
    return `${datePart} ${hh}:${mm}`;
  }

  _formatHolidaySubtitle(entityId, fallbackText, cs) {
    const st = this._hass?.states?.[entityId];
    if (!st) return fallbackText;
    const active = st.state === "on";
    const attrs = st.attributes || {};
    const scheduled = Boolean(attrs.holiday_scheduled);
    const startDt = attrs.holiday_start ? new Date(attrs.holiday_start) : null;
    const endDt = attrs.holiday_end ? new Date(attrs.holiday_end) : null;

    if (scheduled && startDt) {
      const sTxt = this._formatShortDate(startDt, false);
      const eTxt = endDt ? ` – ${this._formatShortDate(endDt, true)}` : "";
      return cs ? `Naplánováno: ${sTxt}${eTxt}` : `Scheduled: ${sTxt}${eTxt}`;
    }
    if (active && endDt) {
      return cs
        ? `Aktivní do ${this._formatShortDate(endDt, true)}`
        : `Active until ${this._formatShortDate(endDt, true)}`;
    }
    if (active) {
      return cs ? "Aktivní (bez časového konce)" : "Active (indefinite)";
    }
    return fallbackText;
  }

  _openHolidayCalendar(entityId, title) {
    const now = new Date();
    const todayStr = this._toLocalDateStr(now);
    const st = this._hass?.states?.[entityId];
    const attrs = st?.attributes || {};
    const curStart = attrs.holiday_start ? new Date(attrs.holiday_start) : null;
    const curEnd = attrs.holiday_end ? new Date(attrs.holiday_end) : null;

    let startDateStr = curStart ? this._toLocalDateStr(curStart) : todayStr;
    if (startDateStr < todayStr) startDateStr = todayStr;
    const endDateStr = curEnd ? this._toLocalDateStr(curEnd) : null;
    const endTime = curEnd
      ? `${String(curEnd.getHours()).padStart(2, "0")}:${String(curEnd.getMinutes()).padStart(2, "0")}`
      : "15:00";

    const anchor = this._parseDateStr(startDateStr);
    this._holidayPicker = {
      entityId,
      title,
      startDateStr,
      endDateStr,
      endTime,
      viewYear: anchor.getFullYear(),
      viewMonth: anchor.getMonth(),
    };
    this._renderBody();
  }

  _closeHolidayCalendar() {
    this._holidayPicker = null;
    this._renderBody();
    this._update();
  }

  _openBoostPicker() {
    const cs = isCzech(this._hass);
    const roomName =
      this._config.room_name || this._config.name || (cs ? "Místnost" : "Room");
    this._boostPicker = {
      title: `Boost: ${roomName}`,
      tempOffset: 2.0,
    };
    this._renderBody();
  }

  _closeBoostPicker() {
    this._boostPicker = null;
    this._renderBody();
    this._update();
  }

  _renderBoostPicker(body, cs) {
    const pk = this._boostPicker;
    if (!pk) return;
    const cfg = this._config;
    const valveEnt = cfg.virtual_valve_entity || cfg.virtual_entity;
    const vAttrs = valveEnt ? this._hass?.states?.[valveEnt]?.attributes || {} : {};
    const isActive = Boolean(vAttrs.boost_active);

    const wrap = document.createElement("div");
    wrap.className = "cal-wrap";

    const top = document.createElement("div");
    top.className = "cal-top";
    const backBtn = document.createElement("button");
    backBtn.type = "button";
    backBtn.className = "cal-back";
    backBtn.innerHTML = `<ha-icon icon="mdi:arrow-left" style="--mdc-icon-size:15px;"></ha-icon><span>${cs ? "Zpět" : "Back"}</span>`;
    backBtn.addEventListener("click", () => this._closeBoostPicker());
    const hint = document.createElement("span");
    hint.style.cssText = "font-size:12px;color:#9e9e9e;";
    hint.textContent = cs ? "Vyberte dobu rychlého ohřevu" : "Select quick heat duration";
    top.appendChild(backBtn);
    top.appendChild(hint);
    wrap.appendChild(top);

    const boostBanner = document.createElement("div");
    boostBanner.className = "scope-banner boost";
    const bbIcon = document.createElement("ha-icon");
    bbIcon.setAttribute("icon", "mdi:fire");
    const bbText = document.createElement("span");
    bbText.textContent = cs
      ? "Spustí kotel okamžitě i pro tuto jedinou místnost — obejde minimální počet místností (threshold) i noční tichý zámek a zvedne cíl nad Comfort."
      : "Starts heating immediately for this room alone — bypasses minimum active zones threshold and night silent lock, raising target above Comfort.";
    boostBanner.appendChild(bbIcon);
    boostBanner.appendChild(bbText);
    wrap.appendChild(boostBanner);

    // Optional temperature boost offset row (+1 / +2 / +3 °C)
    const offsetRow = document.createElement("div");
    offsetRow.className = "cal-time-row";
    const oLabel = document.createElement("span");
    oLabel.textContent = cs ? "Zvýšení cílové teploty:" : "Temperature boost:";
    const oCtrl = document.createElement("div");
    oCtrl.className = "cal-time-controls";
    for (const off of [1.0, 2.0, 3.0]) {
      const pill = document.createElement("button");
      pill.type = "button";
      const selected = Math.abs(pk.tempOffset - off) < 0.01;
      pill.className = `cal-time-pill${selected ? " active" : ""}`;
      if (selected) {
        pill.style.background = "rgba(255, 213, 79, 0.25)";
        pill.style.borderColor = "#ffd54f";
      }
      pill.textContent = `+${off} °C`;
      pill.addEventListener("click", () => {
        pk.tempOffset = off;
        this._renderBody();
      });
      oCtrl.appendChild(pill);
    }
    offsetRow.appendChild(oLabel);
    offsetRow.appendChild(oCtrl);
    wrap.appendChild(offsetRow);

    // 2x2 grid: 30 min, 1 hour, 2 hours, Manual (indefinite)
    const grid = document.createElement("div");
    grid.className = "grid-2";
    const options = [
      {
        title: cs ? "30 minut" : "30 minutes",
        sub: cs ? "Krátké přitopení" : "Short warm-up",
        icon: "mdi:timer-outline",
        duration_minutes: 30,
        indefinite: false,
      },
      {
        title: cs ? "1 hodina" : "1 hour",
        sub: cs ? "Standardní Boost" : "Standard Boost",
        icon: "mdi:clock-fast",
        duration_minutes: 60,
        indefinite: false,
      },
      {
        title: cs ? "2 hodiny" : "2 hours",
        sub: cs ? "Delší intenzivní ohřev" : "Extended warm-up",
        icon: "mdi:clock-outline",
        duration_minutes: 120,
        indefinite: false,
      },
      {
        title: cs ? "Ručně" : "Manual",
        sub: cs ? "Dokud nevypnu" : "Until turned off",
        icon: "mdi:infinity",
        duration_minutes: 60,
        indefinite: true,
      },
    ];

    for (const opt of options) {
      const tile = document.createElement("div");
      tile.className = "tile tile-row clickable boost-tile";
      const head = document.createElement("div");
      head.className = "tile-head";
      const badge = document.createElement("div");
      badge.className = "badge-circle yellow";
      const ic = document.createElement("ha-icon");
      ic.setAttribute("icon", opt.icon);
      badge.appendChild(ic);

      const meta = document.createElement("div");
      meta.className = "tile-meta";
      const t = document.createElement("div");
      t.className = "tile-title";
      t.textContent = opt.title;
      const sub = document.createElement("div");
      sub.className = "tile-sub";
      sub.textContent = `${opt.sub} (+${pk.tempOffset} °C)`;
      meta.appendChild(t);
      meta.appendChild(sub);
      head.appendChild(badge);
      head.appendChild(meta);

      tile.appendChild(head);
      tile.addEventListener("click", () => {
        toggleZoneBoost(this._hass, cfg, false, {
          forceStart: true,
          duration_minutes: opt.duration_minutes,
          temp_offset: pk.tempOffset,
          indefinite: opt.indefinite,
        });
        this._closeBoostPicker();
      });
      grid.appendChild(tile);
    }
    wrap.appendChild(grid);

    if (isActive) {
      const actions = document.createElement("div");
      actions.className = "cal-actions";
      const cancelBtn = document.createElement("button");
      cancelBtn.type = "button";
      cancelBtn.className = "cal-btn-cancel";
      cancelBtn.textContent = cs ? "Zrušit aktivní Boost" : "Cancel Active Boost";
      cancelBtn.addEventListener("click", () => {
        toggleZoneBoost(this._hass, cfg, true);
        this._closeBoostPicker();
      });
      actions.appendChild(cancelBtn);
      wrap.appendChild(actions);
    }

    body.appendChild(wrap);
  }

  async _openWeeklySchedule(scope, targetId, title) {
    const cs = isCzech(this._hass);
    this._schedulePicker = {
      scope: scope || "apartment",
      targetId: targetId || null,
      title: title || (cs ? "Týdenní rozvrh" : "Weekly Schedule"),
      loading: !this._layout,
    };
    this._renderBody();
    if (!this._layout && this._hass) {
      try {
        this._layout = await this._hass.callWS({
          type: "zonetherm/dashboard_config",
        });
      } catch (_err) {
        this._layout = { apartments: [], unassigned_rooms: [] };
      }
      if (this._schedulePicker) {
        this._schedulePicker.loading = false;
        this._renderBody();
      }
    }
  }

  _closeWeeklySchedule() {
    this._schedulePicker = null;
    this._renderBody();
    this._update();
  }

  _renderWeeklySchedulePicker(body, cs) {
    const pk = this._schedulePicker;
    if (!pk) return;
    if (pk.loading && !this._layout) {
      const loading = document.createElement("div");
      loading.className = "ws-summary";
      loading.textContent = cs ? "Načítání kalendáře…" : "Loading schedule…";
      body.appendChild(loading);
      return;
    }
    const container = document.createElement("div");
    body.appendChild(container);
    renderWeeklyScheduleEditor(container, {
      hass: this._hass,
      shadowRoot: this.shadowRoot,
      layout: this._layout || {},
      initialScope: pk.scope,
      initialTargetId: pk.targetId,
      onBack: () => this._closeWeeklySchedule(),
      onSaved: (nextLayout) => {
        this._layout = nextLayout;
      },
    });
  }

  async _openNotificationPicker() {
    const cs = isCzech(this._hass);
    if (!this._layout && this._hass) {
      this._notifPicker = {
        loading: true,
        testCategory: "live_heating",
        statusText: "",
        statusError: false,
        saving: false,
        draft: {
          enabled: true,
          scope: "house",
          dashboard_url: "/lovelace/0",
          house_rules: [],
          apartment_rules: {},
        },
      };
      this._renderBody();
      try {
        this._layout = await this._hass.callWS({
          type: "zonetherm/dashboard_config",
        });
      } catch (_err) {
        this._layout = {};
      }
    } else if (this._hass) {
      // Refresh targets list in background if already loaded, keeping live UI
      try {
        this._layout = await this._hass.callWS({
          type: "zonetherm/dashboard_config",
        });
      } catch (_err) {
        // Keep existing layout
      }
    }
    const rawSettings = this._layout?.notifications?.settings || {};
    this._notifPicker = {
      loading: false,
      testCategory: "live_heating",
      statusText: cs ? "" : "",
      statusError: false,
      saving: false,
      draft: {
        enabled: rawSettings.enabled !== false,
        scope: rawSettings.scope === "apartment" ? "apartment" : "house",
        dashboard_url: rawSettings.dashboard_url || "/lovelace/0",
        house_rules: JSON.parse(JSON.stringify(rawSettings.house_rules || [])),
        apartment_rules: JSON.parse(
          JSON.stringify(rawSettings.apartment_rules || {})
        ),
      },
    };
    this._renderBody();
  }

  _closeNotificationPicker() {
    this._notifPicker = null;
    this._renderBody();
    this._update();
  }

  _renderNotificationPicker(body, cs) {
    const pk = this._notifPicker;
    if (!pk) return;
    if (pk.loading) {
      const loading = document.createElement("div");
      loading.className = "ws-summary";
      loading.textContent = cs ? "Načítání příjemců…" : "Loading recipients…";
      body.appendChild(loading);
      return;
    }

    const targets = this._layout?.notifications?.targets || [];
    const apartments = this._layout?.apartments || this._apartments || [];
    const draft = pk.draft;

    const wrap = document.createElement("div");
    wrap.className = "nf-wrap";

    // Top row: Back + Save button
    const top = document.createElement("div");
    top.className = "nf-top";
    const backBtn = document.createElement("button");
    backBtn.type = "button";
    backBtn.className = "cal-back";
    backBtn.innerHTML = `<ha-icon icon="mdi:arrow-left" style="--mdc-icon-size:15px;"></ha-icon><span>${cs ? "Zpět" : "Back"}</span>`;
    backBtn.addEventListener("click", () => this._closeNotificationPicker());

    const masterBtn = document.createElement("button");
    masterBtn.type = "button";
    masterBtn.className = `ws-tab${draft.enabled ? " active" : ""}`;
    masterBtn.textContent = draft.enabled
      ? cs
        ? "Notifikace zapnuty"
        : "Notifications ON"
      : cs
        ? "Notifikace vypnuty"
        : "Notifications OFF";
    masterBtn.addEventListener("click", () => {
      draft.enabled = !draft.enabled;
      this._renderBody();
    });

    top.appendChild(backBtn);
    top.appendChild(masterBtn);
    wrap.appendChild(top);

    // Scope selector: Whole House vs Per Apartment
    const seg = document.createElement("div");
    seg.className = "nf-seg";
    for (const [val, lbl] of [
      ["house", cs ? "Celý dům" : "Whole House"],
      ["apartment", cs ? "Podle bytů" : "Per Apartment"],
    ]) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = `nf-seg-btn${draft.scope === val ? " active" : ""}`;
      b.textContent = lbl;
      b.addEventListener("click", () => {
        draft.scope = val;
        this._renderBody();
      });
      seg.appendChild(b);
    }
    wrap.appendChild(seg);

    // General box: Dashboard URL on click + Test type selector
    const genBox = document.createElement("div");
    genBox.className = "nf-box";
    const urlTitle = document.createElement("div");
    urlTitle.className = "nf-box-title";
    urlTitle.innerHTML = `<ha-icon icon="mdi:gesture-tap" style="--mdc-icon-size:16px;"></ha-icon><span>${cs ? "Po kliknutí na notifikaci otevřít" : "Open dashboard on tap"}</span>`;
    genBox.appendChild(urlTitle);

    const urlRow = document.createElement("div");
    urlRow.className = "nf-url-row";
    const urlInput = document.createElement("input");
    urlInput.type = "text";
    urlInput.className = "nf-input";
    urlInput.value = draft.dashboard_url || "/lovelace/0";
    urlInput.placeholder = "/lovelace/0";
    urlInput.addEventListener("input", (ev) => {
      draft.dashboard_url = ev.target.value;
    });
    const curPathBtn = document.createElement("button");
    curPathBtn.type = "button";
    curPathBtn.className = "nf-mini-btn";
    curPathBtn.textContent = cs ? "Použít aktuální" : "Use current";
    curPathBtn.addEventListener("click", () => {
      if (typeof window !== "undefined" && window.location?.pathname) {
        draft.dashboard_url = window.location.pathname;
        urlInput.value = draft.dashboard_url;
      }
    });
    urlRow.appendChild(urlInput);
    urlRow.appendChild(curPathBtn);
    genBox.appendChild(urlRow);

    const testTypeRow = document.createElement("div");
    testTypeRow.className = "nf-url-row";
    const testLbl = document.createElement("span");
    testLbl.style.cssText = "font-size:12px;color:#aaaaaa;";
    testLbl.textContent = cs ? "Typ testovací notifikace:" : "Test notification type:";
    const testSel = document.createElement("select");
    testSel.className = "select-box";
    testSel.style.cssText = "width:auto;flex:1;padding:6px 8px;font-size:12px;";
    for (const [k, l] of [
      ["live_heating", cs ? "Živé topení (s časovačem)" : "Live Heating (timer)"],
      ["warnings", cs ? "Varování a poruchy" : "Warnings bundle"],
      ["critical", cs ? "Kritická (Ochrana proti mrazu)" : "Critical (Anti-Freeze)"],
    ]) {
      const o = document.createElement("option");
      o.value = k;
      o.textContent = l;
      o.selected = pk.testCategory === k;
      testSel.appendChild(o);
    }
    testSel.addEventListener("change", (ev) => {
      pk.testCategory = ev.target.value;
    });
    testTypeRow.appendChild(testLbl);
    testTypeRow.appendChild(testSel);
    genBox.appendChild(testTypeRow);
    wrap.appendChild(genBox);

    // Helper for reading/updating rule inside house or apartment bucket
    const getRule = (scopeKey, targetId) => {
      const list =
        scopeKey === "house"
          ? draft.house_rules
          : draft.apartment_rules[scopeKey] || [];
      return (
        list.find((r) => r.target_id === targetId) || {
          target_id: targetId,
          live_heating: false,
          warnings: false,
          critical: false,
        }
      );
    };
    const toggleRuleCat = (scopeKey, targetId, cat) => {
      const list =
        scopeKey === "house"
          ? draft.house_rules
          : (draft.apartment_rules[scopeKey] =
              draft.apartment_rules[scopeKey] || []);
      let entry = list.find((r) => r.target_id === targetId);
      if (!entry) {
        entry = {
          target_id: targetId,
          live_heating: false,
          warnings: false,
          critical: false,
        };
        list.push(entry);
      }
      entry[cat] = !entry[cat];
      this._renderBody();
    };

    const renderGroupBox = (scopeKey, titleText, iconName) => {
      const box = document.createElement("div");
      box.className = "nf-box";
      const head = document.createElement("div");
      head.className = "nf-box-title";
      head.innerHTML = `<ha-icon icon="${iconName}" style="--mdc-icon-size:16px;"></ha-icon><span>${escapeHtml(titleText)}</span>`;
      box.appendChild(head);

      if (targets.length === 0) {
        const empty = document.createElement("div");
        empty.className = "ws-summary";
        empty.textContent = cs
          ? "Nenalezeny žádné osoby ani mobilní aplikace (notify.mobile_app_*)."
          : "No Home Assistant persons or mobile apps (notify.mobile_app_*) found.";
        box.appendChild(empty);
        return box;
      }

      for (const tgt of targets) {
        const rule = getRule(scopeKey, tgt.id);
        const card = document.createElement("div");
        card.className = "nf-person-card";

        const pHead = document.createElement("div");
        pHead.className = "nf-person-head";

        const info = document.createElement("div");
        const nm = document.createElement("div");
        nm.className = "nf-person-name";
        nm.textContent = tgt.name;
        info.appendChild(nm);

        const devRow = document.createElement("div");
        devRow.className = "nf-dev-row";
        if (tgt.devices && tgt.devices.length > 0) {
          for (const d of tgt.devices) {
            const chip = document.createElement("span");
            chip.className = "nf-dev-chip";
            const platIcon =
              d.platform === "ios"
                ? "mdi:apple"
                : d.platform === "android"
                  ? "mdi:android"
                  : "mdi:cellphone";
            chip.innerHTML = `<ha-icon icon="${platIcon}" style="--mdc-icon-size:12px;"></ha-icon><span>${escapeHtml(d.name)}</span>`;
            devRow.appendChild(chip);
          }
        } else {
          const warnChip = document.createElement("span");
          warnChip.className = "nf-dev-chip warn";
          warnChip.textContent = cs
            ? "Bez spárovaného mobile_app telefonu v HA"
            : "No paired mobile_app device in HA";
          devRow.appendChild(warnChip);
        }
        info.appendChild(devRow);
        pHead.appendChild(info);

        const testBtn = document.createElement("button");
        testBtn.type = "button";
        testBtn.className = "nf-mini-btn";
        testBtn.textContent = cs ? "Test" : "Test";
        testBtn.disabled = !tgt.devices || tgt.devices.length === 0;
        testBtn.addEventListener("click", async () => {
          pk.statusError = false;
          pk.statusText = cs ? "Odesílám test…" : "Sending test…";
          this._renderBody();
          try {
            const res = await this._hass.callWS({
              type: "zonetherm/test_notification",
              target_id: tgt.id,
              category: pk.testCategory,
              dashboard_url: draft.dashboard_url,
            });
            const cnt = (res?.sent_to || []).length;
            pk.statusText = cs
              ? `Test odeslán pro ${tgt.name} (${cnt} zařízení)`
              : `Test sent to ${tgt.name} (${cnt} device(s))`;
          } catch (err) {
            pk.statusError = true;
            pk.statusText =
              err?.message || (cs ? "Chyba testu" : "Test failed");
          }
          this._renderBody();
        });
        pHead.appendChild(testBtn);
        card.appendChild(pHead);

        const cats = document.createElement("div");
        cats.className = "nf-cat-row";
        for (const [catKey, cssCls, ic, lbl] of [
          [
            "live_heating",
            "live",
            "mdi:fire",
            cs ? "Živé topení" : "Live Heating",
          ],
          [
            "warnings",
            "warn",
            "mdi:alert-outline",
            cs ? "Varování" : "Warnings",
          ],
          [
            "critical",
            "crit",
            "mdi:snowflake-alert",
            cs ? "Kritické" : "Critical",
          ],
        ]) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = `nf-cat-btn ${cssCls}${rule[catKey] ? " active" : ""}`;
          btn.innerHTML = `<ha-icon icon="${ic}"></ha-icon><span>${lbl}</span>`;
          btn.addEventListener("click", () =>
            toggleRuleCat(scopeKey, tgt.id, catKey)
          );
          cats.appendChild(btn);
        }
        card.appendChild(cats);
        box.appendChild(card);
      }
      return box;
    };

    if (draft.scope === "apartment") {
      if (apartments.length === 0) {
        const emptyApt = document.createElement("div");
        emptyApt.className = "ws-summary";
        emptyApt.textContent = cs
          ? "Nejsou založeny žádné byty – přepněte na Celý dům nebo nejprve založte byty."
          : "No apartments configured – switch to Whole House or add apartments first.";
        wrap.appendChild(emptyApt);
      } else {
        for (const apt of apartments) {
          wrap.appendChild(
            renderGroupBox(
              apt.apartment_id,
              `${cs ? "Byt" : "Apartment"}: ${apt.name}`,
              apt.icon || "mdi:home-group"
            )
          );
        }
      }
    } else {
      wrap.appendChild(
        renderGroupBox(
          "house",
          cs ? "Příjemci (Celý dům)" : "Recipients (Whole House)",
          "mdi:home"
        )
      );
    }

    // Footer status + Save button
    const footer = document.createElement("div");
    footer.className = "ws-footer";
    const statusEl = document.createElement("span");
    statusEl.className = `ws-status${pk.statusError ? " err" : ""}`;
    statusEl.textContent = pk.statusText || "";

    const saveBtn = document.createElement("button");
    saveBtn.type = "button";
    saveBtn.className = "ws-save-btn";
    saveBtn.disabled = pk.saving;
    saveBtn.textContent = pk.saving
      ? cs
        ? "Ukládám…"
        : "Saving…"
      : cs
        ? "Uložit notifikace"
        : "Save Notifications";
    saveBtn.addEventListener("click", async () => {
      pk.saving = true;
      pk.statusError = false;
      pk.statusText = "";
      this._renderBody();
      try {
        const resp = await this._hass.callWS({
          type: "zonetherm/set_notification_settings",
          settings: draft,
        });
        if (resp?.layout) {
          this._layout = resp.layout;
        }
        pk.saving = false;
        pk.statusText = cs ? "Nastavení uloženo" : "Notification settings saved";
      } catch (err) {
        pk.saving = false;
        pk.statusError = true;
        pk.statusText =
          err?.message || (cs ? "Chyba ukládání" : "Save error");
      }
      this._renderBody();
    });

    footer.appendChild(statusEl);
    footer.appendChild(saveBtn);
    wrap.appendChild(footer);

    body.appendChild(wrap);
  }

  _renderHolidayCalendar(body, cs) {
    const pk = this._holidayPicker;
    if (!pk) return;
    const now = new Date();
    const todayStr = this._toLocalDateStr(now);

    const wrap = document.createElement("div");
    wrap.className = "cal-wrap";

    // Top row with back button + hint
    const top = document.createElement("div");
    top.className = "cal-top";
    const backBtn = document.createElement("button");
    backBtn.type = "button";
    backBtn.className = "cal-back";
    backBtn.innerHTML = `<ha-icon icon="mdi:arrow-left" style="--mdc-icon-size:15px;"></ha-icon><span>${cs ? "Zpět" : "Back"}</span>`;
    backBtn.addEventListener("click", () => this._closeHolidayCalendar());
    const hint = document.createElement("span");
    hint.style.cssText = "font-size:12px;color:#9e9e9e;";
    hint.textContent = cs
      ? "Klikněte v kalendáři Od a Do"
      : "Pick Start and End dates";
    top.appendChild(backBtn);
    top.appendChild(hint);
    wrap.appendChild(top);

    // Quick range chips
    const presets = document.createElement("div");
    presets.className = "cal-presets";
    const addDaysStr = (days) => {
      const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + days);
      return this._toLocalDateStr(d);
    };
    const quickRanges = [
      { label: cs ? "Dnes" : "Today", s: todayStr, e: todayStr, t: "23:59" },
      { label: cs ? "3 dny" : "3 days", s: todayStr, e: addDaysStr(3), t: "15:00" },
      { label: cs ? "Týden" : "1 week", s: todayStr, e: addDaysStr(7), t: "15:00" },
    ];
    for (const q of quickRanges) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cal-preset-btn";
      btn.textContent = q.label;
      btn.addEventListener("click", () => {
        pk.startDateStr = q.s;
        pk.endDateStr = q.e;
        pk.endTime = q.t;
        const a = this._parseDateStr(q.s);
        pk.viewYear = a.getFullYear();
        pk.viewMonth = a.getMonth();
        this._renderBody();
      });
      presets.appendChild(btn);
    }
    const indefBtn = document.createElement("button");
    indefBtn.type = "button";
    indefBtn.className = "cal-preset-btn";
    indefBtn.textContent = cs ? "Natrvalo (bez konce)" : "Indefinite";
    indefBtn.addEventListener("click", () => {
      this._hass?.callService("zonetherm", "set_holiday", {
        entity_id: pk.entityId,
        indefinite: true,
      });
      this._closeHolidayCalendar();
    });
    presets.appendChild(indefBtn);
    wrap.appendChild(presets);

    // Calendar card
    const calCard = document.createElement("div");
    calCard.className = "cal-card";

    const nav = document.createElement("div");
    nav.className = "cal-nav";
    const prevBtn = document.createElement("button");
    prevBtn.type = "button";
    prevBtn.className = "cal-nav-btn";
    prevBtn.textContent = "‹";
    prevBtn.addEventListener("click", () => {
      pk.viewMonth -= 1;
      if (pk.viewMonth < 0) {
        pk.viewMonth = 11;
        pk.viewYear -= 1;
      }
      this._renderBody();
    });

    const monthLbl = document.createElement("div");
    monthLbl.className = "cal-month-lbl";
    const monthDate = new Date(pk.viewYear, pk.viewMonth, 1);
    monthLbl.textContent = monthDate.toLocaleDateString(
      cs ? "cs-CZ" : "en-US",
      { month: "long", year: "numeric" }
    );

    const nextBtn = document.createElement("button");
    nextBtn.type = "button";
    nextBtn.className = "cal-nav-btn";
    nextBtn.textContent = "›";
    nextBtn.addEventListener("click", () => {
      pk.viewMonth += 1;
      if (pk.viewMonth > 11) {
        pk.viewMonth = 0;
        pk.viewYear += 1;
      }
      this._renderBody();
    });
    nav.appendChild(prevBtn);
    nav.appendChild(monthLbl);
    nav.appendChild(nextBtn);
    calCard.appendChild(nav);

    const grid = document.createElement("div");
    grid.className = "cal-grid";
    const dows = cs
      ? ["Po", "Út", "St", "Čt", "Pá", "So", "Ne"]
      : ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];
    for (const dow of dows) {
      const el = document.createElement("div");
      el.className = "cal-dow";
      el.textContent = dow;
      grid.appendChild(el);
    }

    const firstWeekday = (new Date(pk.viewYear, pk.viewMonth, 1).getDay() + 6) % 7;
    const daysInMonth = new Date(pk.viewYear, pk.viewMonth + 1, 0).getDate();
    for (let i = 0; i < firstWeekday; i += 1) {
      grid.appendChild(document.createElement("div"));
    }

    const effEnd = pk.endDateStr || pk.startDateStr;
    for (let day = 1; day <= daysInMonth; day += 1) {
      const ds = `${pk.viewYear}-${String(pk.viewMonth + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "cal-day";
      btn.textContent = String(day);
      if (ds < todayStr) {
        btn.disabled = true;
      } else {
        if (ds === todayStr) btn.classList.add("today");
        if (pk.startDateStr) {
          const isEndpoint = ds === pk.startDateStr || ds === effEnd;
          if (isEndpoint) btn.classList.add("endpoint");
          else if (effEnd && ds > pk.startDateStr && ds < effEnd) {
            btn.classList.add("in-range");
          }
        }
        btn.addEventListener("click", () => {
          if (!pk.startDateStr || pk.endDateStr !== null) {
            pk.startDateStr = ds;
            pk.endDateStr = null;
          } else if (ds < pk.startDateStr) {
            pk.endDateStr = pk.startDateStr;
            pk.startDateStr = ds;
          } else {
            pk.endDateStr = ds;
          }
          if ((pk.endDateStr || pk.startDateStr) === todayStr && now.getHours() >= 15) {
            pk.endTime = "23:59";
          }
          this._renderBody();
        });
      }
      grid.appendChild(btn);
    }
    calCard.appendChild(grid);
    wrap.appendChild(calCard);

    // Return time selector
    const timeRow = document.createElement("div");
    timeRow.className = "cal-time-row";
    const tLabel = document.createElement("span");
    tLabel.textContent = cs ? "Konec v den návratu:" : "End time on return date:";
    const tCtrl = document.createElement("div");
    tCtrl.className = "cal-time-controls";
    for (const presetTime of ["08:00", "15:00", "20:00", "23:59"]) {
      const pill = document.createElement("button");
      pill.type = "button";
      pill.className = `cal-time-pill${pk.endTime === presetTime ? " active" : ""}`;
      pill.textContent = presetTime;
      pill.addEventListener("click", () => {
        pk.endTime = presetTime;
        this._renderBody();
      });
      tCtrl.appendChild(pill);
    }
    const tInput = document.createElement("input");
    tInput.type = "time";
    tInput.className = "cal-time-input";
    tInput.value = pk.endTime;
    tInput.addEventListener("change", (ev) => {
      pk.endTime = ev.target.value || "15:00";
      this._renderBody();
    });
    tCtrl.appendChild(tInput);
    timeRow.appendChild(tLabel);
    timeRow.appendChild(tCtrl);
    wrap.appendChild(timeRow);

    // Summary line
    const summary = document.createElement("div");
    summary.className = "cal-summary";
    if (pk.startDateStr) {
      const sDate = this._parseDateStr(pk.startDateStr);
      const eDateStr = pk.endDateStr || pk.startDateStr;
      const eDate = this._parseDateStr(eDateStr);
      const [eh, em] = (pk.endTime || "15:00").split(":").map(Number);
      eDate.setHours(Number.isFinite(eh) ? eh : 15, Number.isFinite(em) ? em : 0, 0, 0);
      const startLabel =
        pk.startDateStr === todayStr
          ? cs
            ? `${this._formatShortDate(sDate, false)} (ihned)`
            : `${this._formatShortDate(sDate, false)} (now)`
          : `${this._formatShortDate(sDate, false)} 00:00`;
      const endLabel = this._formatShortDate(eDate, true);
      const daySpan = Math.max(
        1,
        Math.round((this._parseDateStr(eDateStr) - sDate) / (24 * 3600 * 1000)) +
          (pk.endDateStr && pk.endDateStr !== pk.startDateStr ? 0 : 1)
      );
      summary.textContent = cs
        ? `Od ${startLabel} → do ${endLabel} (${daySpan} ${daySpan === 1 ? "den" : daySpan <= 4 ? "dny" : "dnů"})`
        : `From ${startLabel} → to ${endLabel} (${daySpan}d)`;
    } else {
      summary.textContent = cs ? "Vyberte datum v kalendáři." : "Select dates in the calendar.";
    }
    wrap.appendChild(summary);

    // Footer action buttons
    const actions = document.createElement("div");
    actions.className = "cal-actions";
    const curState = this._hass?.states?.[pk.entityId];
    const hasExisting =
      curState?.state === "on" || Boolean(curState?.attributes?.holiday_scheduled);
    if (hasExisting) {
      const clearBtn = document.createElement("button");
      clearBtn.type = "button";
      clearBtn.className = "cal-btn-cancel";
      clearBtn.textContent = cs ? "Zrušit dovolenou" : "Clear Holiday";
      clearBtn.addEventListener("click", () => {
        this._hass?.callService("zonetherm", "set_holiday", {
          entity_id: pk.entityId,
          clear: true,
        });
        this._closeHolidayCalendar();
      });
      actions.appendChild(clearBtn);
    }

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "cal-btn-cancel";
    cancelBtn.textContent = cs ? "Zavřít" : "Cancel";
    cancelBtn.addEventListener("click", () => this._closeHolidayCalendar());
    actions.appendChild(cancelBtn);

    const confirmBtn = document.createElement("button");
    confirmBtn.type = "button";
    confirmBtn.className = "cal-btn-confirm";
    confirmBtn.disabled = !pk.startDateStr;
    confirmBtn.textContent = cs ? "Potvrdit dovolenou" : "Set Holiday";
    confirmBtn.addEventListener("click", () => {
      if (!pk.startDateStr) return;
      const eStr = pk.endDateStr || pk.startDateStr;
      const startDt =
        pk.startDateStr === todayStr
          ? new Date()
          : this._parseDateStr(pk.startDateStr);
      const endDt = this._parseDateStr(eStr);
      const [eh, em] = (pk.endTime || "15:00").split(":").map(Number);
      endDt.setHours(Number.isFinite(eh) ? eh : 15, Number.isFinite(em) ? em : 0, 0, 0);
      if (endDt <= startDt) {
        endDt.setHours(23, 59, 59, 0);
      }
      this._hass?.callService("zonetherm", "set_holiday", {
        entity_id: pk.entityId,
        start: startDt.toISOString(),
        end: endDt.toISOString(),
      });
      this._closeHolidayCalendar();
    });
    actions.appendChild(confirmBtn);
    wrap.appendChild(actions);

    body.appendChild(wrap);
  }

  _makeStepperTile(title, iconName, colorClass, entityId, step, unit = "", tileClass = "") {
    const tile = document.createElement("div");
    tile.className = tileClass ? `tile ${tileClass}` : "tile";
    tile.dataset.stepperEntity = entityId || "";

    const head = document.createElement("div");
    head.className = "tile-head";

    const badge = document.createElement("div");
    badge.className = `badge-circle ${colorClass}`;
    const icon = document.createElement("ha-icon");
    icon.setAttribute("icon", iconName);
    badge.appendChild(icon);

    const meta = document.createElement("div");
    meta.className = "tile-meta";
    const tEl = document.createElement("div");
    tEl.className = "tile-title";
    tEl.textContent = title;
    const sEl = document.createElement("div");
    sEl.className = "tile-sub";
    sEl.dataset.subFor = entityId || "";
    const lockEl = document.createElement("span");
    lockEl.className = "tile-lock-badge";
    lockEl.dataset.lockFor = entityId || "";
    lockEl.innerHTML = `<ha-icon icon="mdi:lock-outline"></ha-icon><span data-lock-text></span>`;
    meta.appendChild(tEl);
    meta.appendChild(sEl);
    meta.appendChild(lockEl);

    head.appendChild(badge);
    head.appendChild(meta);

    const stepper = document.createElement("div");
    stepper.className = "stepper";

    const minus = document.createElement("button");
    minus.type = "button";
    minus.className = "step-btn";
    minus.textContent = "−";
    minus.addEventListener("click", () =>
      callNumberStep(this._hass, entityId, -1, step)
    );

    const val = document.createElement("span");
    val.className = "step-val";
    val.dataset.valFor = entityId || "";
    val.dataset.unit = unit;

    const plus = document.createElement("button");
    plus.type = "button";
    plus.className = "step-btn";
    plus.textContent = "+";
    plus.addEventListener("click", () =>
      callNumberStep(this._hass, entityId, 1, step)
    );

    stepper.appendChild(minus);
    stepper.appendChild(val);
    stepper.appendChild(plus);

    tile.appendChild(head);
    tile.appendChild(stepper);
    return tile;
  }

  _buildHeaderPopupBody(body, cs) {
    const cfg = this._config;
    const dryAttrs =
      this._hass?.states?.[cfg.dry_run_entity || DEFAULT_DRY_RUN_ENTITY]
        ?.attributes || {};
    const seasonEnt = cfg.season_entity || dryAttrs.season_entity;
    const boilerEnt = cfg.boiler_entity || dryAttrs.boiler_entity;
    const dryRunEnt = cfg.dry_run_entity || DEFAULT_DRY_RUN_ENTITY;
    const thresholdEnt = cfg.rooms_threshold_entity || DEFAULT_THRESHOLD_ENTITY;
    const deltaOnEnt = cfg.delta_on_entity || DEFAULT_DELTA_ON_ENTITY;
    const deltaOffEnt = cfg.delta_off_entity || DEFAULT_DELTA_OFF_ENTITY;

    // Live boiler unavailable banner (shown whenever boiler entity is offline/unavailable)
    const buTile = document.createElement("div");
    buTile.className = "tile tile-row";
    buTile.dataset.boilerUnavailTile = boilerEnt || "";
    buTile.style.cssText =
      "display:none;border-color:#ff5252;background:rgba(255,82,82,0.08);";
    const buHead = document.createElement("div");
    buHead.className = "tile-head";
    const buBadge = document.createElement("div");
    buBadge.className = "badge-circle red";
    const buIc = document.createElement("ha-icon");
    buIc.setAttribute("icon", "mdi:fire-off");
    buBadge.appendChild(buIc);
    const buMeta = document.createElement("div");
    buMeta.className = "tile-meta";
    const buTitle = document.createElement("div");
    buTitle.className = "tile-title";
    buTitle.textContent = cs ? "Kotel nedostupný" : "Boiler Unavailable";
    const buSub = document.createElement("div");
    buSub.className = "tile-sub";
    buSub.textContent = cs
      ? `Entita kotle (${boilerEnt || "?"}) neodpovídá`
      : `Boiler entity (${boilerEnt || "?"}) is offline`;
    buMeta.appendChild(buTitle);
    buMeta.appendChild(buSub);
    buHead.appendChild(buBadge);
    buHead.appendChild(buMeta);
    buTile.appendChild(buHead);
    body.appendChild(buTile);

    // Row 1: Season + Weekly Schedule
    {
      const topGrid = document.createElement("div");
      topGrid.className = "grid-2";

      if (seasonEnt) {
        const sTile = document.createElement("div");
        sTile.className = "tile clickable";
        sTile.dataset.toggleEntity = seasonEnt;
        sTile.addEventListener("click", () =>
          callEntityToggle(this._hass, seasonEnt)
        );
        const head = document.createElement("div");
        head.className = "tile-head";
        const badge = document.createElement("div");
        badge.className = "badge-circle blue";
        badge.dataset.seasonBadge = "1";
        const ic = document.createElement("ha-icon");
        ic.setAttribute("icon", "mdi:snowflake");
        badge.appendChild(ic);
        const meta = document.createElement("div");
        meta.className = "tile-meta";
        const t = document.createElement("div");
        t.className = "tile-title";
        t.textContent = cs ? "Topná sezóna" : "Heating Season";
        const sub = document.createElement("div");
        sub.className = "tile-sub";
        sub.dataset.stateLabel = seasonEnt;
        meta.appendChild(t);
        meta.appendChild(sub);
        head.appendChild(badge);
        head.appendChild(meta);
        sTile.appendChild(head);
        topGrid.appendChild(sTile);
      }

      const wsTile = document.createElement("div");
      wsTile.className = "tile clickable";
      const head = document.createElement("div");
      head.className = "tile-head";
      const badge = document.createElement("div");
      badge.className = "badge-circle amber";
      const ic = document.createElement("ha-icon");
      ic.setAttribute("icon", "mdi:calendar-clock");
      badge.appendChild(ic);
      const meta = document.createElement("div");
      meta.className = "tile-meta";
      const t = document.createElement("div");
      t.className = "tile-title";
      t.textContent = cs ? "Týdenní kalendář" : "Weekly Calendar";
      const sub = document.createElement("div");
      sub.className = "tile-sub";
      sub.textContent = cs
        ? "Byty / místnosti • upravit Comfort / Eco"
        : "Apartments / rooms • edit Comfort / Eco";
      meta.appendChild(t);
      meta.appendChild(sub);
      head.appendChild(badge);
      head.appendChild(meta);
      wsTile.appendChild(head);
      wsTile.addEventListener("click", () =>
        this._openWeeklySchedule(
          "apartment",
          null,
          cs ? "Týdenní rozvrh topení" : "Weekly Heating Schedule"
        )
      );
      topGrid.appendChild(wsTile);
      body.appendChild(topGrid);
    }

    // Row 2: Apartment holidays
    if (this._apartments && this._apartments.length > 0) {
      const aptGrid = document.createElement("div");
      aptGrid.className = "grid-2";
      for (const apt of this._apartments) {
        const title = cs
          ? `Dovolená (${apt.name})`
          : `Holiday (${apt.name})`;
        aptGrid.appendChild(
          this._makeHolidaySwitchTile(
            title,
            cs ? "Vypnuto • klepnutím vyberete" : "Off • tap to schedule",
            apt.holiday_entity
          )
        );
      }
      body.appendChild(aptGrid);
    }

    // Row 2b: Mobile Notifications menu tile
    const nfTile = document.createElement("div");
    nfTile.className = "tile tile-row clickable";
    const nfHead = document.createElement("div");
    nfHead.className = "tile-head";
    const nfBadge = document.createElement("div");
    nfBadge.className = "badge-circle purple";
    const nfIcon = document.createElement("ha-icon");
    nfIcon.setAttribute("icon", "mdi:bell-ring");
    nfBadge.appendChild(nfIcon);
    const nfMeta = document.createElement("div");
    nfMeta.className = "tile-meta";
    const nfTitle = document.createElement("div");
    nfTitle.className = "tile-title";
    nfTitle.textContent = cs ? "Mobilní notifikace" : "Mobile Notifications";
    const nfSub = document.createElement("div");
    nfSub.className = "tile-sub";
    const nfSettings = this._layout?.notifications?.settings;
    if (nfSettings) {
      if (!nfSettings.enabled) {
        nfSub.textContent = cs
          ? "Vypnuto • klepnutím nastavíte"
          : "Disabled • tap to configure";
      } else if (nfSettings.scope === "apartment") {
        const aptCount = Object.values(nfSettings.apartment_rules || {}).filter(
          (lst) =>
            (lst || []).some(
              (r) => r.live_heating || r.warnings || r.critical
            )
        ).length;
        nfSub.textContent = cs
          ? `Režim: Podle bytů (${aptCount} aktivních) • klepnutím upravíte`
          : `Scope: Per Apartment (${aptCount} active) • tap to configure`;
      } else {
        const recCount = (nfSettings.house_rules || []).filter(
          (r) => r.live_heating || r.warnings || r.critical
        ).length;
        nfSub.textContent = cs
          ? `Režim: Celý dům (${recCount} příjemců) • klepnutím upravíte`
          : `Scope: Whole House (${recCount} recipients) • tap to configure`;
      }
    } else {
      nfSub.textContent = cs
        ? "iPhone a Android (živé topení, varování, mráz) • klepnutím nastavíte"
        : "iPhone & Android (live heating, warnings, freeze) • tap to configure";
    }
    nfMeta.appendChild(nfTitle);
    nfMeta.appendChild(nfSub);
    nfHead.appendChild(nfBadge);
    nfHead.appendChild(nfMeta);
    nfTile.appendChild(nfHead);
    nfTile.addEventListener("click", () => this._openNotificationPicker());
    body.appendChild(nfTile);

    // Row 3: Min rooms threshold
    const threshTile = this._makeStepperTile(
      cs ? "Min. počet místností pro spuštění" : "Min. Active Zones",
      "mdi:home-thermometer",
      "amber",
      thresholdEnt,
      1,
      cs ? " zón" : " Rooms"
    );
    threshTile.classList.add("tile-row");
    body.appendChild(threshTile);

    // Row 4: Delta ON / Delta OFF
    const deltaGrid = document.createElement("div");
    deltaGrid.className = "grid-2";
    deltaGrid.appendChild(
      this._makeStepperTile(
        cs ? "Delta ZAP (°C)" : "Delta ON (°C)",
        "mdi:thermometer-plus",
        "red",
        deltaOnEnt,
        0.1,
        " °C"
      )
    );
    deltaGrid.appendChild(
      this._makeStepperTile(
        cs ? "Delta VYP (°C)" : "Delta OFF (°C)",
        "mdi:thermometer-minus",
        "teal",
        deltaOffEnt,
        0.1,
        " °C"
      )
    );
    body.appendChild(deltaGrid);

    // Row 5: Simulation & Boiler relay
    const secCard = document.createElement("div");
    secCard.className = "section-card";
    const secTitle = document.createElement("div");
    secTitle.className = "section-card-title";
    secTitle.textContent = cs ? "Stav kotle a simulace" : "Boiler & Simulation";
    secCard.appendChild(secTitle);

    const makeSwitchRow = (label, iconName, entityId) => {
      const row = document.createElement("div");
      row.className = "switch-row";
      const left = document.createElement("div");
      left.className = "switch-left";
      const ic = document.createElement("ha-icon");
      ic.setAttribute("icon", iconName);
      ic.dataset.switchIcon = entityId;
      const lbl = document.createElement("span");
      lbl.textContent = label;
      lbl.style.fontSize = "14px";
      left.appendChild(ic);
      left.appendChild(lbl);

      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "ha-toggle";
      toggleBtn.dataset.switchBtn = entityId;
      toggleBtn.addEventListener("click", () =>
        callEntityToggle(this._hass, entityId)
      );

      row.appendChild(left);
      row.appendChild(toggleBtn);
      return row;
    };

    if (dryRunEnt) {
      secCard.appendChild(
        makeSwitchRow(
          cs ? "Režim simulace (Dry Run)" : "Simulation Mode (Dry Run)",
          "mdi:test-tube",
          dryRunEnt
        )
      );

      const simTimeRow = document.createElement("div");
      simTimeRow.className = "switch-row";
      simTimeRow.dataset.simTimeRow = dryRunEnt;
      simTimeRow.style.display = "none";

      const left = document.createElement("div");
      left.className = "switch-left";
      const ic = document.createElement("ha-icon");
      ic.setAttribute("icon", "mdi:clock-outline");
      const lbl = document.createElement("span");
      lbl.textContent = cs ? "Simulovaný čas" : "Simulated Time";
      lbl.style.fontSize = "14px";
      left.appendChild(ic);
      left.appendChild(lbl);

      const segWrap = document.createElement("div");
      segWrap.style.cssText =
        "display:flex;gap:4px;background:#2b2b2b;padding:3px;border-radius:10px;";

      const modes = [
        { mode: "auto", label: cs ? "Auto" : "Auto" },
        { mode: "day", label: cs ? "Den 12h" : "Day 12h" },
        { mode: "night", label: cs ? "Noc 21h" : "Night 21h" },
      ];
      for (const item of modes) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = item.label;
        b.dataset.simTimeBtn = item.mode;
        b.style.cssText =
          "border:none;border-radius:8px;padding:5px 10px;font-size:12px;font-weight:600;cursor:pointer;background:transparent;color:#bbb;";
        b.addEventListener("click", () => {
          this._hass?.callService("zonetherm", "set_simulated_time", {
            mode: item.mode,
          });
        });
        segWrap.appendChild(b);
      }

      simTimeRow.appendChild(left);
      simTimeRow.appendChild(segWrap);
      secCard.appendChild(simTimeRow);
    }
    if (boilerEnt) {
      secCard.appendChild(
        makeSwitchRow(
          cs ? "Spínač kotle" : "Boiler / Heating Switch",
          "mdi:fire",
          boilerEnt
        )
      );
    }
    body.appendChild(secCard);
  }

  _makePopupSection(iconName, titleText) {
    const sec = document.createElement("div");
    sec.className = "popup-section";
    const head = document.createElement("div");
    head.className = "popup-section-head";
    const ic = document.createElement("ha-icon");
    ic.setAttribute("icon", iconName);
    const lbl = document.createElement("span");
    lbl.textContent = titleText;
    head.appendChild(ic);
    head.appendChild(lbl);
    sec.appendChild(head);
    return sec;
  }

  _buildTargetTiles(cfg, cs) {
    const tempGrid = document.createElement("div");
    tempGrid.className = "grid-2";

    if (cfg.comfort_entity) {
      tempGrid.appendChild(
        this._makeStepperTile(
          "Comfort",
          "mdi:fire",
          "amber",
          cfg.comfort_entity,
          0.5,
          " °C",
          "tile-comfort"
        )
      );
    } else {
      const fixedC = document.createElement("div");
      fixedC.className = "tile tile-comfort";
      fixedC.innerHTML = `<div class="tile-head"><div class="badge-circle amber"><ha-icon icon="mdi:fire"></ha-icon></div><div class="tile-meta"><div class="tile-title">Comfort</div><div class="tile-sub">${formatTemp(Number(cfg.comfort_target ?? 21), this._hass)} °C (${cs ? "pevná" : "fixed"})</div></div></div>`;
      tempGrid.appendChild(fixedC);
    }

    if (cfg.eco_entity) {
      tempGrid.appendChild(
        this._makeStepperTile(
          "Eco",
          "mdi:leaf",
          "green",
          cfg.eco_entity,
          0.5,
          " °C",
          "tile-eco"
        )
      );
    } else {
      const fixedE = document.createElement("div");
      fixedE.className = "tile tile-eco";
      fixedE.innerHTML = `<div class="tile-head"><div class="badge-circle green"><ha-icon icon="mdi:leaf"></ha-icon></div><div class="tile-meta"><div class="tile-title">Eco</div><div class="tile-sub">${formatTemp(Number(cfg.eco_target ?? 18), this._hass)} °C (${cs ? "pevná" : "fixed"})</div></div></div>`;
      tempGrid.appendChild(fixedE);
    }
    return tempGrid;
  }

  _makeHolidaySwitchTile(titleText, subText, entityId) {
    const cs = isCzech(this._hass);
    const holTile = document.createElement("div");
    holTile.className = "tile tile-row clickable holiday-tile";
    holTile.dataset.holidayTile = entityId;
    const head = document.createElement("div");
    head.className = "tile-head";
    const badge = document.createElement("div");
    badge.className = "badge-circle purple";
    badge.dataset.holidayBadge = entityId;
    const ic = document.createElement("ha-icon");
    ic.setAttribute("icon", "mdi:airplane");
    badge.appendChild(ic);

    const meta = document.createElement("div");
    meta.className = "tile-meta";
    const t = document.createElement("div");
    t.className = "tile-title";
    t.textContent = titleText;
    const sub = document.createElement("div");
    sub.className = "tile-sub";
    sub.dataset.holidaySub = entityId;
    sub.dataset.holidayFallback = subText;
    sub.textContent = subText;
    meta.appendChild(t);
    meta.appendChild(sub);
    head.appendChild(badge);
    head.appendChild(meta);

    const clearBtn = document.createElement("button");
    clearBtn.type = "button";
    clearBtn.className = "tile-clear-btn";
    clearBtn.dataset.holidayClear = entityId;
    clearBtn.textContent = cs ? "Vypnout" : "Off";
    clearBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      this._hass?.callService("zonetherm", "set_holiday", {
        entity_id: entityId,
        clear: true,
      });
    });
    holTile.addEventListener("click", () =>
      this._openHolidayCalendar(entityId, titleText)
    );
    holTile.appendChild(head);
    holTile.appendChild(clearBtn);
    return holTile;
  }

  _buildRoomPopupBody(body, cs) {
    const cfg = this._config;
    const scope = inferRoomControlScope(cfg);
    const roomSchedMode =
      cfg.room_schedule_mode || (cfg.apartment_id ? "apartment" : "room");

    const buildWeeklyScheduleTile = () => {
      const wsTile = document.createElement("div");
      wsTile.className = "tile tile-row clickable";
      const head = document.createElement("div");
      head.className = "tile-head";
      const badge = document.createElement("div");
      badge.className = "badge-circle amber";
      const ic = document.createElement("ha-icon");
      ic.setAttribute("icon", "mdi:calendar-clock");
      badge.appendChild(ic);
      const meta = document.createElement("div");
      meta.className = "tile-meta";
      const t = document.createElement("div");
      t.className = "tile-title";
      t.textContent = cs
        ? "Týdenní rozvrh (Comfort / Eco)"
        : "Weekly Schedule (Comfort / Eco)";
      const sub = document.createElement("div");
      sub.className = "tile-sub";
      let targetScope = "room";
      let targetId = cfg.zone_id || null;
      let targetTitle = `${cs ? "Rozvrh" : "Schedule"}: ${cfg.room_name || cfg.name || cfg.zone_id || ""}`;
      if (roomSchedMode === "apartment" && cfg.apartment_id) {
        targetScope = "apartment";
        targetId = cfg.apartment_id;
        targetTitle = `${cs ? "Rozvrh bytu" : "Apartment Schedule"}: ${cfg.apartment_name || cfg.apartment_id}`;
        sub.textContent = cs
          ? "Sdílený kalendář bytu • klepnutím upravíte"
          : "Shared apartment schedule • tap to edit";
      } else {
        sub.textContent = cs
          ? "Individuální kalendář místnosti • klepnutím upravíte"
          : "Individual room schedule • tap to edit";
      }
      meta.appendChild(t);
      meta.appendChild(sub);
      head.appendChild(badge);
      head.appendChild(meta);
      wsTile.appendChild(head);
      wsTile.addEventListener("click", () =>
        this._openWeeklySchedule(targetScope, targetId, targetTitle)
      );
      return wsTile;
    };

    const makeScopeBanner = () => {
      const banner = document.createElement("div");
      banner.className = `scope-banner ${scope}`;
      const bIcon = document.createElement("ha-icon");
      const bText = document.createElement("span");
      if (scope === "apartment") {
        bIcon.setAttribute("icon", "mdi:home-group");
        const aptLabel = cfg.apartment_name ? ` (${cfg.apartment_name})` : "";
        bText.textContent = cs
          ? `Měníte sdílenou teplotu celého bytu${aptLabel} — úprava ovlivní všechny místnosti nastavené na Byt.`
          : `Editing shared apartment targets${aptLabel} — applies to all rooms set to Apartment mode.`;
      } else {
        bIcon.setAttribute("icon", "mdi:door");
        bText.textContent = cs
          ? "Měníte individuální teplotu místnosti — úprava ovlivní pouze tuto místnost."
          : "Editing individual room targets — applies to this room only.";
      }
      banner.appendChild(bIcon);
      banner.appendChild(bText);
      return banner;
    };

    // 1. Apartment section (always shown when room belongs to an apartment)
    const hasApartmentSection = Boolean(
      cfg.apartment_id || cfg.apt_holiday_entity || scope === "apartment"
    );
    let schedulePlacedInApt = false;
    if (hasApartmentSection) {
      const aptTitle = cfg.apartment_name
        ? `${cs ? "Byt" : "Apartment"}: ${cfg.apartment_name}`
        : cs
          ? "Byt"
          : "Apartment";
      const aptSec = this._makePopupSection("mdi:home-group", aptTitle);

      if (scope === "apartment") {
        aptSec.appendChild(makeScopeBanner());
        aptSec.appendChild(this._buildTargetTiles(cfg, cs));
      }

      if (cfg.apt_holiday_entity) {
        aptSec.appendChild(
          this._makeHolidaySwitchTile(
            cs ? "Dovolená bytu" : "Apartment Holiday",
            cs
              ? "Vynutí úspornou (Eco) teplotu pro celý byt"
              : "Forces Eco temperature across the entire apartment",
            cfg.apt_holiday_entity
          )
        );
      }

      if (roomSchedMode === "apartment" && cfg.apartment_id) {
        const wsTile = buildWeeklyScheduleTile();
        if (wsTile) {
          aptSec.appendChild(wsTile);
          schedulePlacedInApt = true;
        }
      }

      body.appendChild(aptSec);
    }

    // 2. Room section (room targets if non-apartment + thermal params, boost, room holiday, chart)
    const roomTitle = `${cs ? "Místnost" : "Room"}: ${cfg.room_name || cfg.name || (cs ? "Místnost" : "Room")}`;
    const roomSec = this._makePopupSection(
      cfg.icon || "mdi:door",
      roomTitle
    );

    if (scope !== "apartment") {
      roomSec.appendChild(makeScopeBanner());
      roomSec.appendChild(this._buildTargetTiles(cfg, cs));
    }

    // Learned / manual thermal parameters
    const nightLossEnt = deriveNightLossEntity(cfg);
    const maintEnt = deriveMaintenanceValveEntity(cfg);
    const hasCoef = Boolean(
      cfg.coefficient_entity && this._hass?.states?.[cfg.coefficient_entity]
    );
    const hasNightLoss = Boolean(
      nightLossEnt && this._hass?.states?.[nightLossEnt]
    );
    const hasMaint = Boolean(maintEnt && this._hass?.states?.[maintEnt]);
    if (hasCoef || hasNightLoss) {
      const paramGrid = document.createElement("div");
      paramGrid.className = hasCoef && hasNightLoss ? "grid-2" : "";
      if (hasCoef) {
        const coefTile = this._makeStepperTile(
          cs ? "Náročnost vytápění" : "Heating Demand Factor",
          "mdi:speedometer",
          "blue",
          cfg.coefficient_entity,
          0.05,
          ""
        );
        if (!hasNightLoss) coefTile.classList.add("tile-row");
        paramGrid.appendChild(coefTile);
      }
      if (hasNightLoss) {
        const lossTile = this._makeStepperTile(
          cs ? "Noční tepelná ztráta" : "Night Heat Loss Rate",
          "mdi:thermometer-minus",
          "teal",
          nightLossEnt,
          0.01,
          " °C/h"
        );
        if (!hasCoef) lossTile.classList.add("tile-row");
        paramGrid.appendChild(lossTile);
      }
      roomSec.appendChild(paramGrid);
    }
    if (hasMaint) {
      const maintTile = this._makeStepperTile(
        cs ? "Udržovací poloha ventilu" : "Maintenance Valve Position",
        "mdi:valve",
        "amber",
        maintEnt,
        1,
        " %"
      );
      maintTile.classList.add("tile-row");
      roomSec.appendChild(maintTile);
    }

    // Room actions (Boost + Per-room Holiday in unified tiles)
    const valveEnt = cfg.virtual_valve_entity || cfg.virtual_entity;
    const hasBoost = Boolean(valveEnt || cfg.boost_entity || cfg.zone_id);
    const roomHolidayEnt = deriveZoneHolidayEntity(cfg);
    if (hasBoost || roomHolidayEnt) {
      const actionGrid = document.createElement("div");
      actionGrid.className = hasBoost && roomHolidayEnt ? "grid-2" : "";

      if (hasBoost) {
        const boostTile = document.createElement("div");
        boostTile.className = "tile tile-row clickable boost-tile";
        boostTile.dataset.boostTile = valveEnt || deriveBoostEntity(cfg);

        const head = document.createElement("div");
        head.className = "tile-head";
        const badge = document.createElement("div");
        badge.className = "badge-circle yellow";
        const ic = document.createElement("ha-icon");
        ic.setAttribute("icon", "mdi:rocket-launch");
        badge.appendChild(ic);

        const meta = document.createElement("div");
        meta.className = "tile-meta";
        const t = document.createElement("div");
        t.className = "tile-title";
        t.dataset.boostTitle = "1";
        t.textContent = "Boost";
        const sub = document.createElement("div");
        sub.className = "tile-sub";
        sub.dataset.boostSub = "1";
        sub.textContent = cs ? "30m / 1h / 2h / ručně" : "30m / 1h / 2h / manual";
        meta.appendChild(t);
        meta.appendChild(sub);
        head.appendChild(badge);
        head.appendChild(meta);

        const clearBtn = document.createElement("button");
        clearBtn.type = "button";
        clearBtn.className = "tile-clear-btn";
        clearBtn.dataset.boostClear = "1";
        clearBtn.textContent = cs ? "Vypnout" : "Off";
        clearBtn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          toggleZoneBoost(this._hass, cfg, true);
        });
        boostTile.addEventListener("click", () => this._openBoostPicker());

        boostTile.appendChild(head);
        boostTile.appendChild(clearBtn);
        actionGrid.appendChild(boostTile);
      }

      if (roomHolidayEnt) {
        actionGrid.appendChild(
          this._makeHolidaySwitchTile(
            cs ? "Dovolená místnosti" : "Room Holiday",
            cs
              ? "Vynutí Eco jen pro pokoj"
              : "Forces Eco for this room",
            roomHolidayEnt
          )
        );
      }

      roomSec.appendChild(actionGrid);
    }

    // Room-level Weekly Schedule; apartment schedule is placed in its own section above
    if (roomSchedMode === "room" || !schedulePlacedInApt) {
      const wsTile = buildWeeklyScheduleTile();
      if (wsTile) roomSec.appendChild(wsTile);
    }

    // Bottom Chart / External Embed panel inside Room section
    const panel = document.createElement("div");
    panel.className = "chart-panel";
    const safeUrl = sanitizeChartUrl(cfg.chart_url);

    if (safeUrl) {
      const head = document.createElement("div");
      head.className = "chart-head";
      const lbl = document.createElement("span");
      lbl.textContent = cs ? "Externí graf / odkaz" : "External Chart / Link";
      const link = document.createElement("a");
      link.className = "chart-link";
      link.href = safeUrl;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = cs ? "Otevřít ↗" : "Open ↗";
      head.appendChild(lbl);
      head.appendChild(link);

      const frame = document.createElement("iframe");
      frame.className = "chart-iframe";
      frame.src = safeUrl;
      frame.loading = "lazy";
      frame.setAttribute("referrerpolicy", "no-referrer");

      panel.appendChild(head);
      panel.appendChild(frame);
    } else {
      panel.classList.add("expandable");
      const expandHint = cs ? "Kliknutím zvětšit" : "Click to expand";
      const head = document.createElement("div");
      head.className = "chart-head";
      head.title = expandHint;
      const lbl = document.createElement("span");
      lbl.textContent = cs
        ? "Vývoj teploty a ventilu (24 h)"
        : "24h Temperature & Valve History";
      const rightMeta = document.createElement("span");
      rightMeta.className = "chart-head-right";
      const range = document.createElement("span");
      range.dataset.chartStats = "1";
      const expandIcon = document.createElement("ha-icon");
      expandIcon.className = "chart-expand-icon";
      expandIcon.setAttribute("icon", "mdi:arrow-expand");
      rightMeta.appendChild(range);
      rightMeta.appendChild(expandIcon);
      head.appendChild(lbl);
      head.appendChild(rightMeta);

      const svgWrap = document.createElement("div");
      svgWrap.className = "chart-svg-wrap";
      svgWrap.title = expandHint;
      svgWrap.innerHTML = `<div class="chart-empty">${cs ? "Načítání historie…" : "Loading 24h history…"}</div>`;

      head.addEventListener("click", () => this._openExpandedChart());
      svgWrap.addEventListener("click", () => this._openExpandedChart());

      panel.appendChild(head);
      panel.appendChild(svgWrap);
    }
    roomSec.appendChild(panel);
    body.appendChild(roomSec);
  }

  _historyPointMs(pt) {
    if (pt.lu !== undefined) return Number(pt.lu) * 1000;
    if (pt.lc !== undefined) return Number(pt.lc) * 1000;
    return new Date(pt.last_updated || pt.last_changed).getTime();
  }

  _mapNumericHistory(raw, getter) {
    return (raw || [])
      .map((pt) => {
        const rawVal = getter(pt);
        if (rawVal === null || rawVal === undefined) return null;
        const v = parseFloat(rawVal);
        const t = this._historyPointMs(pt);
        return Number.isFinite(t) && Number.isFinite(v) ? { t, v } : null;
      })
      .filter(Boolean)
      .sort((a, b) => a.t - b.t);
  }

  _extractRoomSeries(roomCfg, historyData, dryRunOn) {
    const ptState = (pt) => pt.s ?? pt.state;
    const ptAttr = (pt, key) => pt.a?.[key] ?? pt.attributes?.[key];

    const tempHist = this._mapNumericHistory(
      historyData?.[roomCfg.temp_entity],
      ptState
    );
    const virtualEnt =
      roomCfg.virtual_valve_entity || roomCfg.virtual_entity;
    const virtualRaw = historyData?.[virtualEnt] || [];
    const targetHist = this._mapNumericHistory(virtualRaw, (pt) =>
      ptAttr(pt, "target_temp")
    );
    const realPrimaryHist = this._mapNumericHistory(
      historyData?.[roomCfg.valve_entity],
      ptState
    );
    const realSecondHist = this._mapNumericHistory(
      historyData?.[roomCfg.valve_entity_2 || roomCfg.valve_right_entity],
      ptState
    );
    const simHist = this._mapNumericHistory(virtualRaw, (pt) =>
      ptAttr(pt, "simulated_valve")
    );
    const virtualDemandHist = this._mapNumericHistory(virtualRaw, ptState);

    const valveHist = dryRunOn
      ? simHist.length
        ? simHist
        : realPrimaryHist.length
          ? realPrimaryHist
          : virtualDemandHist
      : realPrimaryHist.length
        ? realPrimaryHist
        : simHist.length
          ? simHist
          : virtualDemandHist;
    const secondValveHist =
      !dryRunOn && realPrimaryHist.length ? realSecondHist : [];

    return { tempHist, targetHist, valveHist, secondValveHist };
  }

  _extractBoilerIntervals(historyData, boilerEnt, dryRunEnt, minT, maxT) {
    const ptState = (pt) => pt.s ?? pt.state;
    const ptAttr = (pt, key) => pt.a?.[key] ?? pt.attributes?.[key];

    const extractOnIntervals = (raw, predicate) => {
      const sorted = [...(raw || [])]
        .map((pt) => ({ t: this._historyPointMs(pt), on: predicate(pt) }))
        .filter((pt) => Number.isFinite(pt.t))
        .sort((a, b) => a.t - b.t);
      const intervals = [];
      let openStart = null;
      for (const item of sorted) {
        const clampedT = Math.max(minT, Math.min(maxT, item.t));
        if (item.on && openStart === null) {
          openStart = clampedT;
        } else if (!item.on && openStart !== null) {
          if (clampedT > openStart) intervals.push([openStart, clampedT]);
          openStart = null;
        }
      }
      if (openStart !== null && maxT > openStart) {
        intervals.push([openStart, maxT]);
      }
      return intervals;
    };

    let intervals = boilerEnt
      ? extractOnIntervals(
          historyData?.[boilerEnt],
          (pt) => ptState(pt) === "on"
        )
      : [];
    if (intervals.length === 0 && dryRunEnt) {
      intervals = extractOnIntervals(
        historyData?.[dryRunEnt],
        (pt) =>
          ptState(pt) === "on" && Boolean(ptAttr(pt, "simulated_boiler_on"))
      );
    }
    return intervals;
  }

  _buildStepPath(pts, toX, yFn, baseY, minT, maxT, closeToBottom = false) {
    if (!pts.length) return "";
    const filtered = pts.filter((p) => p.t <= maxT);
    if (!filtered.length) return "";
    const active = filtered;
    const clampT = (t) => Math.max(minT, Math.min(maxT, t));
    const x0 = toX(clampT(active[0].t)).toFixed(1);
    const y0 = yFn(active[0].v).toFixed(1);
    let d = `M ${x0} ${y0}`;
    for (let i = 1; i < active.length; i += 1) {
      const xi = toX(clampT(active[i].t)).toFixed(1);
      const yi = yFn(active[i].v).toFixed(1);
      d += ` H ${xi} V ${yi}`;
    }
    const xEnd = toX(maxT).toFixed(1);
    d += ` H ${xEnd}`;
    if (closeToBottom) {
      d += ` V ${baseY.toFixed(1)} H ${x0} Z`;
    }
    return d;
  }

  _formatChartTick(ms, spanT, offsetHours = 0) {
    const d = new Date(ms);
    const hh = String(d.getHours()).padStart(2, "0");
    const mm = String(d.getMinutes()).padStart(2, "0");
    if (spanT > 26 * 3600 * 1000 || offsetHours > 0) {
      return `${d.getDate()}.${d.getMonth() + 1}. ${hh}:${mm}`;
    }
    return `${hh}:${mm}`;
  }

  _formatExpandedRangeLabel(minT, maxT) {
    const fmt = (ms) => {
      const d = new Date(ms);
      const hh = String(d.getHours()).padStart(2, "0");
      const mm = String(d.getMinutes()).padStart(2, "0");
      return `${d.getDate()}.${d.getMonth() + 1}. ${hh}:${mm}`;
    };
    return `${fmt(minT)} – ${fmt(maxT)}`;
  }

  _getExpandedRoomCatalog() {
    const cs = isCzech(this._hass);
    const rawEntries = [];
    const seenIds = new Set();

    const pushRoom = (cardCfg, aptName = "") => {
      if (!cardCfg || !cardCfg.zone_id || seenIds.has(cardCfg.zone_id)) return;
      seenIds.add(cardCfg.zone_id);
      const roomTitle =
        cardCfg.room_name || cardCfg.name || cardCfg.zone_id || (cs ? "Místnost" : "Room");
      rawEntries.push({
        zoneId: cardCfg.zone_id,
        roomTitle,
        aptName: aptName || cardCfg.apartment_name || "",
        card: cardCfg,
      });
    };

    if (this._layout) {
      for (const apt of this._layout.apartments || []) {
        for (const r of apt.rooms || []) {
          pushRoom(r.card, apt.name || r.card?.apartment_name || "");
        }
      }
      for (const r of this._layout.unassigned_rooms || []) {
        pushRoom(r.card, "");
      }
    }
    pushRoom(this._config, this._config?.apartment_name || "");

    const nameCounts = {};
    for (const item of rawEntries) {
      nameCounts[item.roomTitle] = (nameCounts[item.roomTitle] || 0) + 1;
    }
    return rawEntries.map((item) => ({
      ...item,
      label:
        nameCounts[item.roomTitle] > 1 && item.aptName
          ? `${item.aptName} · ${item.roomTitle}`
          : item.roomTitle,
    }));
  }

  _buildHistoryChartModel(
    roomCfg = this._config,
    historyData = this._historyData,
    range = this._historyRange
  ) {
    const cs = isCzech(this._hass);
    const dryRunEnt = roomCfg.dry_run_entity || this._config.dry_run_entity || DEFAULT_DRY_RUN_ENTITY;
    const dryRunOn = this._hass?.states?.[dryRunEnt]?.state === "on";
    const dryAttrs = this._hass?.states?.[dryRunEnt]?.attributes || {};
    const boilerEnt =
      roomCfg.boiler_entity || this._config.boiler_entity || dryAttrs.boiler_entity;

    const { tempHist, targetHist, valveHist, secondValveHist } =
      this._extractRoomSeries(roomCfg, historyData, dryRunOn);

    if (
      tempHist.length < 1 &&
      valveHist.length < 1 &&
      secondValveHist.length < 1
    ) {
      return null;
    }

    const fallbackMinT =
      tempHist[0]?.t ??
      valveHist[0]?.t ??
      secondValveHist[0]?.t ??
      Date.now() - 24 * 3600 * 1000;
    const minT = range?.start ?? fallbackMinT;
    const maxT = Math.max(
      minT + 60 * 1000,
      range?.end ?? Date.now()
    );
    const spanT = Math.max(1, maxT - minT);

    const boilerIntervals = this._extractBoilerIntervals(
      historyData,
      boilerEnt,
      dryRunEnt,
      minT,
      maxT
    );

    const tempVals = tempHist.map((p) => p.v);
    const allTempVals = [...tempVals, ...targetHist.map((p) => p.v)];
    const rawMinV = allTempVals.length ? Math.min(...allTempVals) : 18;
    const rawMaxV = allTempVals.length ? Math.max(...allTempVals) : 22;
    const minV = Math.floor((rawMinV - 0.3) * 2) / 2;
    const maxV = Math.max(minV + 1, Math.ceil((rawMaxV + 0.3) * 2) / 2);
    const spanV = Math.max(1, maxV - minV);

    return {
      cs,
      boilerEnt,
      tempHist,
      targetHist,
      valveHist,
      secondValveHist,
      boilerIntervals,
      tempVals,
      minT,
      maxT,
      spanT,
      minV,
      maxV,
      spanV,
    };
  }

  _buildHistoryChartMarkup(
    model,
    expanded = false,
    offsetHours = 0,
    showLegend = true
  ) {
    const {
      cs,
      boilerEnt,
      tempHist,
      targetHist,
      valveHist,
      secondValveHist,
      boilerIntervals,
      minT,
      maxT,
      spanT,
      minV,
      maxV,
      spanV,
    } = model;

    const isStacked = expanded === "stacked";
    const isLarge = Boolean(expanded);
    const dims = isStacked
      ? {
          W: 920,
          H: 220,
          padL: 44,
          padR: 40,
          padT: 12,
          padB: 24,
          gridYs: [0, 0.25, 0.5, 0.75, 1],
          timeFracs: [0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1],
          fontSize: 11,
          tempW: 2.3,
          targetW: 1.8,
          valveW: 1.8,
          valve2W: 1.5,
        }
      : isLarge
        ? {
            W: 920,
            H: 360,
            padL: 44,
            padR: 40,
            padT: 16,
            padB: 28,
            gridYs: [0, 0.25, 0.5, 0.75, 1],
            timeFracs: [0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1],
            fontSize: 11.5,
            tempW: 2.6,
            targetW: 2.0,
            valveW: 2.0,
            valve2W: 1.7,
          }
        : {
            W: 480,
            H: 185,
            padL: 34,
            padR: 30,
            padT: 10,
            padB: 22,
            gridYs: [0, 0.5, 1],
            timeFracs: [0, 0.25, 0.5, 0.75, 1],
            fontSize: 9.5,
            tempW: 2.2,
            targetW: 1.7,
            valveW: 1.5,
            valve2W: 1.3,
          };
    const { W, H, padL, padR, padT, padB, gridYs, timeFracs, fontSize } = dims;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const baseY = H - padB;

    const toX = (t) =>
      padL + (Math.max(0, Math.min(spanT, t - minT)) / spanT) * plotW;
    const toTempY = (v) => padT + (1 - (v - minV) / spanV) * plotH;
    const toValveY = (v) =>
      padT + (1 - Math.max(0, Math.min(100, v)) / 100) * plotH;

    const gridSvg = gridYs
      .map((frac) => {
        const y = (padT + frac * plotH).toFixed(1);
        const tempTick = maxV - frac * spanV;
        const pctTick = Math.round((1 - frac) * 100);
        return `
          <line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="rgba(255,255,255,0.07)" stroke-dasharray="3,3" stroke-width="1" />
          <text x="${padL - 5}" y="${Number(y) + 3.5}" fill="#8e9aa8" font-size="${fontSize}" text-anchor="end">${formatTemp(tempTick, this._hass, 1)}°</text>
          <text x="${W - padR + 5}" y="${Number(y) + 3.5}" fill="#64b5f6" font-size="${fontSize}" text-anchor="start">${pctTick}%</text>
        `;
      })
      .join("");

    const showDateInTicks = spanT > 26 * 3600 * 1000 || offsetHours > 0;
    const timeSvg = timeFracs
      .map((frac, idx) => {
        if (showDateInTicks && idx % 2 === 1 && idx !== timeFracs.length - 1) {
          return "";
        }
        const t = minT + frac * spanT;
        const x = (padL + frac * plotW).toFixed(1);
        const anchor = frac === 0 ? "start" : frac === 1 ? "end" : "middle";
        return `<text x="${x}" y="${H - 6}" fill="#7f8b99" font-size="${fontSize}" text-anchor="${anchor}">${this._formatChartTick(t, spanT, offsetHours)}</text>`;
      })
      .join("");

    const boilerBandsSvg = boilerIntervals
      .map(([s, e]) => {
        const x1 = toX(s);
        const x2 = toX(e);
        const w = Math.max(1.5, x2 - x1);
        return `<rect x="${x1.toFixed(1)}" y="${padT}" width="${w.toFixed(1)}" height="${plotH}" fill="rgba(212, 132, 42, 0.22)" />`;
      })
      .join("");

    const valveAreaD = this._buildStepPath(valveHist, toX, toValveY, baseY, minT, maxT, true);
    const valveLineD = this._buildStepPath(valveHist, toX, toValveY, baseY, minT, maxT, false);
    const secondValveLineD = this._buildStepPath(secondValveHist, toX, toValveY, baseY, minT, maxT, false);
    const targetLineD = this._buildStepPath(targetHist, toX, toTempY, baseY, minT, maxT, false);
    const tempLineD = this._buildStepPath(tempHist, toX, toTempY, baseY, minT, maxT, false);

    const legendItems = [
      tempHist.length
        ? `<span class="legend-item"><span class="legend-swatch" style="background:#66bb6a;"></span>${cs ? "Teplota" : "Temp"}</span>`
        : "",
      targetHist.length
        ? `<span class="legend-item"><span class="legend-swatch" style="background:#ffd54f;"></span>${cs ? "Cílová" : "Target"}</span>`
        : "",
      valveHist.length
        ? `<span class="legend-item"><span class="legend-swatch" style="background:#42a5f5;"></span>${cs ? "Ventil (%)" : "Valve (%)"}</span>`
        : "",
      secondValveHist.length
        ? `<span class="legend-item"><span class="legend-swatch" style="background:#26c6da;"></span>${cs ? "Ventil 2 (%)" : "Valve 2 (%)"}</span>`
        : "",
      boilerEnt || boilerIntervals.length
        ? `<span class="legend-item"><span class="legend-swatch band" style="background:rgba(212,132,42,0.42);"></span>${cs ? "Běh kotle" : "Boiler ON"}</span>`
        : "",
    ]
      .filter(Boolean)
      .join("");

    const crosshairSvg = isLarge
      ? `<line class="chart-crosshair" x1="${padL}" y1="${padT}" x2="${padL}" y2="${baseY}" stroke="rgba(255,255,255,0.45)" stroke-width="1" stroke-dasharray="4,3" style="display:none;" />`
      : "";

    const html = `
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">
        ${boilerBandsSvg}
        ${gridSvg}
        ${valveAreaD ? `<path d="${valveAreaD}" fill="rgba(66, 165, 245, 0.1)" />` : ""}
        ${valveLineD ? `<path d="${valveLineD}" fill="none" stroke="rgba(66, 165, 245, 0.85)" stroke-width="${dims.valveW}" />` : ""}
        ${secondValveLineD ? `<path d="${secondValveLineD}" fill="none" stroke="rgba(38, 198, 218, 0.9)" stroke-width="${dims.valve2W}" stroke-dasharray="3,2" />` : ""}
        ${targetLineD ? `<path d="${targetLineD}" fill="none" stroke="#ffd54f" stroke-width="${dims.targetW}" />` : ""}
        ${tempLineD ? `<path d="${tempLineD}" fill="none" stroke="#66bb6a" stroke-width="${dims.tempW}" />` : ""}
        ${crosshairSvg}
        ${timeSvg}
      </svg>
      ${showLegend ? `<div class="chart-legend">${legendItems}</div>` : ""}
    `;
    return { html, legendHtml: `<div class="chart-legend">${legendItems}</div>`, dims: { W, padL, padR, plotW } };
  }

  _buildMultiRoomChartModel(roomEntries, historyData, range, metricMode) {
    const cs = isCzech(this._hass);
    const palette = [
      "#66bb6a",
      "#4fc3f7",
      "#ffb74d",
      "#ba68c8",
      "#f06292",
      "#aed581",
    ];
    const dryRunEnt = this._config.dry_run_entity || DEFAULT_DRY_RUN_ENTITY;
    const dryRunOn = this._hass?.states?.[dryRunEnt]?.state === "on";
    const dryAttrs = this._hass?.states?.[dryRunEnt]?.attributes || {};
    const boilerEnt = this._config.boiler_entity || dryAttrs.boiler_entity;

    const minT = range?.start ?? Date.now() - 24 * 3600 * 1000;
    const maxT = Math.max(minT + 60 * 1000, range?.end ?? Date.now());
    const spanT = Math.max(1, maxT - minT);

    const series = roomEntries.map((entry, idx) => {
      const color = palette[idx % palette.length];
      const extracted = this._extractRoomSeries(
        entry.card,
        historyData,
        dryRunOn
      );
      return {
        zoneId: entry.zoneId,
        label: entry.label,
        color,
        ...extracted,
      };
    });

    const hasAnyData = series.some(
      (s) => s.tempHist.length > 0 || s.valveHist.length > 0
    );
    if (!hasAnyData) return null;

    const allTempVals = series.flatMap((s) => s.tempHist.map((p) => p.v));
    const rawMinV = allTempVals.length ? Math.min(...allTempVals) : 18;
    const rawMaxV = allTempVals.length ? Math.max(...allTempVals) : 22;
    const minV = Math.floor((rawMinV - 0.3) * 2) / 2;
    const maxV = Math.max(minV + 1, Math.ceil((rawMaxV + 0.3) * 2) / 2);
    const spanV = Math.max(1, maxV - minV);

    const boilerIntervals = this._extractBoilerIntervals(
      historyData,
      boilerEnt,
      dryRunEnt,
      minT,
      maxT
    );

    return {
      cs,
      multi: true,
      metricMode,
      series,
      boilerEnt,
      boilerIntervals,
      minT,
      maxT,
      spanT,
      minV,
      maxV,
      spanV,
    };
  }

  _buildMultiRoomChartMarkup(model, offsetHours = 0) {
    const {
      cs,
      metricMode,
      series,
      boilerEnt,
      boilerIntervals,
      minT,
      maxT,
      spanT,
      minV,
      maxV,
      spanV,
    } = model;

    const showTemps = metricMode !== "valve";
    const showValves = metricMode !== "temp";
    const W = 920;
    const H = 360;
    const padL = 44;
    const padR = 40;
    const padT = 16;
    const padB = 28;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const baseY = H - padB;
    const gridYs = [0, 0.25, 0.5, 0.75, 1];
    const timeFracs = [0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1];
    const fontSize = 11.5;

    const toX = (t) =>
      padL + (Math.max(0, Math.min(spanT, t - minT)) / spanT) * plotW;
    const toTempY = (v) => padT + (1 - (v - minV) / spanV) * plotH;
    const toValveY = (v) =>
      padT + (1 - Math.max(0, Math.min(100, v)) / 100) * plotH;

    const gridSvg = gridYs
      .map((frac) => {
        const y = (padT + frac * plotH).toFixed(1);
        const tempTick = maxV - frac * spanV;
        const pctTick = Math.round((1 - frac) * 100);
        return `
          <line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="rgba(255,255,255,0.07)" stroke-dasharray="3,3" stroke-width="1" />
          ${showTemps ? `<text x="${padL - 5}" y="${Number(y) + 3.5}" fill="#8e9aa8" font-size="${fontSize}" text-anchor="end">${formatTemp(tempTick, this._hass, 1)}°</text>` : `<text x="${padL - 5}" y="${Number(y) + 3.5}" fill="#64b5f6" font-size="${fontSize}" text-anchor="end">${pctTick}%</text>`}
          ${showValves ? `<text x="${W - padR + 5}" y="${Number(y) + 3.5}" fill="#64b5f6" font-size="${fontSize}" text-anchor="start">${pctTick}%</text>` : ""}
        `;
      })
      .join("");

    const showDateInTicks = spanT > 26 * 3600 * 1000 || offsetHours > 0;
    const timeSvg = timeFracs
      .map((frac, idx) => {
        if (showDateInTicks && idx % 2 === 1 && idx !== timeFracs.length - 1) {
          return "";
        }
        const t = minT + frac * spanT;
        const x = (padL + frac * plotW).toFixed(1);
        const anchor = frac === 0 ? "start" : frac === 1 ? "end" : "middle";
        return `<text x="${x}" y="${H - 6}" fill="#7f8b99" font-size="${fontSize}" text-anchor="${anchor}">${this._formatChartTick(t, spanT, offsetHours)}</text>`;
      })
      .join("");

    const boilerBandsSvg = boilerIntervals
      .map(([s, e]) => {
        const x1 = toX(s);
        const x2 = toX(e);
        const w = Math.max(1.5, x2 - x1);
        return `<rect x="${x1.toFixed(1)}" y="${padT}" width="${w.toFixed(1)}" height="${plotH}" fill="rgba(212, 132, 42, 0.2)" />`;
      })
      .join("");

    const pathsSvg = series
      .map((s) => {
        const parts = [];
        if (showValves && s.valveHist.length) {
          const vd = this._buildStepPath(
            s.valveHist,
            toX,
            toValveY,
            baseY,
            minT,
            maxT,
            false
          );
          if (vd) {
            parts.push(
              `<path d="${vd}" fill="none" stroke="${s.color}" stroke-width="${metricMode === "both" ? 1.6 : 2.2}" ${metricMode === "both" ? 'stroke-dasharray="4,3" opacity="0.72"' : ""} />`
            );
          }
        }
        if (showTemps && s.tempHist.length) {
          const td = this._buildStepPath(
            s.tempHist,
            toX,
            toTempY,
            baseY,
            minT,
            maxT,
            false
          );
          if (td) {
            parts.push(
              `<path d="${td}" fill="none" stroke="${s.color}" stroke-width="2.4" />`
            );
          }
        }
        return parts.join("");
      })
      .join("");

    const legendItems = [
      ...series.map(
        (s) =>
          `<span class="legend-item"><span class="legend-swatch" style="background:${s.color};"></span>${escapeHtml(s.label)}</span>`
      ),
      metricMode === "both"
        ? `<span class="legend-item" style="color:#8e9aa8;">(${cs ? "plná = °C, čárkovaná = ventil %" : "solid = °C, dashed = valve %"})</span>`
        : "",
      boilerEnt || boilerIntervals.length
        ? `<span class="legend-item"><span class="legend-swatch band" style="background:rgba(212,132,42,0.42);"></span>${cs ? "Běh kotle" : "Boiler ON"}</span>`
        : "",
    ]
      .filter(Boolean)
      .join("");

    const html = `
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;">
        ${boilerBandsSvg}
        ${gridSvg}
        ${pathsSvg}
        <line class="chart-crosshair" x1="${padL}" y1="${padT}" x2="${padL}" y2="${baseY}" stroke="rgba(255,255,255,0.45)" stroke-width="1" stroke-dasharray="4,3" style="display:none;" />
        ${timeSvg}
      </svg>
      <div class="chart-legend">${legendItems}</div>
    `;
    return { html, dims: { W, padL, padR, plotW } };
  }

  _renderHistoryChart() {
    const wrap = this.shadowRoot.querySelector(".chart-svg-wrap");
    const statsEl = this.shadowRoot.querySelector("[data-chart-stats]");
    if (!wrap) return;
    const cs = isCzech(this._hass);
    const model = this._buildHistoryChartModel();
    if (!model) {
      wrap.innerHTML = `<div class="chart-empty">${
        cs
          ? "Zatím není dostatek historických dat za 24 h (v nastavení místnosti lze vložit i vlastní URL grafu)."
          : "Not enough 24h history points yet (you can also set a custom chart URL in room settings)."
      }</div>`;
      return;
    }
    if (statsEl && model.tempVals.length) {
      statsEl.textContent = `${formatTemp(Math.min(...model.tempVals), this._hass)} – ${formatTemp(Math.max(...model.tempVals), this._hass)} °C`;
    }
    wrap.innerHTML = this._buildHistoryChartMarkup(model, false).html;
  }

  _closeExpandedChart() {
    this._expandedChartState = null;
    const existing = this.shadowRoot?.querySelector(".chart-modal-backdrop");
    if (existing) existing.remove();
  }

  _panExpandedChart(direction) {
    const st = this._expandedChartState;
    if (!st) return;
    const stepHours = Math.max(3, Math.round(st.hours / 2));
    const nextOffset = Math.max(0, st.offsetHours + direction * stepHours);
    if (nextOffset === st.offsetHours) return;
    st.offsetHours = nextOffset;
    this._ensureExpandedHistoryAndRender();
  }

  async _ensureExpandedHistoryAndRender() {
    const st = this._expandedChartState;
    if (!st || !this._hass) return;
    const endMs = st.anchorEndMs - st.offsetHours * 3600 * 1000;
    const startMs = endMs - st.hours * 3600 * 1000;
    st.range = { start: startMs, end: endMs };

    const catalog = this._getExpandedRoomCatalog();
    const selectedRooms = st.selectedRoomIds
      .map((zid) => catalog.find((r) => r.zoneId === zid))
      .filter(Boolean);

    const dryRunEnt = this._config.dry_run_entity || DEFAULT_DRY_RUN_ENTITY;
    const dryAttrs = this._hass.states?.[dryRunEnt]?.attributes || {};
    const boilerEnt = this._config.boiler_entity || dryAttrs.boiler_entity;

    const neededEntities = [];
    for (const room of selectedRooms) {
      const c = room.card;
      neededEntities.push(
        c.temp_entity,
        c.valve_entity,
        c.valve_entity_2 || c.valve_right_entity,
        c.virtual_valve_entity || c.virtual_entity
      );
    }
    neededEntities.push(boilerEnt, dryRunEnt);
    const uniqueEntities = neededEntities.filter(
      (e, i, arr) => Boolean(e) && arr.indexOf(e) === i
    );

    const windowKey = `${startMs}:${endMs}`;
    const windowMatches = st.fetchedWindowKey === windowKey;
    const missingEntities = windowMatches
      ? uniqueEntities.filter((eid) => !(eid in (st.historyData || {})))
      : uniqueEntities;

    if (missingEntities.length === 0) {
      st.loading = false;
      this._refreshExpandedChartModal();
      return;
    }

    const seq = (st.fetchSeq = (st.fetchSeq || 0) + 1);
    st.loading = true;
    this._refreshExpandedChartModal();

    try {
      const res = await this._hass.callWS({
        type: "history/history_during_period",
        start_time: new Date(startMs).toISOString(),
        end_time: new Date(endMs).toISOString(),
        entity_ids: missingEntities,
        include_start_time_state: true,
        significant_changes_only: false,
        minimal_response: false,
        no_attributes: false,
      });
      if (this._expandedChartState !== st || st.fetchSeq !== seq) return;
      const baseData = windowMatches ? { ...(st.historyData || {}) } : {};
      for (const eid of missingEntities) {
        baseData[eid] = res?.[eid] || [];
      }
      st.historyData = baseData;
      st.fetchedWindowKey = windowKey;
      st.error = false;
    } catch (_err) {
      if (this._expandedChartState !== st || st.fetchSeq !== seq) return;
      if (!windowMatches) st.historyData = {};
      st.error = true;
    } finally {
      if (this._expandedChartState === st && st.fetchSeq === seq) {
        st.loading = false;
        this._refreshExpandedChartModal();
      }
    }
  }

  _refreshExpandedChartModal() {
    const backdrop = this.shadowRoot?.querySelector(".chart-modal-backdrop");
    const st = this._expandedChartState;
    if (!backdrop || !st) return;

    const cs = isCzech(this._hass);
    const catalog = this._getExpandedRoomCatalog();
    const palette = [
      "#66bb6a",
      "#4fc3f7",
      "#ffb74d",
      "#ba68c8",
      "#f06292",
      "#aed581",
    ];
    if (st.selectedRoomIds.length === 0 && catalog.length > 0) {
      st.selectedRoomIds = [catalog[0].zoneId];
    }
    const selectedRooms = st.selectedRoomIds
      .map((zid) => catalog.find((r) => r.zoneId === zid))
      .filter(Boolean);
    const isMulti = selectedRooms.length > 1;

    // Header title + range readout
    const titleEl = backdrop.querySelector(".chart-modal-title strong");
    const subEl = backdrop.querySelector(".chart-modal-title span");
    if (titleEl) {
      const spanLabel =
        st.hours >= 168
          ? cs
            ? "7 dní"
            : "7 d"
          : `${st.hours} h`;
      if (isMulti) {
        titleEl.textContent =
          st.viewMode === "compare"
            ? cs
              ? `Porovnání ${selectedRooms.length} místností (${spanLabel})`
              : `Compare ${selectedRooms.length} rooms (${spanLabel})`
            : cs
              ? `${selectedRooms.length} místností pod sebou (${spanLabel})`
              : `${selectedRooms.length} rooms stacked (${spanLabel})`;
      } else {
        const curName =
          selectedRooms[0]?.label ||
          this._config.room_name ||
          (cs ? "Místnost" : "Room");
        titleEl.textContent = `${curName} — ${
          cs
            ? `Vývoj teploty a ventilu (${spanLabel})`
            : `Temperature & Valve (${spanLabel})`
        }`;
      }
    }

    // Time range pills & nav buttons
    for (const btn of backdrop.querySelectorAll("[data-chart-hours]")) {
      btn.classList.toggle("active", Number(btn.dataset.chartHours) === st.hours);
    }
    const nextBtn = backdrop.querySelector("[data-chart-pan='-1']");
    const nowBtn = backdrop.querySelector("[data-chart-now]");
    if (nextBtn) nextBtn.disabled = st.offsetHours <= 0;
    if (nowBtn) nowBtn.disabled = st.offsetHours <= 0;
    const winLbl = backdrop.querySelector(".chart-window-label");
    if (winLbl && st.range) {
      winLbl.textContent = this._formatExpandedRangeLabel(st.range.start, st.range.end);
    }
    const loadEl = backdrop.querySelector(".chart-loading-pill");
    if (loadEl) {
      loadEl.style.display = st.loading ? "inline-flex" : "none";
    }

    // Room chips
    const chipsWrap = backdrop.querySelector(".chart-rooms-chips");
    if (chipsWrap) {
      chipsWrap.innerHTML = "";
      for (const room of catalog) {
        const selIdx = st.selectedRoomIds.indexOf(room.zoneId);
        const isSel = selIdx !== -1;
        const color = isSel ? palette[selIdx % palette.length] : "#6b7280";
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = `chart-room-chip${isSel ? " selected" : ""}`;
        if (isSel) {
          chip.style.borderColor = color;
          chip.style.boxShadow = `inset 0 0 0 1px ${color}33`;
        }
        chip.innerHTML = `<span class="chart-room-dot" style="background:${color};"></span><span>${escapeHtml(room.label)}</span>`;
        chip.addEventListener("click", () => {
          const curIdx = st.selectedRoomIds.indexOf(room.zoneId);
          if (curIdx !== -1) {
            if (st.selectedRoomIds.length <= 1) return;
            st.selectedRoomIds = st.selectedRoomIds.filter(
              (id) => id !== room.zoneId
            );
          } else {
            st.selectedRoomIds = [...st.selectedRoomIds, room.zoneId];
          }
          this._ensureExpandedHistoryAndRender();
        });
        chipsWrap.appendChild(chip);
      }
    }

    // View switcher (stack vs compare) and compare metric switcher (visible when 2+ rooms)
    const viewSeg = backdrop.querySelector("[data-chart-views]");
    if (viewSeg) {
      viewSeg.style.display = isMulti ? "inline-flex" : "none";
      for (const btn of viewSeg.querySelectorAll("[data-chart-view]")) {
        btn.classList.toggle("active", btn.dataset.chartView === st.viewMode);
      }
    }
    const metricSeg = backdrop.querySelector("[data-chart-metrics]");
    if (metricSeg) {
      metricSeg.style.display =
        isMulti && st.viewMode === "compare" ? "inline-flex" : "none";
      for (const btn of metricSeg.querySelectorAll("[data-chart-metric]")) {
        btn.classList.toggle(
          "active",
          btn.dataset.chartMetric === st.metricMode
        );
      }
    }

    const bodyEl = backdrop.querySelector(".chart-modal-body");
    const hoverBar = backdrop.querySelector(".chart-hover-bar");
    const idleHint = cs
      ? "Najeďte myší nebo prstem po grafu pro přesné hodnoty v čase (← / → posun v čase)"
      : "Hover or drag along the chart for exact values over time (← / → pan time)";

    let modeKind = "single";
    let model = null;
    let markup = null;
    let stackedEntries = [];

    if (isMulti && st.viewMode === "stack") {
      modeKind = "stack";
      stackedEntries = selectedRooms
        .map((room, idx) => {
          const rmModel = this._buildHistoryChartModel(
            room.card,
            st.historyData,
            st.range
          );
          if (!rmModel) return null;
          const rmMarkup = this._buildHistoryChartMarkup(
            rmModel,
            "stacked",
            st.offsetHours,
            false
          );
          return {
            room,
            color: palette[idx % palette.length],
            model: rmModel,
            markup: rmMarkup,
          };
        })
        .filter(Boolean);
    } else if (isMulti) {
      modeKind = "compare";
      model = this._buildMultiRoomChartModel(
        selectedRooms,
        st.historyData,
        st.range,
        st.metricMode
      );
      if (model) {
        markup = this._buildMultiRoomChartMarkup(model, st.offsetHours);
      }
    } else if (selectedRooms[0]) {
      model = this._buildHistoryChartModel(
        selectedRooms[0].card,
        st.historyData,
        st.range
      );
      if (model) {
        markup = this._buildHistoryChartMarkup(model, true, st.offsetHours);
      }
    }

    if (subEl) {
      if (!isMulti && model?.tempVals?.length) {
        subEl.textContent = `${formatTemp(Math.min(...model.tempVals), this._hass)} – ${formatTemp(Math.max(...model.tempVals), this._hass)} °C`;
      } else {
        subEl.textContent = st.range
          ? this._formatExpandedRangeLabel(st.range.start, st.range.end)
          : "";
      }
    }

    const hasContent =
      modeKind === "stack" ? stackedEntries.length > 0 : Boolean(model && markup);

    if (!hasContent) {
      if (bodyEl) {
        bodyEl.innerHTML = `<div class="chart-empty">${
          st.loading
            ? cs
              ? "Načítání historie…"
              : "Loading history…"
            : cs
              ? "Pro zvolené období a místnosti nejsou v Recorderu žádná data."
              : "No Recorder history found for the selected period and rooms."
        }</div>`;
      }
      if (hoverBar) hoverBar.textContent = idleHint;
      return;
    }

    if (modeKind === "stack") {
      const listHtml = stackedEntries
        .map(({ room, color, model: rmModel, markup: rmMarkup }) => {
          const rangeStats = rmModel.tempVals?.length
            ? `${formatTemp(Math.min(...rmModel.tempVals), this._hass)} – ${formatTemp(Math.max(...rmModel.tempVals), this._hass)} °C`
            : "";
          return `
            <div class="chart-stack-item">
              <div class="chart-stack-head">
                <span class="chart-stack-title">
                  <span class="chart-room-dot" style="background:${color};"></span>
                  <span>${escapeHtml(room.label)}</span>
                </span>
                ${rangeStats ? `<span class="chart-stack-stats">${escapeHtml(rangeStats)}</span>` : ""}
              </div>
              ${rmMarkup.html}
            </div>
          `;
        })
        .join("");
      const sharedLegend =
        stackedEntries.find((e) => e.markup.legendHtml)?.markup.legendHtml || "";
      if (bodyEl) {
        bodyEl.innerHTML = `<div class="chart-stack-list">${listHtml}</div>${sharedLegend}`;
      }
    } else if (bodyEl) {
      bodyEl.innerHTML = markup.html;
    }
    if (hoverBar) hoverBar.textContent = idleHint;

    const svgEls = [...backdrop.querySelectorAll(".chart-modal-body svg")];
    const crosshairs = [...backdrop.querySelectorAll(".chart-crosshair")];
    const refDims =
      modeKind === "stack" ? stackedEntries[0].markup.dims : markup.dims;
    const refModel =
      modeKind === "stack" ? stackedEntries[0].model : model;

    const stepValueAt = (pts, t) => {
      if (!pts.length || t < pts[0].t) return null;
      let val = pts[0].v;
      for (let i = 1; i < pts.length; i += 1) {
        if (pts[i].t > t) break;
        val = pts[i].v;
      }
      return val;
    };
    const isBoilerOnAt = (intervals, t) =>
      intervals.some(([s, e]) => t >= s && t <= e);

    const updateHover = (sourceSvg, clientX) => {
      if (!sourceSvg || !hoverBar || !crosshairs.length) return;
      const rect = sourceSvg.getBoundingClientRect();
      if (!rect.width) return;
      const rawX = ((clientX - rect.left) / rect.width) * refDims.W;
      const svgX = Math.max(
        refDims.padL,
        Math.min(refDims.W - refDims.padR, rawX)
      );
      for (const ch of crosshairs) {
        ch.setAttribute("x1", svgX.toFixed(1));
        ch.setAttribute("x2", svgX.toFixed(1));
        ch.style.display = "block";
      }

      const t =
        refModel.minT +
        ((svgX - refDims.padL) / refDims.plotW) * refModel.spanT;
      const stamp = this._formatChartTick(t, refModel.spanT, st.offsetHours);
      const boilerOn = isBoilerOnAt(refModel.boilerIntervals, t);
      const parts = [`<strong>${stamp}</strong>`];

      if (modeKind === "stack") {
        if (refModel.boilerEnt || refModel.boilerIntervals.length) {
          parts.push(
            `<span style="color:${boilerOn ? "#ffb74d" : "#8e9aa8"};">${cs ? "Kotel" : "Boiler"}: <strong>${boilerOn ? (cs ? "ZAP" : "ON") : cs ? "VYP" : "OFF"}</strong></span>`
          );
        }
        for (const { room, color, model: rmModel } of stackedEntries) {
          const tv = stepValueAt(rmModel.tempHist, t);
          const targetV = stepValueAt(rmModel.targetHist, t);
          const vv = stepValueAt(rmModel.valveHist, t);
          const metrics = [];
          if (tv !== null) {
            const targetSuffix =
              targetV !== null
                ? ` / ${formatTemp(targetV, this._hass, 1)} °C`
                : " °C";
            metrics.push(`${formatTemp(tv, this._hass, 1)}${targetSuffix}`);
          }
          if (vv !== null) {
            metrics.push(`${Math.round(vv)}%`);
          }
          if (metrics.length) {
            parts.push(
              `<span style="color:${color};">${escapeHtml(room.label)}: <strong>${metrics.join(" · ")}</strong></span>`
            );
          }
        }
      } else if (model.multi) {
        if (model.boilerEnt || model.boilerIntervals.length) {
          parts.push(
            `<span style="color:${boilerOn ? "#ffb74d" : "#8e9aa8"};">${cs ? "Kotel" : "Boiler"}: <strong>${boilerOn ? (cs ? "ZAP" : "ON") : cs ? "VYP" : "OFF"}</strong></span>`
          );
        }
        for (const s of model.series) {
          const tv = stepValueAt(s.tempHist, t);
          const vv = stepValueAt(s.valveHist, t);
          const vals = [];
          if (tv !== null && st.metricMode !== "valve") {
            vals.push(`${formatTemp(tv, this._hass, 1)} °C`);
          }
          if (vv !== null && st.metricMode !== "temp") {
            vals.push(`${Math.round(vv)}%`);
          }
          if (vals.length) {
            parts.push(
              `<span style="color:${s.color};">${escapeHtml(s.label)}: <strong>${vals.join(" · ")}</strong></span>`
            );
          }
        }
      } else {
        const tempV = stepValueAt(model.tempHist, t);
        const targetV = stepValueAt(model.targetHist, t);
        const valve1V = stepValueAt(model.valveHist, t);
        const valve2V = stepValueAt(model.secondValveHist, t);
        if (tempV !== null) {
          parts.push(
            `<span style="color:#66bb6a;">${cs ? "Teplota" : "Temp"}: <strong>${formatTemp(tempV, this._hass, 1)} °C</strong></span>`
          );
        }
        if (targetV !== null) {
          parts.push(
            `<span style="color:#ffd54f;">${cs ? "Cílová" : "Target"}: <strong>${formatTemp(targetV, this._hass, 1)} °C</strong></span>`
          );
        }
        if (valve1V !== null) {
          parts.push(
            `<span style="color:#42a5f5;">${cs ? "Ventil" : "Valve"}: <strong>${Math.round(valve1V)}%</strong></span>`
          );
        }
        if (valve2V !== null) {
          parts.push(
            `<span style="color:#26c6da;">${cs ? "Ventil 2" : "Valve 2"}: <strong>${Math.round(valve2V)}%</strong></span>`
          );
        }
        if (model.boilerEnt || model.boilerIntervals.length) {
          parts.push(
            `<span style="color:${boilerOn ? "#ffb74d" : "#8e9aa8"};">${cs ? "Kotel" : "Boiler"}: <strong>${boilerOn ? (cs ? "ZAP" : "ON") : cs ? "VYP" : "OFF"}</strong></span>`
          );
        }
      }
      hoverBar.innerHTML = parts.join("");
    };

    const resetHover = () => {
      for (const ch of crosshairs) ch.style.display = "none";
      if (hoverBar) hoverBar.textContent = idleHint;
    };

    for (const svgEl of svgEls) {
      svgEl.addEventListener("mousemove", (ev) => updateHover(svgEl, ev.clientX));
      svgEl.addEventListener("mouseleave", resetHover);
      svgEl.addEventListener(
        "touchmove",
        (ev) => {
          if (ev.touches && ev.touches[0]) {
            updateHover(svgEl, ev.touches[0].clientX);
          }
        },
        { passive: true }
      );
      svgEl.addEventListener("touchend", resetHover);
    }
  }

  _openExpandedChart() {
    const model = this._buildHistoryChartModel();
    if (!model) return;
    this._closeExpandedChart();
    const cs = isCzech(this._hass);
    const cfg = this._config || {};
    const curZoneId = cfg.zone_id || "current";
    const nowMs = Date.now();
    const startMs = this._historyRange?.start ?? nowMs - 24 * 3600 * 1000;
    const endMs = this._historyRange?.end ?? nowMs;
    const windowKey = `${startMs}:${endMs}`;

    this._expandedChartState = {
      hours: 24,
      offsetHours: 0,
      anchorEndMs: endMs,
      range: { start: startMs, end: endMs },
      selectedRoomIds: [curZoneId],
      viewMode: "stack",
      metricMode: "temp",
      historyData: { ...(this._historyData || {}) },
      fetchedWindowKey: windowKey,
      loading: false,
      error: false,
      fetchSeq: 0,
    };

    const backdrop = document.createElement("div");
    backdrop.className = "chart-modal-backdrop";
    backdrop.setAttribute("role", "dialog");
    backdrop.setAttribute("aria-modal", "true");
    backdrop.innerHTML = `
      <div class="chart-modal">
        <div class="chart-modal-head">
          <div class="chart-modal-title">
            <strong></strong>
            <span></span>
          </div>
          <button class="close-btn" type="button" aria-label="${cs ? "Zavřít" : "Close"}">
            <ha-icon icon="mdi:close"></ha-icon>
          </button>
        </div>
        <div class="chart-toolbar">
          <div class="chart-toolbar-group">
            <div class="chart-seg" role="group" aria-label="${cs ? "Rozsah času" : "Time range"}">
              <button type="button" class="chart-seg-btn" data-chart-hours="6">6 h</button>
              <button type="button" class="chart-seg-btn" data-chart-hours="12">12 h</button>
              <button type="button" class="chart-seg-btn active" data-chart-hours="24">24 h</button>
              <button type="button" class="chart-seg-btn" data-chart-hours="48">48 h</button>
              <button type="button" class="chart-seg-btn" data-chart-hours="168">${cs ? "7 d" : "7d"}</button>
            </div>
            <span class="chart-loading-pill" style="display:none;">${cs ? "Načítání…" : "Loading…"}</span>
          </div>
          <div class="chart-toolbar-group">
            <button type="button" class="chart-nav-btn" data-chart-pan="1" title="${cs ? "Starší záznam (←)" : "Earlier (←)"}">
              <ha-icon icon="mdi:chevron-left"></ha-icon>
            </button>
            <span class="chart-window-label"></span>
            <button type="button" class="chart-nav-btn" data-chart-pan="-1" title="${cs ? "Novější záznam (→)" : "Newer (→)"}">
              <ha-icon icon="mdi:chevron-right"></ha-icon>
            </button>
            <button type="button" class="chart-nav-btn" data-chart-now="1">${cs ? "Teď" : "Now"}</button>
          </div>
        </div>
        <div class="chart-rooms-row">
          <div class="chart-rooms-chips"></div>
          <div class="chart-toolbar-group">
            <div class="chart-seg" data-chart-views style="display:none;" role="group" aria-label="${cs ? "Rozložení grafů" : "Chart layout"}">
              <button type="button" class="chart-seg-btn active" data-chart-view="stack">${cs ? "Pod sebou" : "Stacked"}</button>
              <button type="button" class="chart-seg-btn" data-chart-view="compare">${cs ? "Porovnání" : "Compare"}</button>
            </div>
            <div class="chart-seg" data-chart-metrics style="display:none;" role="group" aria-label="${cs ? "Zobrazené veličiny" : "Chart metrics"}">
              <button type="button" class="chart-seg-btn active" data-chart-metric="temp">${cs ? "Teploty" : "Temps"}</button>
              <button type="button" class="chart-seg-btn" data-chart-metric="both">${cs ? "Teplota + Ventil" : "Temp + Valve"}</button>
              <button type="button" class="chart-seg-btn" data-chart-metric="valve">${cs ? "Ventily (%)" : "Valves (%)"}</button>
            </div>
          </div>
        </div>
        <div class="chart-hover-bar"></div>
        <div class="chart-modal-body"></div>
      </div>
    `;
    backdrop.addEventListener("click", (ev) => {
      if (ev.target === backdrop) this._closeExpandedChart();
    });
    backdrop
      .querySelector(".close-btn")
      .addEventListener("click", () => this._closeExpandedChart());

    for (const btn of backdrop.querySelectorAll("[data-chart-hours]")) {
      btn.addEventListener("click", () => {
        const st = this._expandedChartState;
        if (!st) return;
        const hrs = Number(btn.dataset.chartHours);
        if (st.hours === hrs) return;
        st.hours = hrs;
        if (st.offsetHours === 0) {
          st.anchorEndMs = Date.now();
        }
        this._ensureExpandedHistoryAndRender();
      });
    }
    backdrop
      .querySelector("[data-chart-pan='1']")
      .addEventListener("click", () => this._panExpandedChart(1));
    backdrop
      .querySelector("[data-chart-pan='-1']")
      .addEventListener("click", () => this._panExpandedChart(-1));
    backdrop
      .querySelector("[data-chart-now]")
      .addEventListener("click", () => {
        const st = this._expandedChartState;
        if (!st) return;
        st.offsetHours = 0;
        st.anchorEndMs = Date.now();
        this._ensureExpandedHistoryAndRender();
      });
    for (const btn of backdrop.querySelectorAll("[data-chart-view]")) {
      btn.addEventListener("click", () => {
        const st = this._expandedChartState;
        if (!st) return;
        st.viewMode = btn.dataset.chartView;
        this._refreshExpandedChartModal();
      });
    }
    for (const btn of backdrop.querySelectorAll("[data-chart-metric]")) {
      btn.addEventListener("click", () => {
        const st = this._expandedChartState;
        if (!st) return;
        st.metricMode = btn.dataset.chartMetric;
        this._refreshExpandedChartModal();
      });
    }

    this.shadowRoot.appendChild(backdrop);
    this._refreshExpandedChartModal();
  }

  _update() {
    if (!this._hass) return;
    const hass = this._hass;
    const cs = isCzech(hass);

    // Update stepper values, subtitles, and auto-learn lock state
    for (const el of this.shadowRoot.querySelectorAll("[data-val-for]")) {
      const eid = el.dataset.valFor;
      const unit = el.dataset.unit || "";
      const st = hass.states[eid];
      const num = readNum(hass, eid, null);
      const step = Number(st?.attributes?.step || 1);
      const decimals =
        step < 1 ? String(step).split(".")[1]?.length || 1 : 0;
      const formatted =
        num === null
          ? "--"
          : step < 1
            ? formatTemp(num, hass, decimals)
            : String(Math.round(num));
      el.textContent = formatted;
      const subEl = this.shadowRoot.querySelector(`[data-sub-for="${eid}"]`);
      if (subEl) {
        subEl.textContent =
          num === null ? "--" : `${formatted}${unit}`;
      }
      const locked =
        st?.attributes?.editable === false ||
        st?.attributes?.auto_learned === true;
      const lockBadge = this.shadowRoot.querySelector(
        `[data-lock-for="${eid}"]`
      );
      if (lockBadge) {
        lockBadge.style.display = locked ? "inline-flex" : "none";
        const lText = lockBadge.querySelector("[data-lock-text]");
        if (lText) {
          lText.textContent = cs ? "Auto-kalibrace" : "Auto-calibrated";
        }
      }
      const tileEl = this.shadowRoot.querySelector(
        `[data-stepper-entity="${eid}"]`
      );
      if (tileEl) {
        const stepperEl = tileEl.querySelector(".stepper");
        if (stepperEl) stepperEl.classList.toggle("locked", locked);
        for (const btn of tileEl.querySelectorAll(".step-btn")) {
          btn.disabled = locked;
        }
      }
    }

    // Update state labels
    for (const el of this.shadowRoot.querySelectorAll("[data-state-label]")) {
      const eid = el.dataset.stateLabel;
      const st = hass.states[eid]?.state;
      if (st === "on") el.textContent = cs ? "Zapnuto" : "On";
      else if (st === "off") el.textContent = cs ? "Vypnuto" : "Off";
      else el.textContent = st || "--";
    }

    // Season badge
    const seasonBadge = this.shadowRoot.querySelector("[data-season-badge]");
    if (seasonBadge) {
      const dryAttrs =
        hass.states[this._config.dry_run_entity || DEFAULT_DRY_RUN_ENTITY]
          ?.attributes || {};
      const seasonEnt = this._config.season_entity || dryAttrs.season_entity;
      const on = hass.states[seasonEnt]?.state === "on";
      seasonBadge.className = `badge-circle ${on ? "blue" : ""}`;
    }

    // Holiday badges, subtitles, filled/bordered & scheduled tiles
    for (const hs of this.shadowRoot.querySelectorAll("[data-holiday-sub]")) {
      const eid = hs.dataset.holidaySub;
      hs.textContent = this._formatHolidaySubtitle(
        eid,
        hs.dataset.holidayFallback || "",
        cs
      );
    }
    for (const ht of this.shadowRoot.querySelectorAll("[data-holiday-tile]")) {
      const eid = ht.dataset.holidayTile;
      const st = hass.states[eid];
      const active = st?.state === "on";
      const scheduled = Boolean(st?.attributes?.holiday_scheduled);
      ht.classList.toggle("active", active);
      ht.classList.toggle("scheduled", !active && scheduled);
      const clr = ht.querySelector(`[data-holiday-clear="${eid}"]`);
      if (clr) {
        clr.classList.toggle("visible", active || scheduled);
        clr.textContent = cs ? "Vypnout" : "Off";
      }
    }

    // Switch rows
    for (const btn of this.shadowRoot.querySelectorAll("[data-switch-btn]")) {
      const eid = btn.dataset.switchBtn;
      const on = hass.states[eid]?.state === "on";
      btn.classList.toggle("on", on);
      const ic = this.shadowRoot.querySelector(`[data-switch-icon="${eid}"]`);
      if (ic) ic.classList.toggle("on", on);
    }

    // Simulated time selector (shown while dry-run is on)
    const simTimeRow = this.shadowRoot.querySelector("[data-sim-time-row]");
    if (simTimeRow) {
      const eid = simTimeRow.dataset.simTimeRow;
      const drySt = hass.states[eid];
      const isDryOn = drySt?.state === "on";
      simTimeRow.style.display = isDryOn ? "flex" : "none";
      const simHour = drySt?.attributes?.simulated_hour;
      const activeMode =
        simHour === null || simHour === undefined
          ? "auto"
          : simHour >= 21 || simHour < 7
            ? "night"
            : "day";
      for (const b of simTimeRow.querySelectorAll("[data-sim-time-btn]")) {
        const active = b.dataset.simTimeBtn === activeMode;
        b.style.background = active ? "#d4842a" : "transparent";
        b.style.color = active ? "#fff" : "#aaa";
      }
    }

    const buTile = this.shadowRoot.querySelector("[data-boiler-unavail-tile]");
    if (buTile) {
      const boilerEnt = buTile.dataset.boilerUnavailTile;
      const dryEnt = this._config.dry_run_entity || DEFAULT_DRY_RUN_ENTITY;
      const dryAttrs = hass.states[dryEnt]?.attributes || {};
      const boilerSt = boilerEnt ? hass.states[boilerEnt] : null;
      const isBoilerUnavail =
        Boolean(dryAttrs.boiler_unavailable ?? this._config.boiler_unavailable) ||
        (Boolean(boilerEnt) &&
          (!boilerSt ||
            boilerSt.state === "unavailable" ||
            boilerSt.state === "unknown"));
      buTile.style.display = isBoilerUnavail ? "flex" : "none";
    }

    // Boost tile state
    const boostTile = this.shadowRoot.querySelector("[data-boost-tile]");
    if (boostTile) {
      const vEnt = this._config.virtual_valve_entity || this._config.virtual_entity;
      const vAttrs = vEnt ? hass.states[vEnt]?.attributes || {} : {};
      const active = Boolean(vAttrs.boost_active);
      const indefinite = Boolean(
        active &&
          (vAttrs.boost_indefinite ||
            vAttrs.boost_until === null ||
            vAttrs.boost_until === undefined)
      );
      const rem = Math.max(
        1,
        Math.round(Number(vAttrs.boost_remaining_minutes || 0))
      );
      boostTile.classList.toggle("active", active);
      const bClear = boostTile.querySelector("[data-boost-clear]");
      if (bClear) {
        bClear.classList.toggle("visible", active);
        bClear.textContent = cs ? "Vypnout" : "Off";
      }
      const bTitle = boostTile.querySelector("[data-boost-title]");
      if (bTitle) {
        bTitle.textContent = active
          ? indefinite
            ? cs
              ? "Boost • Ručně"
              : "Boost • Manual"
            : cs
              ? `Boost • ${rem} min`
              : `Boost • ${rem}m`
          : "Boost";
      }
      const bSub = boostTile.querySelector("[data-boost-sub]");
      if (bSub) {
        bSub.textContent = active
          ? indefinite
            ? cs
              ? "Bez limitu • klepnutím upravíte"
              : "No timer • tap to change"
            : cs
              ? "Aktivní • klepnutím upravíte"
              : "Active • tap to change"
          : cs
            ? "30m / 1h / 2h / ručně"
            : "30m / 1h / 2h / manual";
      }
    }
  }
}

if (!customElements.get("zonetherm-popup-dialog")) {
  customElements.define("zonetherm-popup-dialog", ZoneThermPopupDialog);
}

function openZoneThermPopup(mode, config, hass) {
  if (typeof document === "undefined") return;
  if (window.__zoneThermActivePopup) {
    window.__zoneThermActivePopup.close();
  }
  const dlg = document.createElement("zonetherm-popup-dialog");
  window.__zoneThermActivePopup = dlg;
  document.body.appendChild(dlg);
  dlg.open(mode, config, hass);
}

function syncActivePopupHass(hass) {
  if (
    typeof window !== "undefined" &&
    window.__zoneThermActivePopup &&
    window.__zoneThermActivePopup.isConnected
  ) {
    window.__zoneThermActivePopup.hass = hass;
  }
}

class HeatingScheduleCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...(config || {}) };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
  }

  _render() {
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
    }
    const cfg = this._config || {};
    this.shadowRoot.innerHTML = `
      <style>
        .ed { display: flex; flex-direction: column; gap: 10px; padding: 8px 0; }
        label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--primary-text-color); }
        input { padding: 8px 10px; border-radius: 8px; border: 1px solid var(--divider-color, #444); background: var(--card-background-color, #1e1e1e); color: var(--primary-text-color, #fff); }
      </style>
      <div class="ed">
        <label>
          Title (optional)
          <input id="title" type="text" value="${escapeHtml(cfg.title || "")}" placeholder="Weekly Heating Schedule" />
        </label>
      </div>
    `;
    const input = this.shadowRoot.getElementById("title");
    input?.addEventListener("input", (ev) => {
      const next = {
        type: "custom:heating-schedule-card",
        ...(this._config || {}),
        title: ev.target.value,
      };
      this._config = next;
      this.dispatchEvent(
        new CustomEvent("config-changed", {
          detail: { config: next },
          bubbles: true,
          composed: true,
        })
      );
    });
  }
}

class HeatingScheduleCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._hass = null;
    this._layout = null;
    this._fetching = false;
    this._lastSig = null;
    this._onLayoutUpdated = (ev) => {
      if (ev?.detail) {
        this._layout = ev.detail;
        this._renderEditor();
      }
    };
  }

  static getConfigElement() {
    return document.createElement("heating-schedule-card-editor");
  }

  static getStubConfig() {
    return {};
  }

  connectedCallback() {
    window.addEventListener("zonetherm-layout-updated", this._onLayoutUpdated);
  }

  disconnectedCallback() {
    window.removeEventListener(
      "zonetherm-layout-updated",
      this._onLayoutUpdated
    );
  }

  setConfig(config) {
    this._config = { ...(config || {}) };
    this._ensureDom();
    this._renderEditor();
  }

  set hass(hass) {
    const prevCs = this._hass ? isCzech(this._hass) : null;
    this._hass = hass;
    this._ensureDom();
    const sig = getZoneThermSig(hass);
    if ((!this._layout || (sig && sig !== this._lastSig)) && !this._fetching) {
      this._lastSig = sig;
      this._fetchLayout();
    } else if (prevCs !== null && prevCs !== isCzech(hass)) {
      this._renderEditor();
    }
  }

  getCardSize() {
    return 5;
  }

  _ensureDom() {
    if (this._domReady) return;
    this._domReady = true;
    this.shadowRoot.innerHTML = `
      <style>
        ha-card {
          background: #1c1c1c;
          color: #ffffff;
          border-radius: 20px;
          padding: 16px;
          border: 1px solid rgba(255, 255, 255, 0.08);
        }
        .hs-head {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 10px;
          margin-bottom: 12px;
        }
        .hs-title-wrap {
          display: flex;
          align-items: center;
          gap: 10px;
        }
        .hs-icon {
          width: 34px;
          height: 34px;
          border-radius: 50%;
          display: flex;
          align-items: center;
          justify-content: center;
          background: rgba(212, 132, 42, 0.16);
          color: #ffb74d;
        }
        .hs-title {
          font-size: 16px;
          font-weight: 600;
          color: #ffffff;
        }
        ${WEEKLY_SCHEDULE_STYLES}
      </style>
      <ha-card>
        <div class="hs-head">
          <div class="hs-title-wrap">
            <div class="hs-icon"><ha-icon icon="mdi:calendar-clock"></ha-icon></div>
            <div class="hs-title"></div>
          </div>
        </div>
        <div class="hs-body"></div>
      </ha-card>
    `;
  }

  async _fetchLayout() {
    if (!this._hass || this._fetching) return;
    this._fetching = true;
    try {
      this._layout = await this._hass.callWS({
        type: "zonetherm/dashboard_config",
      });
      this._renderEditor();
    } catch (_err) {
      // Keep previous layout on transient error
    } finally {
      this._fetching = false;
    }
  }

  _renderEditor() {
    if (!this._domReady) return;
    const cs = isCzech(this._hass);
    const titleEl = this.shadowRoot.querySelector(".hs-title");
    const bodyEl = this.shadowRoot.querySelector(".hs-body");
    if (!titleEl || !bodyEl) return;
    titleEl.textContent =
      this._config.title ||
      (cs ? "Týdenní kalendář topení" : "Weekly Heating Calendar");
    if (!this._layout) {
      bodyEl.innerHTML = `<div class="ws-summary">${cs ? "Načítání kalendáře…" : "Loading schedule…"}</div>`;
      return;
    }
    renderWeeklyScheduleEditor(bodyEl, {
      hass: this._hass,
      shadowRoot: this.shadowRoot,
      layout: this._layout,
      initialScope: this._config.scope,
      initialTargetId: this._config.target_id,
      onSaved: (nextLayout) => {
        this._layout = nextLayout;
      },
    });
  }
}

if (!customElements.get("zonetherm-pill-card-editor")) {
  customElements.define("zonetherm-pill-card-editor", HeatingPillCardEditor);
}
if (!customElements.get("zonetherm-pill-card")) {
  customElements.define("zonetherm-pill-card", HeatingPillCard);
}
if (!customElements.get("zonetherm-header-card-editor")) {
  customElements.define("zonetherm-header-card-editor", HeatingHeaderCardEditor);
}
if (!customElements.get("zonetherm-header-card")) {
  customElements.define("zonetherm-header-card", HeatingHeaderCard);
}
if (!customElements.get("zonetherm-overview-card-editor")) {
  customElements.define(
    "zonetherm-overview-card-editor",
    ZoneThermOverviewCardEditor
  );
}
if (!customElements.get("zonetherm-overview-card")) {
  customElements.define("zonetherm-overview-card", ZoneThermOverviewCard);
}
if (!customElements.get("heating-schedule-card-editor")) {
  customElements.define(
    "heating-schedule-card-editor",
    HeatingScheduleCardEditor
  );
}
if (!customElements.get("heating-schedule-card")) {
  customElements.define("heating-schedule-card", HeatingScheduleCard);
}

// Keep Home Assistant's existing window.customCards array reference intact
// because HA's frontend module captures `const customCards = window.customCards`.
window.customCards = window.customCards || [];
const registerCardMeta = (type, name, description) => {
  if (!window.customCards.some((card) => card && card.type === type)) {
    window.customCards.push({ type, name, description, preview: true });
  }
};
registerCardMeta(
  "zonetherm-overview-card",
  "ZoneTherm Heating Overview",
  "Auto-populated dashboard card with boiler header, apartment sections, and all configured room cards."
);
registerCardMeta(
  "heating-schedule-card",
  "ZoneTherm Weekly Schedule",
  "Interactive 30-minute Comfort/Eco weekly calendar editor for House, Apartment, or Room levels."
);
