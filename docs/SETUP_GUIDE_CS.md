# ZoneTherm – Průvodce nastavením a provozem

Chytré zónové vytápění radiátorů pro Home Assistant. Místo toho, aby kotel hnal plný výkon do celého domu jen kvůli jedné chladné místnosti, ZoneTherm plynule vyvažuje každou termostatickou hlavici (`TRV`), spíná kotel jen ve chvíli, kdy to dává smysl, hlídá větrání i noční klid a přidává připravenou kartu na dashboard s mobilními notifikacemi.

> 🇬🇧 Looking for English? See [README.md](../README.md).

---

## Rychlý přehled (TL;DR)

1. **Připrav si v HA:** spínač kotle (`switch.*`), pro každou místnost teploměr (`sensor.*`) a ovládání otevření TRV hlavice (`number.*`, `0–100 %`). *(Žádné pomocníky pro sezónu, dovolenou ani rozvrhy zakládat nemusíš.)*
2. **Nainstaluj přes HACS** jako vlastní repozitář `https://github.com/Def4W1n/HA-ZoneTherm` a restartuj HA.
3. **Projdi průvodce integrací** (všechno podstatné má bezpečné výchozí hodnoty; systém startuje v simulačním režimu **Dry Run = ZAPNUTO**).
4. **Přidej kartu `ZoneTherm Heating Overview`** na dashboard — vše se vykreslí samo bez YAMLu.
5. **Ověř chování nanečisto** a pak nahoře na kartě přepni **Simulační režim na VYPNUTO**. Hotovo, topíš!

---

## Před instalací: Co musíš mít v Home Assistantu

| Co | Typ entity | Poznámka |
| :--- | :--- | :--- |
| **Kotel / zdroj tepla** | `switch.*` | Spínač nebo relé, kterým HA zapíná a vypíná topení. |
| **Teploměr v místnosti** | `sensor.*` | Aktuální pokojová teplota pro každou zónu. |
| **TRV hlavice (ventil)** | `number.*` (`0–100 %`) | Entita pro přímé nastavení procenta otevření ventilu. Místnost může mít i sekundární hlavici. |
| **Volitelně navíc** | `binary_sensor.*`, `weather.*` | Senzory otevřených oken/dveří, předpověď počasí nebo venkovní teploměr. |

> [!TIP]
> **Nevytvářej zbytečné pomocníky předem.** Přepínač topné sezóny, přepínače dovolené pro byty i místnosti, posuvníky teplot i týdenní kalendáře si ZoneTherm zakládá a udržuje sám.

---

## 1. Instalace přes HACS

1. Otevři v Home Assistantu **HACS → Integrace**.
2. Vpravo nahoře klikni na **⋮ → Vlastní repozitáře (Custom repositories)**.
3. Vlož URL `https://github.com/Def4W1n/HA-ZoneTherm`, jako kategorii vyber **Integrace** a klikni na **Přidat**.
4. Vyhledej **ZoneTherm**, stáhni nejnovější verzi a **restartuj Home Assistant**.

---

## 2. Průvodce nastavením (přesně tak, jak jdou obrazovky po sobě)

Otevři **Nastavení → Zařízení a služby → Přidat integraci → ZoneTherm**.

### Krok 1: Globální nastavení ZoneTherm
První obrazovka je rozdělená do sekcí. **První tři jsou rozbalené rovnou** (ty řešíš při startu), ostatní pod nimi jsou sbalené s ověřeným výchozím nastavením.

#### A. Kotel a režim provozu
| Pole | Výchozí | Jak nastavit |
| :--- | :--- | :--- |
| **Spínač kotle / zdroje tepla** | *povinné* | Vyber `switch.*` svého kotle / tepelného čerpadla / spínacího relé. |
| **Režim relé kotle** | `Standardní relé` | Nech `Standardní` (posílá ZAP/VYP jen při změně stavu). `Failsafe / Watchdog` vyber jen tehdy, když máš bezpečnostní relé, které se samo vypne, pokud nedostává opakovaný signál ZAPNUTO. |
| **Interval obnovení failsafe signálu** | `3 min` (`1–30`) | Používá se jen při zvoleném režimu `Failsafe` — určuje, jak často se obnovuje příkaz ZAPNUTO. |
| **Simulační režim (Dry Run)** | `ZAPNUTO` | **Nech zatím ZAPNUTO!** ZoneTherm vše počítá, vyhodnocuje a kreslí do karet i logu, ale fyzicky nehýbe ventily ani nespíná kotel. |

#### B. Topná sezóna
| Pole | Výchozí | Jak nastavit |
| :--- | :--- | :--- |
| **Řízení topné sezóny** | `Vestavěný přepínač` | Vytvoří `switch.zonetherm_heating_season` (výchozí ZAPNUTO). Kdykoli ho na kartě vypneš (léto), kotel stojí a všechny hlavice se otevřou na `100 %`, aby se zbytečně nedržely zavřené. |
| **Externí přepínač topné sezóny** | *prázdné* | Vyplň jen tehdy, pokud jsi výše vybral `Vlastní přepínač / automatizace v HA` (`input_boolean.*`). |

#### C. Úroveň týdenního kalendáře Comfort/Eco
Tady vybíráš, jak jemně chceš plánovat denní přepínání mezi **Comfort** (den) a **Eco** (útlum):

- **`Dům`** *(výchozí)* — jeden společný týdenní kalendář pro celý objekt. Nejrychlejší cesta, pokud topíš všude podle stejného denního rytmu.
- **`Byt`** — samostatný kalendář pro každý byt, případně uvnitř bytu ještě zvlášť pro každou místnost *(vhodné i pro rodinný dům s jedním bytem, pokud chceš např. jiný rozvrh pro koupelnu než pro ložnici)*.
- **`Řeším si sám`** — nepoužije vestavěné kalendáře; vybereš vlastní entitu režimu (`input_select` globálně nebo vlastní rozvrhy `schedule`/`calendar`/`input_boolean` přímo v místnostech).

> [!NOTE]
> **Další obrazovka (podle volby výše):**
> - Pokud vybereš **Dům**, zobrazí se tabulka **Týdenní kalendář domu Comfort/Eco (krok 30 min)** (např. `06:00-08:30, 16:00-22:00`). Nemusíš tam nic pracně vypisovat z klávesnice — klidně dej **Další** a rozvrh si později pohodlně naklikáš myší na dashboardu.
> - Pokud vybereš **Řeším si sám**, můžeš volitelně připojit vlastní `input_select` přepínač mezi `Comfort` a `Eco`.

#### D. Sbalené sekce globálního nastavení (pořadí v UI odshora dolů)

| Sekce | Pole a výchozí hodnota | K čemu to je a kdy na to sáhnout |
| :--- | :--- | :--- |
| **Počasí a venkovní teplota** | `weather.*`, `sensor.*` *(prázdné)* | Doporučeno doplnit (např. `Met.no`). Ranní předehřev podle předpovědi venkovní teploty odhadne, o kolik víc v noci vychladnou zdi a kdy má začít natápět. |
| **Cyklus vyhodnocení** | `Interval vyhodnocování` = **`3 min`** (`1–60`) | Pravidelná kontrolní smyčka. Nečeká ale pasivně — změna teploty místnosti, otevření/zavření okna, změna cílové teploty, režimu, sezóny nebo přechod 30min bloku kalendáře vyvolá přepočet **okamžitě**. |
| **Tepelný model a automatické učení** | `Auto-Learn` = **`ZAPNUTO`** | ZoneTherm si z reálných topných cyklů sám průběžně zpřesňuje, jak rychle se jednotlivé pokoje ohřívají a v noci chladnou. Dokud je zapnuté, ruční posuvníky koeficientů u místností jsou skryté/uzamčené. |
| **Pravidla větrání** | `Pokles teploty` = **`0,3 °C`**<br>`Prodleva po zavření okna` = **`3 min`** | Pokles teploty spouští přepočet v režimu detekce bez okenního čidla. Prodleva po zavření okna podrží ventil zavřený ještě pár minut, než se studený vzduch v místnosti promíchá. |
| **Spínání kotle a hystereze** | `Hystereze zapnutí` = **`0,2 °C`**<br>`Hystereze vypnutí` = **`0,0 °C`**<br>`Min. aktivních zón` = **`3`** | Pokoj chce teplo, jakmile klesne o `0,2 °C` pod cíl, a přestane ho chtít po dosažení cíle (`0,0 °C`). Kotel sepne, až když chce topit alespoň nastavený počet zón *(**Boost** a **Anti-Freeze** toto omezení obcházejí a kotel spustí i pro jedinou místnost)*. Tyto 3 hodnoty jsou živě svázané i s entitami `number.zonetherm_*`. |
| **Ochrana kotle** | `Min. doba běhu` = **`0 min`**<br>`Min. pauza po vypnutí` = **`0 min`**<br>`Min. součet otevření ventilů` = **`100 %`** | Zabraňuje krátkému cyklování a „vaření“ kotle do zavřených trubek. Výchozích `100 %` znamená, že během běhu kotle součet otevření všech ventilů neklesne pod ekvivalent jednoho plně otevřeného radiátoru (`0` = vypnuto). |
| **Údržba ventilů a nezámrzná ochrana** | `Ochrana proti zatuhnutí` = **`ZAPNUTO`**<br>`Nezámrzná ochrana` = **`VYPNUTO`**<br>`Teplota sepnutí` = **`7,0 °C`** | Mimo sezónu každou **neděli v 10:00** na 2 minuty procvičí všechny ventily (`100 % → 0 % → 100 %`). Při zapnutí `Anti-Freeze` zatopí v každé místnosti pod nastavenou mezí (`+1,0 °C` hystereze vypnutí) **i v létě, na dovolené nebo při otevřeném okně**. |
| **Mobilní notifikace** | *(v prvotním průvodci informační)* | Příjemce a rozsah notifikací nastavíš hned po založení bytů a místností — buď přímo přes **ikonu zvonku** na dashboard kartě, nebo v *Konfigurovat* u integrace. |

---

### Krok 2: Byty / kontejnery
Vytvoří logický celek (např. *Dům*, *Přízemí*, *Podkroví*, *Byt 1*), který sdílí výchozí teploty, noční okno a společný přepínač dovolené (`switch.zonetherm_<id>_holiday_mode`).

| Sekce / Pole | Výchozí | Popis |
| :--- | :--- | :--- |
| **Název bytu** | *povinné* | Např. `Můj dům` nebo `Přízemí`. *(Při přidávání dalšího bytu prázdný název přeskočí další přidávání.)* |
| **Ikona bytu** | `mdi:home` | Volitelná ikona v dashboardu a entitách. |
| **Výchozí Comfort teplota** | `21,0 °C` | Denní/komfortní teplota pro všechny místnosti řízené `Podle bytu`. |
| **Výchozí Eco teplota** | `18,0 °C` | Úsporná teplota pro Eco bloky a režim dovolené pro místnosti řízené `Podle bytu`. |
| **Kalendář Comfort/Eco v bytě** | `Jeden společný kalendář` | *Zobrazí se jen pokud jsi v Kroku 1 zvolil `Byt`.* Rozhoduje, jestli všechny pokoje v tomto bytě sdílí jeden kalendář bytu *(nastavíš hned na další obrazovce)*, nebo má každý pokoj svůj vlastní kalendář. |
| **Začátek / Konec nočního klidu** | `21:00` – `07:00` | Časové okno pro noční tichý zámek TRV hlavic a výpočet ranního předehřevu. |
| **Přidat další byt** | `VYPNUTO` | Zaškrtni, pokud chceš před přidáváním místností rovnou založit ještě další byt/patro. |

---

### Krok 3: Místnosti
Po uložení bytů se otevře menu — vyber **Přidat místnost do bytu** a přidej postupně jednotlivé pokoje.

#### A. Místnost a hardware (rozbaleno)
| Pole | Povinné | Popis |
| :--- | :--- | :--- |
| **Cílový byt** | při 2+ bytech | Do kterého bytu místnost patří. |
| **Název zóny** | ✅ | Předvolba (Obývací pokoj, Ložnice, Koupelna…) s automatickou ikonou, nebo vlastní název. |
| **Ikona místnosti** | volitelné | Přepíše výchozí ikonu předvolby. |
| **Senzor teploty místnosti** | ✅ | Teploměr (`sensor.*`) v této místnosti. |
| **Primární TRV ventil** | ✅ | Hlavní ovládání otevření hlavice (`number.*`, `0–100 %`). |
| **Baterie primární hlavice** | volitelné | Senzor baterie (`sensor.*`). Když nevyplníš, ZoneTherm zkusí najít baterii ze stejného zařízení automaticky. |
| **Sekundární TRV ventil + baterie** | volitelné | Pro místnosti se dvěma radiátory řízenými současně. |
| **Režim řízení teploty** | ✅ (`Podle bytu`) | • **Podle bytu** — používá společné teploty Comfort/Eco z bytu.<br>• **Podle místnosti** — v dalším kroku nastavíš vlastní teploty jen pro tento pokoj.<br>• **Externí (vlastní z HA)** — v dalším kroku připojíš vlastní pomocníky (`input_number` / `number`) + záložní hodnoty. |
| **Externí kalendář / rozvrh** | volitelné *(jen v `Řeším si sám`)* | Vlastní entita (`schedule`, `calendar`, `input_boolean`, `switch`, `input_select`), kde `on` / `Comfort` = Comfort a ostatní = Eco. |

#### B. Sbalené sekce místnosti
- **Tepelná odezva a noční zámek:**
  - **Povolit noční tichý zámek a ranní předehřev** (`ZAPNUTO`): v nočním okně nastaví prediktivní polohu pro ranní předehřev a pak uzamkne motory hlavic, aby v noci nevrčely (typicky v ložnici; v obýváku můžeš vypnout).
  - **Náročnost vytápění (`1,0`)** a **Noční tepelná ztráta (`0,15 °C/h`)**: viditelné jen při vypnutém `Auto-Learn`.
- **Větrání a zobrazení:**
  - **Režim větrání:** `Přepočítat ventil při poklesu teploty` *(výchozí)* / `Okenní senzory` *(okamžitě zavře hlavici při otevření okna a po zavření počká nastavenou prodlevu)* / `Vypnuto`.
  - **Okenní / dveřní senzory:** libovolný počet `binary_sensor.*` (`0 až X`).
  - **Externí odkaz / URL grafu:** volitelný odkaz (např. na Grafanu nebo detail historie), který se objeví v okně místnosti.
- **Týdenní kalendář místnosti:** zobrazí se jen tehdy, když má globálně vybraný režim `Byt` a v bytě nastaveno `Vlastní kalendář pro každou místnost`. Opět ho nemusíš ručně vypisovat — na kartě jde pohodlně naklikat myší.

> Když máš přidané všechny pokoje, klikni na **Dokončit instalaci**.

---

## 3. Přidání karty na dashboard a každodenní ovládání

ZoneTherm automaticky registruje dvě dashboard karty — **žádné ruční YAML není potřeba**:

1. **`ZoneTherm Heating Overview`** *(hlavní přehledová karta — doporučeno)*
   - Otevři libovolný dashboard → **Upravit → Přidat kartu → `ZoneTherm Heating Overview` → Uložit**.
   - V editoru karty si můžeš volitelně omezit kartu na jeden byt (`Rozsah`), přepsat nadpis nebo skrýt hlavičku / nadpisy sekcí.
   - **Co umí přímo na kartě:**
     - **Horní lišta (Hlavička):** stav kotle a otevření ventilů, přepínač **Simulačního režimu (Dry Run)**, přepínač **Topné sezóny (Zima/Léto)**, rychlý přístup ke **Kalendáři** a **ikonu zvonku 🔔** pro nastavení notifikací.
     - **Řádek bytu:** přepínač **Dovolená** celého bytu + úprava sdílených teplot bytu *(podle režimu)*.
     - **Karty místností:** aktuální a cílová teplota, otevření TRV, ikona otevřeného okna / slabé baterie, rychlá úprava teploty, tlačítko **Boost** (dočasné přitopení), přepínač **Dovolená** místnosti a proklik na týdenní kalendář či graf.
2. **`ZoneTherm Weekly Schedule`** *(samostatná karta kalendáře)*
   - Hodí se, pokud chceš mít 30minutový klikací editor týdenního rozvrhu vytažený samostatně vedle ostatních karet.

---

## 4. Mobilní notifikace (klikací přes zvonek 🔔)

Klikni na **ikonu zvonku 🔔** v hlavičce karty (nebo otevři **Nastavení → Zařízení a služby → ZoneTherm → Konfigurovat → Mobilní notifikace**):

- Můžeš je nastavit buď společně pro celý **Dům**, nebo zvlášť pro každý **Byt**.
- Vybereš příjemce — osoby (`person.*`) i konkrétní mobily (`notify.mobile_app_*`) a ke každému zaškrtneš typy zpráv:
  1. **Živé topení:** upozorní při aktivním topení s živým časovačem (`chronometer`), proklikem rovnou na dashboard a po zavření hlavic se notifikace pro daný byt sama smaže.
  2. **Varování:** sdružené upozornění na slabou baterii hlavice (`≤ 20 %`) nebo výpadek čidla / TRV (`unavailable` / `unknown`).
  3. **Kritická výstraha:** upozornění při aktivaci `Anti-Freeze` (obejde i tichý režim telefonu).

---

## 5. Spuštění ostrého topení

1. Nech integraci chvíli běžet se zapnutým **Simulačním režimem (`Dry Run = ZAPNUTO`)**.
2. Na kartě sleduj vypočítané hodnoty ventilů a požadavky na kotel — zkus si cvičně otevřít okno, přepnout **Boost** nebo **Dovolenou** a zkontroluj, že vše reaguje správně.
3. Jakmile jsi spokojený, přepni **Simulační režim na VYPNUTO** přímo nahoře v liště karty (nebo v *Konfigurovat* integrace). Od té chvíle řídí ZoneTherm kotel i hlavice naživo.

---

## Rychlý přehled entit a častých otázek

- **Kde změním teploty nebo nastavení později?**
  - **Denní změny, dovolená, sezóna, kalendář, Boost, notifikace:** přímo na kartě `ZoneTherm Heating Overview`.
  - **Přidání místnosti / bytu nebo úprava hardwaru:** **Nastavení → Zařízení a služby → ZoneTherm**.
- **Hlavní systémové entity vytvořené automaticky:**
  - `switch.zonetherm_heating_season` *(topná sezóna při vestavěném režimu)*
  - `switch.zonetherm_<id_bytu>_holiday_mode` a `switch.zonetherm_<id_zony>_holiday_mode` *(přepínače dovolené)*
  - `number.zonetherm_delta_on`, `number.zonetherm_delta_off`, `number.zonetherm_rooms_threshold` *(živá hystereze a kvórum kotle)*
  - `switch.zonetherm_dry_run` *(simulační režim)*
