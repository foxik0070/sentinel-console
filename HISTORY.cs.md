# Historie změn — Sentinel TUI klient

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
