# ZoneTherm

**ZoneTherm** is a Home Assistant custom integration for intelligent multi-zone radiator heating control featuring proportional TRV valve balancing, hysteresis-based boiler switching, ventilation detection, overnight predictive pre-warming, a custom 30-minute Comfort/Eco weekly schedule, mobile notifications for iOS and Android, and bundled dark-mode Lovelace cards.

## Features

- **Proportional Valve Balancing:** Computes relative heating demand across all rooms using per-zone thermal response coefficients (`25–95 %` in `5 %` steps) and optional minimum total valve flow protection.
- **Boiler Control & Short-Cycling Guard:** Starts the boiler only when at least `rooms_threshold` rooms request heat (`current < target - delta_on`) after a `15 s` TRV travel delay, with configurable min-run, cooldown, and failsafe heartbeat modes.
- **Multi-Level 30-Minute Weekly Schedule:** Run one shared **Whole House** Comfort/Eco calendar, configure per-apartment or per-room calendars (**Apartment** mode), or bind external Home Assistant `schedule` / `calendar` / helper entities per room (**External** mode).
- **Apartments, Room Modes & Auto-Learn:** Group rooms into apartments, choose per-room temperature inheritance (`apartment`, `room`, or `custom`), and optionally let ZoneTherm auto-calibrate heating coefficients and night heat-loss rates.
- **Overnight Predictive Pre-Warming & Night Lock:** Uses weather forecasts or outdoor sensors to estimate overnight cooling and quietly holds valves during each apartment's night window.
- **Window & Ventilation Detection:** Supports temperature-drop detection, window/door binary sensors, and post-ventilation settling delays.
- **Boost, Holiday & Anti-Freeze:** Quick-heat room boost (`30m` / `1h` / `2h` / `manual`), scheduled apartment/room holidays, off-season valve exercise (`anti-seize`), and `Anti-Freeze` protection.
- **Mobile Notifications (iOS & Android):** In-UI notification settings (`House` vs `Apartment` scope) with HA `person.*` auto-discovery (`mobile_app_*`), per-apartment live heating timers (`chronometer` + `live_update`), bundled hardware warnings (low TRV battery `<= 20 %`, offline sensors/TRVs), and critical `Anti-Freeze` alerts.
- **Bundled Lovelace Cards:** Automatically serves and registers `custom:zonetherm-overview-card` (auto-populated overview with header control center, apartment sections, and room pill cards) and `custom:heating-schedule-card` (interactive drag-paint weekly schedule editor).

## Installation (HACS Custom Repository)

1. Open **HACS** in Home Assistant.
2. Navigate to **Integrations** → **⋮** → **Custom repositories**.
3. Add `https://github.com/Def4W1n/HA-ZoneTherm` with category **Integration**.
4. Install **ZoneTherm** and restart Home Assistant.

## Configuration

1. Go to **Settings** → **Devices & Services** → **Add Integration** → **ZoneTherm**.
2. Choose your weekly schedule level (**House**, **Apartment**, or **External**) and configure system entities (boiler switch, optional heating season toggle, mode selector, weather / outdoor temperature sensor).
3. Create **Apartments** and add **Rooms** (including primary/secondary TRVs, optional TRV battery sensors, window sensors, and icons/presets).
4. Add **`ZoneTherm Heating Overview`** (`custom:zonetherm-overview-card`) to any dashboard.
5. Start safely in **Simulation Mode (`switch.zonetherm_dry_run` = ON)**, verify everything, and turn Simulation Mode off when ready for live boiler & TRV control.
