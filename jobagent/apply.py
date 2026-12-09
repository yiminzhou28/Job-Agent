"""Application assistant (human-in-the-loop).

Opens the application page in a VISIBLE browser with a persistent profile (so
your own logins on Workday/SuccessFactors/etc. are kept between runs), fills
every field it can match from profile.yaml, uploads CV + cover letter, then
STOPS. You check the form and click "Absenden/Submit" yourself.

Deliberate limits:
- never clicks the final submit button
- never types passwords or creates accounts for you
- no stealth / anti-detection tricks; when a CAPTCHA or bot check appears it
  pauses and lets you solve it
"""
from __future__ import annotations

import re
from pathlib import Path

from .config import ROOT

BROWSER_PROFILE = ROOT / "data" / "browser-profile"

CAPTCHA_SELECTORS = [
    "iframe[src*='recaptcha']", "iframe[src*='hcaptcha']", "iframe[src*='challenges.cloudflare.com']",
    "div.g-recaptcha", "div.h-captcha", "#cf-challenge-running", "[data-sitekey]",
]

# field key -> regexes matched against label / name / id / placeholder / aria-label
FIELD_PATTERNS: dict[str, list[str]] = {
    "first_name": [r"first.?name", r"vorname", r"given.?name"],
    "last_name": [r"last.?name", r"nachname", r"family.?name", r"surname"],
    "full_name": [r"^name$", r"full.?name", r"vollständiger name", r"ihr name"],
    "email": [r"e-?mail"],
    "phone": [r"phone", r"telefon", r"mobil", r"handy"],
    "street": [r"street", r"straße", r"strasse", r"address.?line", r"adresse"],
    "postal_code": [r"zip", r"postal", r"postleitzahl", r"\bplz\b"],
    "city": [r"\bcity\b", r"\bort\b", r"stadt", r"wohnort"],
    "country": [r"country", r"\bland\b"],
    "linkedin": [r"linkedin"],
    "github": [r"github", r"portfolio", r"website"],
    "start_date": [r"start.?date", r"eintritt", r"verfügbar", r"available", r"frühest"],
    "salary": [r"salary", r"gehalt", r"vergütung", r"compensation"],
}

FILE_PATTERNS = {
    "cv": [r"resume", r"\bcv\b", r"lebenslauf"],
    "cover_letter": [r"cover", r"anschreiben", r"motivation"],
}


def _values(profile: dict) -> dict:
    p = profile.get("personal", {})
    prefs = profile.get("preferences", {})
    return {
        "first_name": p.get("first_name", ""), "last_name": p.get("last_name", ""),
        "full_name": f"{p.get('first_name', '')} {p.get('last_name', '')}".strip(),
        "email": p.get("email", ""), "phone": p.get("phone", ""),
        "street": p.get("street", ""), "postal_code": p.get("postal_code", ""),
        "city": p.get("city", ""), "country": p.get("country", ""),
        "linkedin": p.get("linkedin", ""), "github": p.get("github", ""),
        "start_date": prefs.get("start_date", ""), "salary": prefs.get("salary", ""),
    }


def match_field(descriptor: str) -> str | None:
    d = descriptor.lower()
    if re.search(r"password|passwort|kennwort", d):
        return None  # never touch password fields
    for key, pats in FIELD_PATTERNS.items():
        if any(re.search(p, d) for p in pats):
            return key
    return None


def match_file(descriptor: str) -> str | None:
    d = descriptor.lower()
    for key, pats in FILE_PATTERNS.items():
        if any(re.search(p, d) for p in pats):
            return key
    return None


_DESCRIBE_JS = """
els => els.map(e => {
  let label = '';
  if (e.id) { const l = document.querySelector(`label[for="${CSS.escape(e.id)}"]`); if (l) label = l.innerText; }
  if (!label) { const l = e.closest('label'); if (l) label = l.innerText; }
  if (!label) { const p = e.closest('div,fieldset,li'); if (p) { const l = p.querySelector('label,legend'); if (l) label = l.innerText; } }
  return [label, e.name||'', e.id||'', e.placeholder||'', e.getAttribute('aria-label')||'', e.type||''].join(' | ');
})
"""


def has_captcha(page) -> bool:
    return any(page.locator(sel).count() > 0 for sel in CAPTCHA_SELECTORS)


def fill_page(page, profile: dict, files: dict[str, Path]) -> list[str]:
    """Fill what we can on the current page. Returns a log of actions."""
    from .answers import load_answers, answer_for
    values = _values(profile)
    bank = load_answers()
    log: list[str] = []
    inputs = page.locator("input:not([type=hidden]):not([type=submit]):not([type=button]), textarea")
    descs = inputs.evaluate_all(_DESCRIBE_JS)
    for i, desc in enumerate(descs):
        el = inputs.nth(i)
        try:
            if not el.is_visible():
                continue
            typ = (el.get_attribute("type") or "").lower()
            if typ == "file":
                key = match_file(desc) or ("cv" if "cv" in files and not log_has(log, "cv") else None)
                if key and key in files and files[key].exists():
                    el.set_input_files(str(files[key]))
                    log.append(f"uploaded {key}: {files[key].name}")
                continue
            if typ in ("checkbox", "radio"):
                continue  # consent boxes etc. are yours to tick
            key = match_field(desc)
            if key and values.get(key) and not el.input_value():
                el.fill(str(values[key]))
                log.append(f"filled {key}")
            elif not key and not el.input_value() and not re.search(r"passwort|password", desc, re.I):
                ans = answer_for(desc.split(" | ")[0] or desc, bank)
                if ans:
                    el.fill(ans)
                    log.append(f"answered: {desc.split(' | ')[0][:50]}")
        except Exception as e:  # a single odd field must not stop the run
            log.append(f"skip field ({e.__class__.__name__})")
    return log


def log_has(log: list[str], key: str) -> bool:
    return any(f"uploaded {key}" in l for l in log)


def assist(url: str, profile: dict, files: dict[str, Path], headless: bool = False) -> list[str]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise SystemExit("Playwright fehlt: pip install playwright && playwright install chromium") from e

    BROWSER_PROFILE.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(str(BROWSER_PROFILE), headless=headless,
                                                    viewport={"width": 1280, "height": 900})
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(url, wait_until="domcontentloaded")
        print(f"\n→ {url}")
        print("Wenn eine Anmeldung nötig ist: bitte selbst einloggen (Passwörter tippe ich nie).")
        all_log: list[str] = []
        while True:
            if has_captcha(page):
                input("⚠ CAPTCHA / Bot-Check erkannt — bitte im Browser lösen, dann Enter …")
            log = fill_page(page, profile, files)
            all_log += log
            print("  " + ("\n  ".join(log) if log else "(nichts Passendes zum Ausfüllen gefunden)"))
            cmd = input("\n[Enter] = diese Seite erneut ausfüllen (z. B. nach 'Weiter')   "
                        "[s] = ich habe abgeschickt   [q] = abbrechen\n> ").strip().lower()
            if cmd == "s":
                all_log.append("SUBMITTED_BY_USER")
                break
            if cmd == "q":
                break
        ctx.close()
    return all_log
