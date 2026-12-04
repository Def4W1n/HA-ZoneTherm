# ZoneTherm – TODO a roadmapa projektu

> Přehled dalších kroků od prvního produkčního nasazení po pokročilé funkce a úklid kódu.

---

## 1. Produkční nasazení a reálné testy *(nejvyšší priorita)*
- [x] **Pushnout repozitář na GitHub** (komplet `Def4W1n/HA-ZoneTherm`, release `v0.1.1`)
- [x] **Přidat integraci na produkci přes HACS (Vlastní úložiště)** a projít prvotní konfiguraci
- [ ] **Ověřit mobilní notifikace na reálných telefonech (iOS & Android):**
  - [ ] Automatické napárování `person.*` → `notify.mobile_app_*` v Ovládacím centru
  - [ ] Živé topení (`chronometer` + otevření dashboardu po tapnutí + okamžité smazání pro byt po zavření hlavic)
  - [ ] Sdružené varování (nízká baterie `<= 20 %`, nedostupná TRV / teploměr / okenní senzor / kotel)
  - [ ] Kritická výstraha při simulaci/aktivaci `Anti-Freeze` (obejití tichého režimu)
  - [ ] Doplnit do `Anti-Freeze` notifikace upozornění na otevřené okno (když ochrana proti mrazu naběhne při otevřeném okně, upozornit v kritické notifikaci konkrétně na otevřené okno v dané místnosti)
- [ ] **Potlačit falešná upozornění na nedostupnost po restartu HA:**
  - [ ] Vyřešit upozornění na nedostupnost (`TRV` / teploměr / okenní senzor / kotel), která chodí po restartu Home Assistanta před naběhnutím entit a integrací (např. startovní grace perioda)
- [ ] **Ověření chodu v simulaci (`Dry Run`)** na produkčních datech z reálných senzorů
- [ ] **Ostré spuštění bez simulace** a kontrola reálného dojezdu TRV ventilů a spínání kotle

---

## 2. Propojení s ekosystémem Home Assistant *(inspirace z `versatile_thermostat`)*
- [ ] **Standardní `climate` entita pro každou místnost:**
  - [ ] Vystavit zóny i jako `climate.zonetherm_*` (pro Apple HomeKit, Google Home, Siri a nativní termostatové karty)
  - [ ] Obousměrná synchronizace cílových teplot a režimů (Boost / Holiday / Comfort / Eco)
- [ ] **Podpora přítomnosti / pohybu (Presence / Occupancy):**
  - [ ] Možnost navázat `person.*` nebo senzor pohybu na byt či místnost pro automatický útlum při nepřítomnosti
- [x] **Diagnostika nedostupného kotle:**
  - [x] Hlídání stavu `boiler_entity == unavailable/unknown` se zobrazením na hlavičce a zařazením do balíčku varování
- [x] **Varování baterií teploměrů:**
  - [x] Automatická detekce (i volitelné pole) baterie pokojového teploměru, zobrazení na kartě místnosti a zařazení slabé baterie (`≤ 20 %`) do sdružených varování v notifikacích
- [ ] **Podpora různých formátů ovládání otevření hlavice (TRV):**
  - [ ] Vyřešit hlavice, které nepoužívají standardní `number.*` v rozsahu `0–100 %` (např. jiný číselný rozsah `0–255` / `0–1` / vlastní `min`/`max`/`step`, invertované zavření vs. otevření, entity `valve.*` nebo hlavice bez přímého řízení otevření ventilu)
- [ ] **Podpora místností bez TRV hlavic (jen s teploměrem):**
  - [ ] Umožnit přidání místnosti jen se senzorem teploty bez povinné TRV entity (např. koupelna se žebříkem bez hlavice) — volitelně zobrazení na kartě, hlídání teploty / Anti-Freeze / případné započtení stálého průtoku pro `min_total_valve_open` (nebo čistě pasivní monitoring)

---

## 3. Pokročilé funkce a doladění podle provozu
- [ ] **Automatická topná sezóna podle venkovní teploty a počasí:**
  - [ ] Automatické přepínání léto/zima podle venkovního čidla / předpovědi (např. klouzavý průměr nad prahem + hystereze proti kolísání na jaře a na podzim) jako volba vedle vestavěného přepínače a externího helperu
  - [ ] Vyřešit výpadek externí entity sezóny (`season_on is None` → `unavailable`/`unknown`), např. dočasně podržet poslední známý stav nebo bezpečně odstavit kotel místo přeskočení řídicího cyklu
- [ ] **Vyhodnocení přesnosti Auto-Learn po prvních týdnech topení:**
  - [ ] Kontrola konvergence koeficientů náročnosti (`heating_coefficient`) a nočních tepelných ztrát (`night_loss_rate`)
- [x] **Chytré samoučící udržovací otevření hlavic (Auto-Learn Maintenance Opening):**
  - [x] Ruční individuální nastavení udržovací polohy ventilu pro každou místnost (`number.zonetherm_<zone>_maintenance_valve_position`, krok `1 %`, dědí globální výchozí hodnotu, zamčené při zapnutém Auto-Learn a odemčené v ručním režimu)
  - [x] Automatické přizpůsobení udržovací polohy TRV pro každou místnost podle reálného chování (řízené přepínačem `auto_learn_enabled`, rozsah `0–40 %`, 15min usazení + 30min okno, snížení při přetápění až na `0 %` a zvýšení při rychlém poklesu zpět do `hungry`)
- [ ] **Samoučící kompenzace tepelné setrvačnosti radiátorů (dojezd po vypnutí):**
  - [ ] Měřit průměrné doběhové přestřelení každé místnosti (~20 min po ukončení `hungry`/vypnutí kotle) a u poslední hladové zóny v cyklu ukončit ohřev o naučenou setrvačnost dřív, aby zbytkové teplo z radiátoru pokoj nepřetopilo
- [ ] **Domyslet logiku stropu podle deficitu (`full_open_demand`):**
  - [ ] Vyřešit chování a ladění `full_open_demand` v praxi: aktuálně omezuje jen výpočet `virtual_valve` (`scale = max(h_max, full_open_demand)`, výchozí `0,5`), přičemž fyzickou/simulovanou polohu může během chodu kotle stále držet vysoko předchozí zámek cyklu (hlavice otevřená na `80–95 %` z počátku cyklu se za chodu nepřivírá dolů) nebo `flow_safeguard` (`min_total_valve_open = 100 %`). Zvážit, zda se má strop počítat z čistého teplotního rozdílu (místo `deficit * coeff`), jak nastavit výchozí škálu a zda má při dotápění umožnit plynulejší přivření či jinou distribuci průtoku.
- [ ] **Rozšíření kalendáře v UI:**
  - [ ] Možnost kopírovat rozvrh mezi byty/místnostmi (nejen mezi dny v rámci jednoho rozvrhu)
- [x] **Zjednodušení úrovní týdenního kalendáře (`Byt / Místnost`):**
  - [x] Odstraněna úroveň domu (`house`), globální nastavení rozvrhu i externí automatizační entity (`mode_entity`, `external_schedule_entity`, `comfort/eco_temp_entity`, `custom`); byt je nejvyšší jednotkou rozvrhu i teplot a každá místnost si nezávisle volí *Podle bytu / Podle místnosti* (s migrací `v2 → v3`)
- [x] **Zpřehlednit ukazatel `Comfort / Eco` v UI podle bytů a místností:**
  - [x] Odstraněn celodomovní ukazatel `Comfort / Eco` z centrální pilulky hlavičky; v záhlaví každého bytu se zobrazuje jeho režim (`Comfort / Eco`) a za ním ikony + režim pouze u místností s vlastním kalendářem, které se od bytu aktuálně liší
- [ ] **Rozšířené statistiky chodu:**
  - [ ] Denní / týdenní souhrn doby sepnutí kotle a přehled nejčastějších důvodů přerušení (okno, průtok, min. pauza)
- [ ] **Chytré kvórum kotle a průtok při částečné dovolené:**
  - [ ] Vyřešit chování u více bytů/zón, kdy je část z nich na dovolené (sice dál hlídají Eco teplotu, ale méně často žádají o teplo) — např. automaticky snížit/přizpůsobit efektivní `rooms_threshold` podle počtu aktivních (nedovolenkových) zón a zvážit prioritu v `min_total_valve_open`
- [ ] **Vlastní cílová teplota pro dovolenou:**
  - [ ] Nastavení výchozí dovolenkové teploty pro byty (místo pevného přepnutí na `Eco`) s možností tuto teplotu přímo změnit v plánovači při zapnutí nebo naplánování dovolené
- [ ] **Noční tichý zámek na úrovni bytu:**
  - [ ] Umožnit vypnout/zapnout noční tichý zámek už přímo v nastavení bytu (aby se nemusel vypínat ručně v každé místnosti zvlášť, např. pro celé přízemí nebo obývací byt)

---

## 4. Refaktoring, úspora kontextu a příprava pro veřejné sdílení
- [ ] **Rozdělit velké monolitické soubory do menších modulů (kvůli přehlednosti i úspoře tokenů v dalších chatech):**
  - [ ] Rozdělit [`tests/test_heating_logic.py`](tests/test_heating_logic.py) (5 853 řádků) do tematických testovacích souborů (`test_regulation.py`, `test_config_flow.py`, `test_notifications.py`, `test_schedules.py`, `test_frontend_diagnostics.py`)
  - [ ] Rozdělit [`zonetherm-cards.js`](custom_components/zonetherm/frontend/zonetherm-cards.js) (6 932 řádků) do nativních ES modulů bez build kroku (`header-card.js`, `pill-card.js`, `schedule-card.js`, `popup-dialog.js`)
  - [ ] Rozdělit [`coordinator.py`](custom_components/zonetherm/coordinator.py) (3 497 řádků) do menších modulů (noční předehřev + auto-learn, ochrany kotle/ventilů — podobně jako už jsou oddělené [`schedule.py`](custom_components/zonetherm/schedule.py) a [`notifications.py`](custom_components/zonetherm/notifications.py))
  - [ ] Zvážit rozdělení [`config_flow.py`](custom_components/zonetherm/config_flow.py) (2 296 řádků) na hub / byt / místnost a sdílená schémata
  - [ ] Dokud soubory zůstanou větší, doplnit do [`PROJECT_DOC.md`](PROJECT_DOC.md) krátkou orientační mapu hlavních tříd a sekcí
- [ ] **Automatické CI kontroly na GitHubu:**
  - [x] GitHub Actions pro `pytest`, `hassfest` a `HACS` validaci
  - [x] Doplnit [`LICENSE`](LICENSE) (MIT)
- [ ] **Zapracovat na popisu integrace a dokumentaci ([`README.md`](README.md) & [`SETUP_GUIDE_CS.md`](docs/SETUP_GUIDE_CS.md)):**
  - [ ] Vyladit popis funkcí, srozumitelnost textů pro nové uživatele a čitelnost průvodce
  - [ ] Doplnit ukázkové screenshoty karet do [`README.md`](README.md)
  - [ ] Přihlásit integraci do oficiálního **Home Assistant Marketplace** katalogu a upravit v návodech kroky z HACS na Marketplace
