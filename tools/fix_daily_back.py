#!/usr/bin/env python3
import os
import shutil
import time
from pathlib import Path
HOME = Path.home()
PRIVATE = HOME / "nyan-wallet-private"
ROOTS = [PRIVATE / "site-preparation", HOME / "domains/nyanwallet.ru/public_html"]
OLD = "<button class=\"nd-back\" aria-label=\"Назад\">‹</button>"
NEW = "<button type=\"button\" class=\"nd-back\" aria-label=\"Назад\"><svg width=\"22\" height=\"22\" viewBox=\"0 0 24 24\" fill=\"none\" aria-hidden=\"true\"><path d=\"M15 5l-7 7 7 7\" stroke=\"currentColor\" stroke-width=\"2.5\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/></svg></button>"
ADD = "\n/* Keep the back control inside the header on narrow screens. */\n.nd-view .nd-header { margin:0 !important; min-width:0; }\n.nd-view .nd-header > div { min-width:0; }\n.nd-view .nd-back {\n  position:static !important; transform:none !important;\n  display:grid !important; place-items:center;\n  width:44px !important; min-width:44px !important; height:44px !important;\n  flex:0 0 44px !important; padding:0 !important; margin:0 !important;\n  line-height:1 !important; border-radius:14px !important;\n  color:#852653 !important; background:#fff1f8 !important;\n}\n.nd-view .nd-back svg { display:block; pointer-events:none; }\n"

def main():
    if not all((r / "daily-v3.js").is_file() for r in ROOTS):
        raise SystemExit("Сначала установи Nyan Daily.")
    changes = {}
    for root in ROOTS:
        for name in ("daily-v3.js", "daily-v3.css", "index.html"):
            p = root / name
            old = p.read_text(encoding="utf-8")
            if name.endswith(".js"):
                new = old.replace(OLD, NEW)
            elif name.endswith(".css"):
                new = old if "Keep the back control inside the header" in old else old + ADD
            else:
                new = old.replace("daily-v3.js?v=1", "daily-v3.js?v=2").replace("daily-v3.css?v=1", "daily-v3.css?v=2")
            if new != old:
                changes[p] = new
    if not changes:
        print("Стрелка уже обновлена.")
        return
    backup = PRIVATE / ("daily-back-backup-" + time.strftime("%Y%m%d-%H%M%S"))
    backup.mkdir(mode=0o700, parents=True, exist_ok=False)
    saved = []
    try:
        for p in changes:
            dest = backup / p.relative_to(HOME)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p,dest)
            saved.append((p,dest))
        for p,s in changes.items():
            tmp = p.with_name(p.name + ".back-tmp")
            tmp.write_text(s, encoding="utf-8")
            shutil.copymode(p,tmp)
            os.replace(tmp,p)
    except Exception:
        for p,dest in saved:
            shutil.copy2(dest,p)
        raise
    print("ГОТОВО. Стрелка исправлена. Копия:", backup)

if __name__ == "__main__":
    main()
