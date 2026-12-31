#!/usr/bin/env python3
import os
import shutil
import time
from pathlib import Path

CSS_CONTENT = "/* Nyan Wallet • pastel glass */\n:root {\n  --ng-ink: #682342;\n  --ng-muted: #87546d;\n  --ng-accent: #a52e62;\n  --ng-edge: rgba(180, 102, 143, .25);\n  --ng-surface: linear-gradient(145deg, rgba(255,255,255,.92), rgba(255,237,247,.72) 58%, rgba(244,232,255,.65));\n  --ng-shadow: 0 12px 32px rgba(116,44,86,.10), inset 0 1px 0 rgba(255,255,255,.95);\n}\nhtml { background: #faeaf3; }\nbody {\n  color: var(--ng-ink);\n  background:\n    radial-gradient(ellipse at 4% 4%, rgba(255,255,255,.95), transparent 33%),\n    radial-gradient(ellipse at 98% 17%, rgba(248,168,210,.48), transparent 38%),\n    radial-gradient(ellipse at 2% 55%, rgba(210,193,248,.42), transparent 40%),\n    radial-gradient(ellipse at 90% 92%, rgba(255,215,221,.75), transparent 40%),\n    linear-gradient(155deg,#fff3f8,#f7e7f2 54%,#f0e9fb) !important;\n  background-attachment: scroll !important;\n  min-height: 100vh;\n}\nbody .app { padding-bottom: max(32px, env(safe-area-inset-bottom, 0px)); }\nbody .logo { color: #962752; letter-spacing: -.045em; }\nbody .username, body .balance-label, body .wallet-card-type { color: var(--ng-muted); }\nbody :is(.balance-card,.balance-card.is-owner) {\n  background:\n    radial-gradient(ellipse at 95% 0%,rgba(255,255,255,.95),transparent 38%),\n    radial-gradient(ellipse at 0% 100%,rgba(215,193,255,.65),transparent 48%),\n    linear-gradient(125deg,#fff5fa 0%,#f9cfe5 43%,#edd7f9 73%,#ffe8ef 100%) !important;\n  border: 1px solid rgba(255,255,255,.92) !important;\n  border-radius: 30px !important;\n  box-shadow: 0 20px 46px rgba(142,54,104,.19), inset 0 1px 0 #fff, inset 0 -1px 0 rgba(164,76,125,.2) !important;\n}\nbody :is(.balance-card,.balance-card.is-owner)::before {\n  width: 220px; height: 220px; right: -78px; top: -105px;\n  border: 22px solid rgba(255,255,255,.32);\n  box-shadow: 0 0 0 16px rgba(255,255,255,.13);\n}\nbody .wallet-card-mark, body .wallet-status, body .username {\n  background: linear-gradient(145deg,rgba(255,255,255,.9),rgba(255,233,246,.65));\n  border-color: rgba(255,255,255,.85);\n  box-shadow: inset 0 1px 0 #fff, 0 4px 14px rgba(125,48,92,.08);\n}\nbody .balance-card.is-owner .wallet-status {\n  color: white; background: linear-gradient(135deg,#a72e64,#793b85);\n}\nbody .balance { color: #712247; text-shadow: 0 1px 0 rgba(255,255,255,.8); }\nbody :is(.nyan-home-panel,.nyan-home-today-card,.nyan-home-more-button,\n .nyan-home-elections,.ny-section,.ny-stat,.ny-quick button,.earn-card,\n .promo-card,.transaction-row,.wallet-card-mark,.nyan-admin-toggle,\n .nyan-home-v2 button,.card,.panel,.section-card,.task-card,.achievement-card,\n .vip-card,.profile-card,.subpage-header) {\n  border: 1px solid var(--ng-edge) !important;\n  border-radius: 20px !important;\n  background: var(--ng-surface) !important;\n  box-shadow: var(--ng-shadow) !important;\n}\nbody :is(.nyan-home-panel,.ny-section,.panel,.section-card) { border-radius: 25px !important; }\nbody :is(.nyan-home-panel-title,.nyan-home-today-value,.ny-section-title,.ny-stat-value) { color: var(--ng-ink); }\nbody :is(.nyan-home-panel-note,.nyan-home-today-meta,.nyan-home-today-kicker,.ny-stat-label) { color: var(--ng-muted); }\nbody :is(input:not([type=checkbox]):not([type=radio]):not([type=range]),textarea,select) {\n  color: var(--ng-ink);\n  background: rgba(255,255,255,.76) !important;\n  border: 1px solid var(--ng-edge) !important;\n  border-radius: 15px !important;\n  box-shadow: inset 0 1px 3px rgba(111,38,78,.06), 0 2px 8px rgba(111,38,78,.04);\n}\nbody :is(input,textarea)::placeholder { color: #90667c; }\nbody :is(button,a,input,textarea,select):focus-visible {\n  outline: 2px solid #a52e62 !important; outline-offset: 3px;\n}\nbody :is(.primary-action,.primary-button,.btn-primary,.nyan-primary) {\n  background: linear-gradient(125deg,#b73570,#a74488 55%,#80539c) !important;\n  color: #fff !important;\n  border: 1px solid rgba(255,255,255,.45) !important;\n  border-radius: 16px !important;\n  box-shadow: 0 8px 20px rgba(150,47,105,.24), inset 0 1px 0 rgba(255,255,255,.3) !important;\n}\nbody :is(.ny-progress,.nyan-home-tasks-track) { background: rgba(153,81,126,.15); }\nbody :is(.ny-progress,.nyan-home-tasks-track)>span {\n  background: linear-gradient(90deg,#d95b98,#a74c9e,#8866bb) !important;\n}\n@supports not (backdrop-filter: blur(1px)) {\n  body :is(.nyan-home-panel,.ny-section,.panel,.section-card) { background-color: #fff2f8; }\n}\n@media (max-width: 380px) {\n  body :is(.balance-card,.balance-card.is-owner) { border-radius: 24px !important; }\n}\n@media (prefers-reduced-motion: reduce) {\n  body *, body *::before, body *::after { scroll-behavior: auto !important; }\n}\n\n/* Lightweight glass only on home navigation buttons. */\nbody .nyan-home-more-button {\n  background: linear-gradient(135deg,rgba(255,255,255,.82),rgba(255,228,244,.65),rgba(234,221,255,.68)) !important;\n  border: 1px solid rgba(255,255,255,.9) !important;\n  box-shadow: 0 3px 9px rgba(116,44,86,.09), inset 0 1px 0 rgba(255,255,255,.9) !important;\n  -webkit-backdrop-filter: blur(5px);\n  backdrop-filter: blur(5px);\n}\n@supports not (backdrop-filter: blur(1px)) {\n  body .nyan-home-more-button { background: linear-gradient(135deg,#fff5fa,#f2e7ff) !important; }\n}\n\n/* Disable blur inherited from older stylesheets. */\nbody *, body *::before, body *::after {\n  -webkit-backdrop-filter: none !important;\n  backdrop-filter: none !important;\n}\nbody .nyan-home-more-button {\n  -webkit-backdrop-filter: blur(5px) !important;\n  backdrop-filter: blur(5px) !important;\n}\n\n/* Center labels inside the rounded More menu buttons. */\nbody .nyan-home-more .nyan-home-more-button {\n  align-items: center !important;\n  justify-content: center !important;\n  text-align: center !important;\n  padding: 12px 14px !important;\n  min-width: 0;\n  box-sizing: border-box;\n}\nbody .nyan-home-more .nyan-home-more-label {\n  display: block;\n  text-align: center;\n  min-width: 0;\n  overflow-wrap: anywhere;\n}\n\nbody .nyan-home-more .nyan-home-more-button { position: relative; }\nbody .nyan-home-more .nyan-home-badge { position: absolute; right: 6px; top: 5px; }\n\n/* Subpage heading panels: allow text to wrap and grow. */\nbody .subpage-header {\n  box-sizing: border-box !important;\n  min-height: 76px !important;\n  height: auto !important;\n  padding: 14px 18px !important;\n  gap: 12px !important;\n  align-items: center !important;\n  overflow: visible !important;\n  border-radius: 26px !important;\n}\nbody .subpage-header > :not(.back-button) {\n  min-width: 0;\n  flex: 1 1 auto;\n}\nbody .subpage-header .page-title {\n  line-height: 1.2 !important;\n  overflow-wrap: anywhere;\n  white-space: normal !important;\n}\nbody .subpage-header .page-subtitle {\n  line-height: 1.35 !important;\n  white-space: normal !important;\n  overflow-wrap: anywhere;\n}\nbody .subpage-header .back-button { flex: 0 0 44px; }\n@media (max-width: 360px) {\n  body .subpage-header { padding: 12px 14px !important; }\n}\n"
HOME = Path.home()
PRIVATE = HOME / "nyan-wallet-private"
APP = PRIVATE / "site-preparation"
WEB = HOME / "domains/nyanwallet.ru/public_html"
LINK = '<link rel="stylesheet" href="./nyan-glass.css?v=20261231-4" data-nyan-glass>'

def update_html(text):
    import re
    text = re.sub(r'<link\b[^>]*data-nyan-glass[^>]*>\s*', '', text)
    if '</head>' not in text:
        return text
    return text.replace('</head>', LINK + '\n</head>', 1)

def main():
    if not (WEB / "index.html").is_file() or not (APP / "server").is_dir():
        raise SystemExit("Папки кошелька не найдены. Изменений нет.")
    changes = {}
    for root in (APP, WEB):
        changes[root / "nyan-glass.css"] = CSS_CONTENT
        for p in root.glob("*.html"):
            old = p.read_text(encoding="utf-8")
            new = update_html(old)
            if new != old:
                changes[p] = new
    changes = {p: s for p, s in changes.items() if not p.exists() or p.read_text(encoding="utf-8") != s}
    if not changes:
        print("Дизайн уже установлен.")
        return
    backup = PRIVATE / ("heading-backup-" + time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(mode=0o700, parents=True, exist_ok=False)
    saved = {}
    try:
        for p in changes:
            if p.exists():
                dest = backup / p.relative_to(HOME)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
                saved[p] = dest
            else:
                saved[p] = None
        for p, content in changes.items():
            tmp = p.with_name(p.name + ".glass-tmp")
            tmp.write_text(content, encoding="utf-8")
            if p.exists():
                shutil.copymode(p, tmp)
            os.replace(tmp, p)
    except Exception:
        for p, dest in saved.items():
            if dest is not None:
                shutil.copy2(dest, p)
            elif p.exists():
                p.unlink()
        raise
    print("ГОТОВО. Обновлено файлов:", len(changes))
    print("Резервная копия:", backup)
    print("Закрой и заново открой кошелёк в Telegram.")

if __name__ == "__main__":
    main()
