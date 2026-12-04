# eshopshot

Aplikace pro Windows, která pořídí **screenshoty jedné konkrétní stránky** (produkt, kontakty, homepage, cokoliv)
od shora dolů – celá obrazovka včetně Windows lišty s datem a časem – a vloží je pod sebe do dokumentu **.docx**.

## Jak to funguje
1. Zadáte URL konkrétní stránky (dialog, nebo `--url`).
2. Preflight: na liště smí být jen prohlížeč (Chrome/Edge) a MS Word, lišta nesmí být v režimu auto-hide a musí být na
   primárním monitoru. Jinak start odmítne a vypíše, co zavřít. Kontrola se opakuje před každým snímkem.
3. Spustí se skutečný (ne headless) Chrome/Edge, maximalizovaný. Pop-upy, cookie lišty a slevové kupóny se odklikají
   (CMP tlačítka, „Souhlasím“, ×, „Ne, děkuji“, Esc, klik na pozadí, volitelně LLM vision; až naposledy se překryv
   skryje CSS a stránka se označí `needs_review`). Nic se nikdy neodesílá (newsletter, kupón, košík, přihlášení).
4. Stránka se fotí jako člověk: snímek celé obrazovky → posun kolečkem myši o 80 % výšky okna → snímek … až na konec
   (lazy-load, „Načíst další“ i nekonečný scroll se dočkají). Sousední snímky se vždy překrývají (min. 10 %, výchozí 20 %
   výšky okna; `scroll_step_ratio`), takže je zřejmé, že na sebe navazují. Snímky se nijak neupravují ani nespojují.
5. Ze snímků se vygeneruje `.docx` – nadpis, URL, datum/čas a snímky seřazené pod sebou od shora dolů.

## Výstup
```
output/<domena>_<stránka>/<datum_čas>/
  <domena>_<stránka>.docx   (výsledný dokument)
  screenshots/screen_001.png …
  manifest.json             (URL, časy, soubory, SHA-256 každého snímku, pop-upy, needs_review, výsledek preflightu)
  index.html                (přehled s náhledy)
  run.log
```

## Návod A) Windows PC s Pythonem
Požadavky: Python 3.10+ (`py --version`), nainstalovaný Google Chrome nebo Microsoft Edge, internet pro jednorázovou instalaci balíčků.

**Jednorázová instalace** (v příkazovém řádku ve složce projektu):
```
py -m venv .venv
.venv\Scripts\pip install -e .
```
Playwright nestahuje vlastní prohlížeč, používá nainstalovaný Chrome/Edge.

**Spuštění – bez konzole, jinak by okno příkazového řádku bylo na liště a preflight by start odmítl:**
1. Zavřete příkazový řádek / PowerShell / Windows Terminal (po instalaci už není potřeba).
2. Stiskněte `Win+R` a zadejte (cestu upravte):
   `C:\cesta\eshop-screenshotter\.venv\Scripts\pythonw.exe -m eshopshot`
   (alternativa: vytvořte na ploše zástupce na tento příkaz s „Spustit: minimalizované“ a poté dvojklik).
3. V dialogu zadejte URL stránky a klikněte na Start. Dialog se zavře a aplikace sama pracuje.
4. Na konci se objeví okno s výsledkem a cestou do výstupní složky `output\<domena>\<datum_cas>\`.

Spuštění s parametry bez dialogu (také přes `pythonw.exe`, výsledek se zobrazí v okně):
```
pythonw.exe -m eshopshot --url https://eshop.cz/produkt/abc
```
Zastavení během běhu: vytvořte prázdný soubor `STOP` ve složce běhu, nebo zavřete okno prohlížeče.
Pozn.: z příkazového řádku (`python -m eshopshot`) jde aplikace spustit také, ale terminál bude na liště, takže ji
spusťte jen s `--skip-preflight` (jen pro vývoj, ne pro ostré snímky).

## Návod B) Windows PC bez Pythonu (samostatná aplikace)
Cílový počítač nepotřebuje Python ani instalaci, jen Chrome nebo Edge (Edge je součástí Windows 10/11).

**1. Získání `eshopshot.zip`** (jednorázově, na jakémkoli jiném počítači s Windows a Pythonem, nebo přes GitHub Actions):
- na počítači s Pythonem: ve složce projektu spusťte `build_exe.bat` → vznikne `dist\eshopshot.zip`,
- nebo na GitHubu: Actions → „build-windows-exe“ → Run workflow → stáhněte artefakt `eshopshot-windows`.

**2. Na cílovém počítači:**
1. Zkopírujte `eshopshot.zip` (USB, sdílená složka) a rozbalte ho do složky, kam smíte zapisovat (např. plocha).
   Nepouštějte exe z ZIP náhledu, nejdřív ho rozbalte.
2. Zavřete všechny programy kromě prohlížeče a MS Word.
3. Dvojklikem spusťte `eshopshot\eshopshot.exe`, zadejte URL stránky a klikněte na Start. (Při varování SmartScreen:
   „Další informace“ → „Přesto spustit“, pokud to politika dovolí.)
4. Výsledky najdete ve složce `output` vedle exe (když není zapisovatelná, v `Dokumenty\output`).
   Zastavení: soubor `STOP` ve složce běhu nebo zavření okna prohlížeče.

Když se po spuštění nic neobjeví: aplikace při pádu zobrazí okno s chybou a uloží ji do `%TEMP%\eshopshot_crash.log`
(Win+R → `%TEMP%`). Pokud nevznikne ani okno, ani log, exe zablokoval antivir/SmartScreen/AppLocker, nebo je zip
rozbalený neúplně (rozbalte znovu celou složku `eshopshot`, včetně `_internal`). Při pádu během běhu hledejte
`run.log` ve výstupní složce.

Zkušební běh po prvním nasazení: libovolná krátká stránka, např. kontakty.
Poznámky: použit je adresářový build (`--onedir`) místo `--onefile` (nerozbaluje se do TEMP, méně falešných poplachů
antiviru). Nepodepsané exe může zablokovat SmartScreen/antivir/AppLocker – nechte ho podepsat nebo povolit IT.
Web (spuštění z prohlížeče) není možné: stránka nemůže ovládat jiné weby, scrollovat je ani spolehlivě snímat plochu s lištou.

## Důležité pro správné snímky
- Konzole ani jiné okno nesmí být na liště – proto po startu neběží žádné GUI. Zastavení: vytvořte soubor `STOP`
  ve složce běhu, nebo zavřete okno prohlížeče.
- Zapněte v Nastavení Windows zobrazení data a času na liště a vypněte automatické skrývání lišty.
- Zapněte Nerušit/Focus Assist, aby nevyskakovala oznámení přes snímek.
- Pozor na připnuté ikony na liště: preflight je hlásí jako varování, ale nemusí být blokující.
- Stránka se načítá jedním tabem; CAPTCHA/bot-challenge se označí `needs_review` a je nutné ji
  vyřešit ručně (zkontrolujte snímky).
- LLM vision (`--llm`) posílá snímek **jen okna prohlížeče** (ne plochy) externí službě kompatibilní s OpenAI API;
  vyžaduje `ESHOPSHOT_LLM_API_KEY` (volitelně `ESHOPSHOT_LLM_MODEL`, `ESHOPSHOT_LLM_BASE_URL`). Ve výchozím stavu vypnuto.
- Aplikace nečte ani neřídí se robots.txt (chová se jako návštěvník s prohlížečem); používá pomalé tempo. Respektujte
  podmínky eshopu a právní rámec pořizování důkazů.

## Vývoj a testy
```
python -m venv .venv && .venv/bin/pip install -e .[dev]
.venv/bin/python -m pytest                        # potřebuje nainstalovaný Chrome; lokální mock eshop
.venv/bin/python -m eshopshot --url http://… --headless   # headless (bez plochy a bez preflightu) pro vývoj
```
Testy běží i na Linuxu (headless Chrome, snímání viewportu). Windows-specifické části (preflight přes WinAPI,
snímání plochy s lištou, tkinter dialog) je potřeba jednou ověřit ručně na Windows.
