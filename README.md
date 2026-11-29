# ZoneTherm

> 🇨🇿 [Kompletní český průvodce krok za krokem](docs/SETUP_GUIDE_CS.md)

Smart multi-room radiator heating for Home Assistant. Instead of heating the whole house at full blast because one room is cold, ZoneTherm balances every radiator valve (`TRV`), fires the boiler only when needed, pauses heating for open windows, respects overnight quiet hours, and ships with an auto-populated dashboard card and mobile notifications.

---

## Quick Overview (TL;DR)

1. **Prepare in HA:** a boiler switch (`switch.*`), plus a temperature sensor (`sensor.*`) and TRV valve position entity (`number.*`, `0–100 %`) per room. *(Don't create helper entities for season, holiday mode, or schedules — ZoneTherm creates them automatically.)*
2. **Install via HACS** using custom repository `https://github.com/Def4W1n/HA-ZoneTherm`, then restart Home Assistant.
3. **Run the setup wizard** — sensible defaults are pre-filled, and **Simulation Mode (Dry Run)** starts **ON** for safe testing.
4. **Add `ZoneTherm Heating Overview`** to your dashboard — zero YAML needed.
5. **Verify the calculations**, then toggle **Simulation Mode OFF** directly on the card header. Done!

---

## Before You Install: Prerequisites in Home Assistant

| Requirement | Entity Domain | Notes |
| :--- | :--- | :--- |
| **Boiler / Heat Source** | `switch.*` | Switch or relay turning your heating source ON/OFF. |
| **Room Temperature** | `sensor.*` | Current ambient temperature sensor for each room. |
| **TRV Valve Control** | `number.*` (`0–100 %`) | Valve opening percentage entity. Rooms can also have a secondary valve. |
| **Optional Extras** | `binary_sensor.*`, `weather.*` | Window/door sensors, weather forecast, or outdoor temperature sensor. |

> [!TIP]
> **Skip manual helpers.** Built-in entities handle heating season (`switch.zonetherm_heating_season`), apartment/room holiday switches, target temperature sliders, and 30-minute weekly schedules automatically.

---

## 1. Installation via HACS

1. Open **HACS → Integrations**.
2. Click **⋮** (top right) → **Custom repositories**.
3. Enter `https://github.com/Def4W1n/HA-ZoneTherm`, select category **Integration**, and click **Add**.
4. Search for **ZoneTherm**, click **Download**, and **restart Home Assistant**.

---

## 2. Setup Wizard (Step-by-Step in Exact UI Order)

Go to **Settings → Devices & Services → Add Integration → ZoneTherm**.

### Step 1: Global Settings
The first screen is grouped into sections. **The first three are expanded** for initial setup; the rest stay collapsed with tested defaults.

#### A. Boiler & Operation Mode
| Field | Default | What to set |
| :--- | :--- | :--- |
| **Boiler / Heat Source Switch** | *required* | Select the `switch.*` controlling your boiler or heat pump. |
| **Boiler Relay Mode** | `Standard` | Keep `Standard` (sends ON/OFF on state change). Choose `Failsafe / Watchdog` only if your relay shuts itself off unless periodically refreshed. |
| **Failsafe Keep-Alive Interval** | `3 min` (`1–30`) | Used only with `Failsafe`: how often to re-send ON while heating. |
| **Simulation Mode (Dry Run)** | `ON` | **Keep ON to start!** ZoneTherm computes all targets and valve positions on the card and in logs without moving real TRVs or firing the boiler. |

#### B. Heating Season
| Field | Default | What to set |
| :--- | :--- | :--- |
| **Heating Season Control** | `ZoneTherm built-in switch` | Creates `switch.zonetherm_heating_season` (defaults ON, no manual helper needed). When turned OFF (summer), the boiler stays off and valves open to `100 %`. |
| **External Heating Season Switch** | *empty* | Fill only if you selected `Custom HA switch / automation` (`input_boolean.*`). |

#### C. Comfort/Eco Weekly Schedule Level
Choose how granularly you want to schedule **Comfort** vs. **Eco** time blocks:

- **`House`** *(default)* — one shared weekly schedule for everything. Fastest setup if the whole home follows the same daily routine.
- **`Apartment`** — separate weekly schedules per apartment, or per room inside each apartment *(also great for a single house where e.g. the bathroom should heat differently from bedrooms)*.
- **`External`** — skip built-in schedules and bind your own global `input_select` or per-room `schedule`/`calendar`/`input_boolean` helpers.

> [!NOTE]
> **Next screen (depending on your choice above):**
> - **House:** displays **House Weekly Comfort/Eco Schedule (30-min intervals)** (e.g. `06:00-08:30, 16:00-22:00`). No need to type ranges manually — click **Submit** and paint them visually with your mouse on the dashboard card later!
> - **External:** lets you optionally link an `input_select` mode switch (`Comfort` / `Eco`).

#### D. Collapsed Global Sections (Top-to-Bottom UI Order)

| Section | Fields & Defaults | What it does / when to touch it |
| :--- | :--- | :--- |
| **Weather & Outdoor Temperature** | `weather.*`, `sensor.*` *(empty)* | Recommended (e.g. `Met.no`). Helps overnight pre-warming estimate heat loss from outdoor conditions. |
| **Control Cycle** | `Cycle Interval` = **`3 min`** (`1–60`) | Periodic evaluation timer. ZoneTherm also reacts **instantly** to room temperature updates, window state changes, target edits, mode/season switches, boiler changes, and 30-min schedule boundaries. |
| **Thermal Model & Auto-Learn** | `Auto-Learn` = **`ON`** | Continuously calibrates each room's heating speed and overnight heat loss from real cycles. Manual thermal inputs stay hidden/locked while enabled. |
| **Ventilation Behavior** | `Temp Drop` = **`0.3 °C`**<br>`Post-Ventilation Delay` = **`3 min`** | Sharp drop recalculates valves when using temp-drop mode. Delay keeps valves closed after closing a window until room air settles. |
| **Boiler Switching & Hysteresis** | `Start Hysteresis` = **`0.2 °C`**<br>`Stop Hysteresis` = **`0.0 °C`**<br>`Min Active Zones` = **`3`** | Rooms request heat at `0.2 °C` below target and clear at target (`0.0 °C`). Boiler fires once at least N zones call for heat (*Boost* and *Anti-Freeze* bypass this quorum). Synced live with `number.zonetherm_*` entities. |
| **Boiler Protection** | `Min Run` = **`0 min`**<br>`Min Pause` = **`0 min`**<br>`Min Total Valve Open` = **`100 %`** | Prevents short-cycling and dead-heading the pump. `100 %` ensures combined TRV openings equal at least one full radiator while the boiler runs (`0` = off). |
| **Valve Exercise & Freeze Protection** | `Off-Season Exercise` = **`ON`**<br>`Anti-Freeze` = **`OFF`**<br>`Threshold` = **`7.0 °C`** | Exercises valves every **Sunday at 10:00** for 2 min (`100 % → 0 % → 100 %`) during summer. Enabling `Anti-Freeze` heats any room below threshold (`+1.0 °C` stop hysteresis) **even in summer, holiday, or open-window state**. |
| **Mobile Notifications** | *(wizard info notice)* | Configure recipients right after creating apartments and rooms — click the **bell icon 🔔** on the overview card or open integration **Configure**. |

---

### Step 2: Apartments
Create logical groups (e.g. *My Home*, *Downstairs*, *Upstairs*) sharing default temperatures, overnight quiet window, and an apartment holiday switch (`switch.zonetherm_<id>_holiday_mode`).

| Field | Default | Description |
| :--- | :--- | :--- |
| **Apartment Name** | *required* | Display name (e.g. `Main Apartment`, `Ground Floor`). *(Leave empty on repeat passes to skip adding more.)* |
| **Apartment Icon** | `mdi:home` | Optional entity/card icon. |
| **Default Comfort Target** | `21.0 °C` | Comfort target shared by rooms set to `By Apartment`. |
| **Default Eco Target** | `18.0 °C` | Eco/Holiday target shared by rooms set to `By Apartment`. |
| **Apartment Comfort/Eco Schedule** | `Shared Apartment Schedule` | *Shown only when Step 1 is set to `Apartment`.* Choose one shared schedule for this apartment *(configured on the next screen)* or individual per-room schedules. |
| **Overnight Start / End** | `21:00` – `07:00` | Overnight quiet window used by TRV night lock and morning pre-warming. |
| **Add Another Apartment** | `OFF` | Tick to create another apartment/floor before adding rooms. |

---

### Step 3: Rooms
Right after saving apartments, click **Add a room to an apartment** and add each room:

#### A. Room & Hardware (expanded)
| Field | Required | Description |
| :--- | :--- | :--- |
| **Target Apartment** | when 2+ apts | Which apartment owns this room. |
| **Zone Name** | ✅ | Preset name (Living Room, Bedroom, Bathroom…) with automatic icon, or any custom name. |
| **Room Icon** | optional | Overrides the preset icon. |
| **Room Temperature Sensor** | ✅ | Ambient `sensor.*` for this room. |
| **Primary TRV Valve** | ✅ | Valve opening entity (`number.*`, `0–100 %`). |
| **Primary Valve Battery** | optional | Battery `sensor.*` (if omitted, ZoneTherm tries auto-discovery on the same device). |
| **Secondary TRV Valve & Battery** | optional | For rooms with two radiators controlled together. |
| **Temperature Control Mode** | ✅ (`By Apartment`) | • **By Apartment** — inherits apartment Comfort/Eco temperatures.<br>• **By Room** — next step sets standalone sliders per room.<br>• **External (custom HA entities)** — next step binds your own `input_number`/`number` helpers + fallback targets. |
| **External Comfort/Eco Schedule** | optional *(in `External` schedule mode)* | Your own `schedule`, `calendar`, `input_boolean`, `switch`, or `input_select` (`on`/`Comfort` = Comfort, else Eco). |

#### B. Collapsed Room Sections
- **Thermal Response & Night Lock:**
  - **Enable Overnight Quiet Lock & Pre-Warming** (`ON`): positions valves predictively at night start and locks TRV motors overnight so bedrooms stay silent (disable in living spaces if quiet motors don't matter).
  - **Heating Coefficient (`1.0`)** and **Night Loss Rate (`0.15 °C/h`)**: shown only when global `Auto-Learn` is OFF.
- **Ventilation & Dashboard:**
  - **Ventilation Mode:** `Recalculate on temp drop` *(default)* / `Window sensors` *(closes TRV immediately while open and waits post-ventilation delay)* / `Off`.
  - **Window / Door Sensors:** any number (`0 to X`) of `binary_sensor.*` entities.
  - **External Chart URL:** optional link (e.g. Grafana or HA history view) accessible from the room card popup.
- **Room Weekly Schedule:** shown only when global schedule is `Apartment` and apartment schedule is `Per Room`. You can leave it as-is and edit it visually on the dashboard later.

> When all rooms are added, click **Finish setup**.

---

## 3. Dashboard Cards & Daily Control

ZoneTherm registers two Lovelace cards automatically — **no YAML required**:

1. **`ZoneTherm Heating Overview`** *(main overview card — recommended)*
   - Open any dashboard → **Edit → + Add Card → `ZoneTherm Heating Overview` → Save**.
   - Optional card editor settings let you filter to a single apartment (`Scope`), customize the title, or hide the header / section headings.
   - **Built-in controls on the card:**
     - **Top Header Bar:** boiler & total valve status, **Simulation Mode (Dry Run)** toggle, **Heating Season** toggle, **Schedule** editor button, and **bell icon 🔔** for mobile notifications.
     - **Apartment Header:** apartment **Holiday** toggle and shared Comfort/Eco controls *(according to mode)*.
     - **Room Cards:** live vs. target temperature, TRV %, open-window / low-battery badges, quick target adjustments, **Boost**, per-room **Holiday** switch, and weekly schedule / chart access.
2. **`ZoneTherm Weekly Schedule`** *(standalone calendar card)*
   - Useful if you want the 30-minute drag-and-click Comfort/Eco grid embedded directly on another dashboard view.

---

## 4. Mobile Notifications (via Bell Icon 🔔)

Click the **bell icon 🔔** on the card header (or open **Settings → Devices & Services → ZoneTherm → Configure → Mobile Notifications**):

- Configure rules once for the whole **House** or separately per **Apartment**.
- Pick **People** (`person.*`) or **Mobile App Devices** (`notify.mobile_app_*`) and choose which categories they receive:
  1. **Live Heating:** active-heating notification with live `chronometer` timer, dashboard tap action, and automatic dismissal once the apartment's valves close.
  2. **Warnings:** batched alert for low TRV batteries (`≤ 20 %`) or `unavailable`/`unknown` TRV, temperature, or window sensors.
  3. **Critical Alerts:** `Anti-Freeze` activation alert (breaks through silent/DND focus modes).

---

## 5. Switching to Live Heating

1. Let ZoneTherm run briefly with **Simulation Mode (`Dry Run = ON`)**.
2. Watch calculated valve positions and boiler demand on the card — test opening a window, enabling **Boost**, or toggling **Holiday** to verify everything behaves as expected.
3. Once confident, toggle **Simulation Mode OFF** directly on the card header (or in integration **Configure**). ZoneTherm is now heating live!

---

## Entity Reference & Quick FAQ

- **Where do I change things later?**
  - **Daily targets, holiday, season, schedules, Boost, notifications:** directly on `ZoneTherm Heating Overview`.
  - **Adding apartments/rooms or editing hardware/thresholds:** **Settings → Devices & Services → ZoneTherm**.
- **Core auto-created entities:**
  - `switch.zonetherm_dry_run` *(simulation toggle)*
  - `switch.zonetherm_heating_season` *(built-in winter/summer toggle)*
  - `switch.zonetherm_<apt_id>_holiday_mode` & `switch.zonetherm_<zone_id>_holiday_mode` *(holiday switches)*
  - `number.zonetherm_delta_on`, `number.zonetherm_delta_off`, `number.zonetherm_rooms_threshold` *(live hysteresis & boiler quorum)*
