# ZoneTherm (`ha-smart-zone-heating`) – Živá dokumentace projektu

## Účel projektu
**ZoneTherm** (`domain: zonetherm`) je vlastní integrace (custom component) pro **Home Assistant** distribuovaná přes **HACS**, která zajišťuje chytré vícezónové řízení vytápění – koordinaci termostatických radiátorových hlavic (TRV) a spínání kotle napříč celým domem i oddělenými byty.

## Tech stack a ověřování
- **Backend:** Python `>=3.12`, Home Assistant (`http`, `lovelace`, volitelně `recorder` v `after_dependencies`), `voluptuous` (`pyproject.toml`, `manifest.json`).
- **Frontend:** Čistý ES modul Web Components + Shadow DOM bez build kroku (`custom_components/zonetherm/frontend/zonetherm-cards.js`, aktuálně `FRONTEND_VERSION = "0.34.9"`).
- **Testy a CI:** `.venv/bin/pytest -v` (`pytest-homeassistant-custom-component`, `tests/test_heating_logic.py` – 62 testů), `node --check custom_components/zonetherm/frontend/zonetherm-cards.js`, GitHub Actions (`.github/workflows/validate.yml`, `release.yml`).
- **Uživatelská dokumentace:** `README.md` (EN), `docs/SETUP_GUIDE_CS.md` (CS), roadmapa v `TODO.md`.

## Struktura složek a hlavních souborů
```text
custom_components/zonetherm/
├── __init__.py          # Entry setup, migrace v1->v2->v3 a registrace HA služeb
├── const.py             # Konstanty, limity a sdílená detekce baterií (TRV + teploměr)
├── coordinator.py       # Jádro regulace (ZoneThermCoordinator, HeatingData, ZoneRuntimeState)
├── config_flow.py       # UI průvodce (Hub -> Byt -> Subentry Místnost) + options flow
├── schedule.py          # Týdenní 30min rozvrhy (apartment / room)
├── notifications.py     # Mobilní notifikace iOS/Android (live topení, varování, Anti-Freeze)
├── diagnostics.py       # Diagnostický export s redakcí a 48h historií z Recorderu
├── frontend.py          # Statická registrace JS, build_dashboard_layout, WebSocket API
├── frontend/zonetherm-cards.js  # Vlastní karty + popup dialogy (24h graf s reálnou/simulovanou polohou TRV)
├── binary_sensor.py / button.py / number.py / sensor.py / switch.py  # HA entity
└── strings.json + translations/{cs,en}.json
tests/
├── conftest.py
└── test_heating_logic.py
```

## Klíčová architektonická rozhodnutí
1. **Konfigurační hierarchie:** Jeden globální Hub (`ENTRY_TYPE_GLOBAL`), N kontejnerů bytů (`ENTRY_TYPE_APARTMENT`) a podpoložky místností (`SUBENTRY_TYPE_ROOM`), `ConfigFlow.VERSION = 3` (migrace `v2 → v3` převádí starší globální/externí volby na byty a místnosti). Byt je nejvyšší jednotkou týdenního kalendáře (`Comfort`/`Eco`) i sdílených teplot; každá místnost volí nezávisle `temp_control_mode` (`apartment`/`room`) a `room_schedule_mode` (`apartment`/`room`). Všechny entries sdílejí jedinou instanci `ZoneThermCoordinator` v `hass.data[DOMAIN]["coordinator"]`.
2. **Bezpečnost a regulace kotle:** Proporcionální výpočet otevření TRV z teplotního deficitu, `heating_coefficient` a minima škály `full_open_demand`, udržovací otevření po dotopení i u zón kolem cíle při startu kotle (`maintenance_valve_position`, rozsah `0–40 %`, krok `1 %`, globální výchozí `15 %` s volitelným individuálním přepsáním na úrovni místnosti, navázané na `hungry`/`delta_off`, bez zavírání na `0 %` při vypnutí kotle) s horní pojistkou přetopení (`day_overheat_offset`) a hysterezí `delta_on`, kvórum zón (`rooms_threshold`), zpoždění startu, anti-short-cycling (`boiler_hold_reason`), doběh čerpadla po vypnutí kotle (`boiler_cooldown_minutes`, výchozí `3 min`, s ochranou průtoku i odkladem nočního zavírání), ochrana minimálního průtoku (`flow_protection_active`), `failsafe` heartbeat, mimosezónní `anti_seize`, zimní `anti_freeze`, simulační režim (`dry_run`) a diagnostika výpadku kotle (`boiler_unavailable`).
3. **Noční predikce, dohled nad TRV a adaptivní učení:** Predikce ranní teploty z hodinové předpovědi počasí nebo venkovního čidla, noční tichý zámek ventilů (`night_lock_enabled`, při dovolené přeskočen, s předběžným započtením `min_total_valve_open` při nenulové ranní poptávce a prioritním otevíráním odemčených zón v `flow_safeguard`) s nastavitelnou pojistkou přetopení nad `Comfort` (`night_overheat_offset`) a návratem ranní polohy po vypnutí topení, jednotná kontrola doručení cílové polohy TRV (`_desired_zone_valves`, tolerance `TRV_POSITION_TOLERANCE`) v každém řídicím cyklu pro den i noc s rozestupem příkazů (`TRV_COMMAND_DELAY_SECONDS`), volitelné automatické kalibrování `heating_coefficient`, `night_loss_rate` a per-room udržovací polohy ventilu `maintenance_valve_position` (`0–40 %` včetně stažení až na `0 %`, po 15min usazení a 30min čistém okně či při `day_overheat`/`hungry`, se zámkem editace při zapnutém `auto_learn_enabled`).
4. **Větrání a dovolená:** Detekce otevřeného okna (senzorem nebo poklesem teploty + post-ventilační prodlevou) a plánované dovolené (`set_holiday`) na úrovni bytu i místnosti.
5. **Sdílená detekce baterií a notifikace:** `resolve_zone_battery_entities()` automaticky hledá baterie TRV ventilů i teploměru (`temp_battery_entity`) podle zařízení v registru entit (s deduplikací při sdíleném zařízení) pro karty i mobilní varování (`<= 20 %`, kriticky `<= 10 %`, zrušení `>= 25 %`).

## Hlavní datové modely a entity
- **`HeatingData`** (`coordinator.py`): `zones`, `avg_night_outdoor_temp`, `outdoor_factor`, `boiler_hold_reason`, `boiler_hold_remaining_seconds`, `boiler_cooldown_active`, `boiler_cooldown_remaining_seconds`, `boiler_unavailable`, `flow_protection_active`, `total_valve_open_percent`, `auto_learn_enabled`, `anti_freeze_active`, `house_mode`.
- **`ZoneRuntimeState`** (`coordinator.py`): `zone_id`, `name`, `virtual_valve`, `hungry`, `predicted_morning_temp`, `current_temp`, `target_temp`, `night_lock_enabled`, `night_lock_active`, `ventilation_mode`, `window_open`, `post_ventilation_active`, `post_ventilation_until`, `sensor_disconnected`, `trv_unavailable`, `window_sensor_unavailable`, `flow_protection_active`, `maintaining_temp`, `boost_active`, `boost_remaining_minutes`, `boost_until`, `boost_indefinite`, `anti_freeze_active`, `holiday_active`, `holiday_scope`, `want_heat`, `active_mode`, `learning_samples_loss`, `learning_samples_heat`, `learning_samples_maint`, `last_learned_at`.
- **Vystavené HA entity:** `sensor.zonetherm_<zone>_virtual_valve`, `sensor.zonetherm_<zone>_predicted_morning_temp`, `sensor.zonetherm_<zone>_target_temp` (s hodinovým `force_update` zápisem pro Grafanu/InfluxDB), `binary_sensor.zonetherm_<zone>_hungry`, `button.zonetherm_<zone>_boost`, `switch.zonetherm_dry_run`, `switch.zonetherm_heating_season`, `switch.zonetherm_<id>_holiday_mode`, `number.zonetherm_*` (včetně `number.zonetherm_<zone>_maintenance_valve_position`).
- **Lovelace karty:** `custom:zonetherm-overview-card` (v záhlaví každého bytu informační odznak `Comfort/Eco` + ikony místností s vlastním rozvrhem při odchylce; v roztaženém grafu místnosti možnost zobrazit více místností **Pod sebou** se synchronizovanou osou i kurzorem nebo v režimu **Porovnání** v jednom grafu, plus posun a zoom v čase `6 h – 7 d` včetně šipek `←`/`→`), `custom:zonetherm-header-card` (stavová pilulka `Topí`/`Vypnuto`/`Letní režim`/`Kotel nedostupný`/`Ochrana proti mrazu` bez celodomovního `Comfort/Eco` a bez samostatné ikony sezóny, vpravo volitelný pill venkovní teploty a `SIMULACE`), `custom:zonetherm-pill-card`, `custom:heating-schedule-card` (napojené na WebSocket `zonetherm/dashboard_config`).
