# Pravidla projektu ZoneTherm

## Začátek nového chatu
- Na začátku každého nového chatu si tiše (bez zbytečného shrnování, pokud se uživatel neptá) přečti `PROJECT_DOC.md`, `RECENT_COMMITS.md` a `TODO.md`, abys měl kompletní přehled o architektuře, posledních commitech a otevřených úkolech.

## Během práce a šetření tokeny
- Před čtením velkých souborů (`coordinator.py`, `zonetherm-cards.js`, `config_flow.py`, `test_heating_logic.py`) nejprve najdi cílové místo pomocí vyhledání (`grep`/`rg`) a čti jen potřebné rozsahy řádků.
- Během vývoje pouštěj jen cílené testy (`.venv/bin/pytest -k "<název>" -q --tb=short`) a celou testovací sadu (`.venv/bin/pytest -q --tb=short`) spusť až na závěr před commitem.

## Po dokončení úkolu / před a po commitu
- Jakmile dokončíš úkol, přibude nová funkce nebo se změní architektura či datové modely, průběžně aktualizuj příslušné sekce v `PROJECT_DOC.md` (přepisuj zastaralé informace novými, aby dokumentace zůstala aktuální a stručná).
- Splněné úkoly ihned odškrtni (`[x]`) v `TODO.md` (a případně doplň nově vzniklé podúkoly).
- Po každém `git commit` zkontroluj, že `post-commit` hook zapsal záznam do `RECENT_COMMITS.md`.
