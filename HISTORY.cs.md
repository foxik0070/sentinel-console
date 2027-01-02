# Historie změn — Sentinel TUI klient

## 2027.01.002

### Novinky

- Paleta příkazů se všemi akcemi; klávesy jednoho okna přes F1 nebo `?`.
- Více instancí v jednom configu (oddíly `[jméno]`, `--profile`, `Ctrl+O`), jméno a barva instance v záhlaví.
- Detail stroje, jen tento stroj, přiřazené mně, uložené filtry, seskupení stejných nálezů.
- Hledání více slov, `!slovo`, podle závažnosti a osob; `/regex/` se zvýrazněním v prohlížeči logů, filtr souborů,
  uložení logu.
- Export do CSV a Markdown, kopírování do schránky, uložení chatu.
- `--watch`, `ack`, `snooze`, `resolve`, `--read-only`.
- Vlastní klávesy, délka Undo, přechod na další nález po akci, nabízené poznámky k vyřešení, ukončení při nečinnosti.
- Otisk certifikátu (`CERT_SHA256`), klíč v klíčence systému, upozornění na klíč s právy admin.

### Vylepšení

- Undo odpočítává vteřiny; záhlaví ukazuje stáří dat; prázdná tabulka říká proč.
- Symbol u každé závažnosti; řádky se zpracovávanou akcí jsou označené; z incidentu lze otevřít jeho nálezy.
- Historie chatu; neodeslaný dotaz, zpráva nebo poznámka se nabídnou znovu.
- U navržené akce je vidět celý příkaz i důvod.
- `python -m sentinel_console`.

### Opravy

- Chyba při dotazu na nepřečtené zprávy už nevynuluje jejich počet.
- Log se znakem `#`, `?` nebo mezerou v názvu lze sledovat.
- Druhý stisk `f`, `x` nebo `z` nespustí druhý dotaz; odpověď AI už znovu neotevře zavřený chat.
- Klíč ignorovaného nálezu zobrazený místo názvu nemůže nést řídicí znaky.
- `--list` vrací 3 i pro chybnou URL nebo přepínač a pro odpověď, která není od Sentinelu; taková odpověď už
  neukončí rozhraní.
- Hromadné potvrzení a přiřazení hlásí, kolik nálezů server opravdu změnil.
- Panel chatu už neukazuje formátovací značky; na nové zprávy se po odmítnutém dotazu ptá dál.
- U dlouhého navrženého příkazu je vidět jeho délka; heslo nebo klíč s uvozovkou na kraji funguje.
- Přihlášení heslem se při ukončení konzole odhlásí.

## 2027.01.001

### Nové

- Konzole se serveru představuje (`User-Agent: sentinel-console/<verze>`), okno Zařízení ji proto vypisuje i s verzí.

### Opravy

- Tabulky řadí data podle času: 31. prosinec už není za 1. lednem.
- Označený nález, který už neexistuje, se odznačí a žádná hromadná akce na něj nesáhne.
- Potvrzení označených nálezů se nejdřív zeptá. Každý dotaz na označené řekne, kolik jich skrývá hledání.

### Bezpečnost

- Navržený příkaz s rizikem 40 a víc (nebo neznámým) se spustí až po opsání jména stroje.

## [v2026.12.014] - Drobnosti

- `API_KEY_COMMAND`: klíč může přijít ze správce hesel, nemusí ležet v configu.
- `BELL = yes` zazvoní v terminálu při novém kritickém nálezu.
- Řazení, oblast a otevřené panely se mezi spuštěními pamatují.
- Na klávesy v patičce a v bočním panelu se dá kliknout.
- Odložení: klávesy `1`-`4`, nebo libovolný počet hodin do týdne.
- `Ctrl+A`, když není co označit, už neukáže prázdnou lištu „označeno“.

## [v2026.12.013] - Settings file written safely

- Průvodce nahradí existující soubor s nastavením najednou novým s právy 0600: klíč není ani na chvíli čitelný pro ostatní a přerušený zápis nechá původní soubor.

## [v2026.12.012] - Všechno, co server říká

- Oblasti a jejich počty sedí s webem: rozhoduje seznam, který u nálezu uvádí server (nálezy Security Center jsou v Bezpečnosti, údržba a predikce v Agentech).
- Hledání čte text zobrazený v tabulce. AI dostane pro opravu celý nález, ne jeho prvních 80 znaků.
- Nález, který stroj už nehlásí, je označený jako čekající na potvrzení.
- Návrh příkazu ukazuje SSH cíl, který server skutečně použije.
- Průvodce nastavením: `Enter` u API klíče ponechá uložený klíč a nikdy nezahodí uložené heslo.
- Nečitelný config se ohlásí, místo aby se tiše použil `localhost`; config vytvořený rootem je jen pro roota.
- **Bezpečnost:** když server klíč odmítne nebo skončí relace, konzole se přestane ptát; `r` zkusí jednou znovu.
- Filtr logu pracuje s načteným souborem a nic nestahuje.
- Řazení podle času odpovídá stáří v tabulce. S API klíčem hlavička ukazuje `API KLÍČ` místo jména z configu.
- Odmítnutý zápis se už nehlásí jako chyba CSRF.
- Rozbitý config se hlásí souborem a řádkem, nikdy svým obsahem; průvodce ho nepřepíše.
- **Bezpečnost:** config s klíčem nebo heslem, který mohou číst i jiní, se hlásí při startu.
- Nové volitelné položky: `CA_FILE` (interní certifikační autorita, stejně pro konzoli i průvodce) a `REFRESH` (sekundy, výchozí 5).
- Když server selhává nebo odpovídá „příliš mnoho požadavků“, konzole se ptá řidčeji, nejvýš jednou za minutu. Nezměněná tabulka se nepřekresluje.
- Zprávy mezi lidmi a kdo má službu (`M`, se Sentinel Commanderem 2026.12.198 nebo novějším); hlavička počítá nepřečtené.
- Přiřazení nálezu (`w`); všechny označené nálezy jde vyřešit s poznámkou (`V`) nebo přiřadit (`W`).
- Co se už nehlásí, s možností vrátit (`H`).
- Přehledy a agenti: řazení (`m` nebo klik na záhlaví), filtr (`/`), `Enter` ukáže celý řádek a nálezy stroje.
- Prohlížeč logů umí soubor sledovat (`f`).
- Nové volby `--list [--json]` (návratový kód 0 nic, 1 něco, 2 vysoké nebo kritické, 3 nejde se zeptat), `--version`, `--help`, `--config` a `setup`.
- Přihlášení jen pro čtení nemá zásahové klávesy. Skončená relace se znovu otevře heslem; nezdařené spojení řekne proč.
- V úzkém terminálu zmizí oblast a stáří; sloupec clusteru se objeví, když nálezy pocházejí z více clusterů.
- Okna jdou zavřít `Esc` i během načítání; zavřením návrhů se už neztratí výstup běžícího příkazu.

## [v2026.12.011] - Klíč a obrazovka

- **Bezpečnost:** průvodce nastavením už neposílá API klíč dál, když server přesměruje z https na nešifrované http.
- **Bezpečnost:** neviditelné znaky v textech ze serveru (s nulovou šířkou, oddělovače, značky) se vypisují, i v názvech použitých jako popisky.

## [v2026.12.010] - Jeden jazyk, klávesy pro nález, Zpět

- **Jeden jazyk na všech obrazovkách**: čeština nebo angličtina podle `LANG` v konfiguraci, jinak podle jazyka systému; už se nemíchají.
- **Nová hlavní obrazovka**: oblasti s počty, závažnosti v barvách a slovech webu, stáří nálezu a pod tabulkou proč nález vadí a co s tím (se Sentinel Commanderem 2026.12.195 nebo novějším).
- **Klávesy pro nález**: `V` vyřešit, `O` odložit, `A` rozebrat s AI, `N` dál nehlásit. Vyřešení, odložení a „dál nehlásit“ se odešlou až po 8 sekundách, do té doby je vrátí `Ctrl+Z`. Ukončení i zavření terminálu odešle, co ještě čeká.
- **Přesunuté klávesy**: potvrdit `k` (označené `K`), řazení `m`, AI návrhy `P`, zranitelnosti `C`; oblasti `1`-`5` jsou vše, bezpečnost, infra, agenti, root.
- Nálezy se po startu řadí podle závažnosti; boční panel (`p`) a chat (`c`) jsou na začátku skryté.
- Smazání se ptá i v okně detailu. Ukončení během obnovování už neskončí chybou.

## [v2026.12.009] - Každá odpověď serveru se ověřuje

- **Bezpečnost:** jméno AI nástroje na sledovaném stroji už nemůže v konzoli nic spustit (okno AI uživatelé).
- **Skončená relace, špatné heslo ani stránka proxy se už neberou jako úspěch**: přihlášení, průvodce nastavením i každá akce odpověď ověří; co se nepovedlo, je hlášené jako nepovedené a s důvodem. U účtu s 2FA konzole poradí API klíč.
- **Kurzor zůstává na svém nálezu**, i když se seznam změní; Ignorovat a Smazat nález pojmenují a zeptají se (`y`), i hromadně.
- Zobrazuje se a řadí závažnost uložená u nálezu (dřív vždy WARN).
- `Enter` otevře detail, `?` nápovědu, `Tab` v tabulce přepne kanál; nově `:` píše do chatu a `Esc` vrací do tabulky. `Enter` v prohlížeči logů otevře soubor, po řádcích.
- Výstup spuštěného příkazu zůstane na obrazovce. Příkazy a odpovědi AI mohou trvat minuty a konzoli už nezmrazí.
- Server nedostupný při startu se zkouší znovu; odmítnuté přihlášení ukáže důvod.
- `%` v hesle funguje (nastavení i přihlášení). SLO ukazuje 7 dní. Agenti ukazují poslední kontakt a počet nálezů, komentáře autora.
- Okno, které se nenačetlo, to řekne; dřív hlásilo „nic“.
- Jde pracovat i s nálezy, jejichž klíč má v Base64 znak `/` (potřebuje server, který zná tvar pro URL).

## [v2026.12.008] - Co pošle server, je jen text

- **Vyžaduje Python 3.11 nebo novější** (3.9 a 3.10 končí). Na RHEL 8/9 balíček `python3.11` nebo `python3.12`; Ubuntu 22.04 už není podporované. Upgrade znovu postaví prostředí vytvořené starším Pythonem.
- **Bezpečnost:** řídicí sekvence terminálu a jiné skryté znaky v čemkoli ze serveru (jména, zprávy, logy, odpovědi AI) se vypíšou jako `\x1b` a do terminálu se neposílají. AI trend report se už nečte jako markup.
- **Navrženou akci je potřeba potvrdit**: zobrazí se celý příkaz, stroj i důvod; spustí ji jen `y` nebo tlačítko Spustit, Enter ruší. Příkaz se skrytými znaky z konzole spustit nejde.
- **Bezpečnost:** přesměrování na jiný server nebo port či zpět na prosté `http` nedostane API klíč ani přihlašovací formulář s heslem (přechod z `http` na `https` na stejném serveru funguje dál).

## [v2026.12.007] - Text nálezů zůstává textem

- Závorky ve jménech a zprávách ze sledovaných strojů se zobrazí tak, jak jsou, a konzoli už neshodí.

## [v2026.12.006] - Klíč zůstává u svého hostitele

- **API klíč se nikdy neposílá jinému hostiteli**: přesměrování na jiný host zahodí `X-API-Key` (httpx i urllib); varování, když klient mluví nešifrovaným `http` se vzdáleným strojem.

## [v2026.12.005] - Stáří s časovou zónou i bez ní

- **Opraveno: okno Aegis (a každý sloupec „stáří“) padalo s „can't subtract offset-naive and offset-aware datetimes“**, když server poslal čas bez zóny. Čas bez zóny se teď bere jako místní.

## [v2026.12.004] - Přihlášení API klíčem, poctivé chyby, nová okna

- **Přihlášení API klíčem** (`API_KEY` v configu nebo `SENTINEL_API_KEY`): funguje s účty s 2FA a respektuje rozsah klíče. Přihlášení heslem zůstává; bez uloženého hesla se klient zeptá.
- **Neúspěšný požadavek už není prázdný seznam.** Dříve nedostupný server, 401 nebo 403 smazaly seznam nálezů a hlavička hlásila OK. Nově obrazovka drží poslední data a hlavička (i nová okna) řekne proč: server nedostupný, nepřihlášen, zakázáno pro tuto roli nebo rozsah.
- Nová okna: **Zranitelnosti** (`v`), **Security Center** (`S`), **Aegis** (`E`).
- Config se hledá v `$SENTINEL_CONSOLE_CONFIG`, `~/.config/sentinel/console.conf`, `/etc/sentinel/sentinel_client.conf`.
- Průvodce jen zapisuje config (balíček už přináší program i knihovny; starý průvodce stavěl druhé, nezamčené venv), soubor vytvoří s právy 600 od prvního bajtu a nabídne API klíč.
- README: Python 3.9+, skutečná verze, všechny klávesy; testy 22 → 40.
- Jediný dvoutisícřádkový soubor je rozdělen na `console_base`, `console_helpers`, `console_api`, `console_modals` a hlavní obrazovku; chování se nemění. Zmizel starý přesun do `/opt/sentinel/venv` (cestu už nic nevytváří).

## [v2026.12.003] - Závislosti se instalují s kontrolou hashe

- Balíček instaluje závislosti ze zámku pro každou verzi Pythonu (`pip --require-hashes`); balíček podvržený na PyPI po vydání se odmítne. `SENTINEL_ALLOW_UNLOCKED=1` kontrolu vypne záměrně. Každé vydání nese SBOM.

## [v2026.12.002] - Rozhraní česky i anglicky

- Rozhraní je česky i anglicky: `LANG` v configu (nastaví ho průvodce), jinak `SENTINEL_LANG`, jinak jazyk systému.
- Jazyk jde s každým požadavkem (`?lang=` a `X-UI-Lang`), takže texty nálezů (pole `text`) a odpovědi AI přicházejí ze Sentinelu ve stejném jazyce.
- Průvodce nastavením v obou jazycích, ptá se na jazyk a uloží ho.
- Kód a komentáře anglicky; výchozí URL je `http://localhost:5050`.

## [v2026.12.001] - Licence

- Licence změněna z MIT na PolyForm Noncommercial 1.0.0.

## [v2026.05.008] - TUI klient a inicializační skript

První vydání terminálového rozhraní Sentinelu nad frameworkem Textual: `sentinel_client.py` (přehled nálezů a AI chat) a `sentinel_client_init.py` (instalace, izolované prostředí a průvodce nastavením).

- Sám se přepne do vlastního virtuálního prostředí (`os.execl`), bez obalovacích skriptů.
- Přihlášení jednou přes relaci (`POST /login`) místo Basic Auth při každém dotazu — dotazování nezahlcuje LDAP a nespouští fail2ban.
- Při odpovědi 401/403 okamžitě přestane dotazovat a ukáže varování, aby neprodlužoval blokaci.
- Stabilní svislé rozvržení i v tmux a screen.
- Řazení podle času nebo závažnosti, přepínání mezi rozdělenou obrazovkou a celoobrazovkovým chatem.
- Počty AGENT / ROOT / SECURITY se počítají na klientu.
- Bez emoji, které v některých SSH klientech rozbíjely šířku buněk.
- Průvodce: venv v `/opt/sentinel/venv` (PEP 668), instalace `textual` a `httpx`, config `/etc/sentinel/sentinel_client.conf` s právy 0600.
