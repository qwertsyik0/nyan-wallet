#!/usr/bin/env python3
"""Update current UI currency wording, preserving transaction history and local edits."""
import argparse
import ast
import datetime
import os
import re
import shutil
import tempfile
from pathlib import Path

FRONT = {
 'about.js','activity_streak.js','advanced_features.js','app.js','daily_tasks.js',
 'features.js','fortune.js','giveaways.js','lapcoin-ui.js','lottery.js',
 'maintenance.js','nyan-future-vote.js','nyan-lavka.js','nyan-takeover.js',
 'nyanik-skins.js','privacy.js','redesign.js','transfer.js','vip-plus.js',
}
# These modules contain messages for new actions, not historical transaction rendering.
SERVER = {
 'backend_app.py','extended_features.py','transfers.py','giveaways.py',
 'lottery.py','nyan_lavka.py','nyanik_skins_shop.py','nyan_takeover.py',
 'nyan_takeover_auction.py','black_market.py','vip_plus.py',
 'instant_notifications.py','advanced_features.py','appeals.py',
}
# These pages belong to retired or historical modules and are intentionally excluded.
EXCLUDE_HTML = {
 'final-lavka.html','last-day.html','wallet-tools.html','wallet-plus.html',
 'prize-gifts.html','nyan-archive.html','halloween.html','black-market.html',
 'nyan-world-info.html','nyan-world-learn.html','nyan-world-survey.html',
}
VERSION='nyancoinwords20261231v3'
WORD = re.compile('лапкоин', re.IGNORECASE)
SCRIPT = re.compile(r'''(?i)(<script\b[^>]*\bsrc\s*=\s*["'])(?:\./)?([^/"'?#]+\.js)(\?[^"'#]*)?(#[^"']*)?(["'])''')

def renamed(text):
    def replace(m):
        word=m.group(0)
        return 'НЯНКОИН' if word.isupper() else ('Нянкоин' if word[0].isupper() else 'нянкоин')
    return WORD.sub(replace,text)

def patch_js(name, text):
    helper_marker='\n// Display only: stored names and transaction history remain unchanged.\n'
    head, sep, helper=text.partition(helper_marker)
    boost_marker='__NYAN_BOOST_MATCH_V3__'
    currency_marker='__NYAN_MAINTENANCE_MATCH_V3__'
    boost='(title.includes("x2 лапкоин") || title.includes("x2 нянкоин"))'
    currency='["лапкоинов", "нянкоинов"].includes(currencyName.textContent)'
    if name=='redesign.js':
        head=head.replace(boost,boost_marker)
        for word in ('лапкоин','нянкоин'):
            for quote in ('"', "'"):
                head=head.replace(f'title.includes({quote}x2 {word}{quote})',boost_marker)
    if name=='maintenance.js':
        head=head.replace(currency,currency_marker)
        for word in ('лапкоинов','нянкоинов'):
            head=head.replace(f'currencyName.textContent === "{word}"',currency_marker)
    result=renamed(head).replace(boost_marker,boost).replace(currency_marker,currency)
    if name=='features.js':
        result=result.replace('escapeHtml(reward.title)', 'escapeHtml(nyanCurrencyDisplay(reward.title))')
        result=result.replace('escapeHtml(reward.description || "")', 'escapeHtml(nyanCurrencyDisplay(reward.description || ""))')
        result=result.replace('${reward.title}»?', '${nyanCurrencyDisplay(reward.title)}»?')
    if name=='daily_tasks.js':
        result=result.replace('esc(task.title)', 'esc(nyanCurrencyDisplay(task.title))')
        result=result.replace('esc(task.description || "")', 'esc(nyanCurrencyDisplay(task.description || ""))')
    if sep:
        result += helper_marker + helper
    elif name in ('features.js','daily_tasks.js'):
        result += helper_marker + 'function nyanCurrencyDisplay(value) {\n  return String(value ?? "").replace(/лапкоин/gi, word => word === word.toUpperCase() ? "НЯНКОИН" : word[0] === word[0].toUpperCase() ? "Нянкоин" : "нянкоин");\n}\n'
    return result

def patch_html(text, scripts):
    def tag(m):
        if m.group(2) not in scripts: return m.group(0)
        query=m.group(3) or ''
        if re.search(r'(?:^\?|&)nyanwords=',query):
            query=re.sub(r'([?&]nyanwords=)[^&]*',r'\g<1>'+VERSION,query)
        else:
            query += ('&' if query else '?')+'nyanwords='+VERSION
        return m.group(1)+'./'+m.group(2)+query+(m.group(4) or '')+m.group(5)
    return SCRIPT.sub(tag,renamed(text))

def write_atomically(path, data, mode):
    fd,tmp=tempfile.mkstemp(prefix='.nyanwords-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f: f.write(data)
        os.chmod(tmp,mode)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--home',type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args()
    home=args.home or Path.home()
    private=home/'nyan-wallet-private'
    stage=private/'site-preparation'
    public=home/'domains/nyanwallet.ru/public_html'
    for root in (stage,public):
        if not (root/'index.html').is_file() or not (root/'app.js').is_file():
            raise RuntimeError('Не найдены главная страница или app.js: '+str(root))
    pending={}
    for root in (stage,public):
        present={name for name in FRONT if (root/name).is_file() and not (root/name).is_symlink()}
        for name in sorted(present):
            p=root/name; old=p.read_text(encoding='utf-8'); new=patch_js(name,old)
            if new!=old:pending[p]=new.encode('utf-8')
        for p in root.glob('*.html'):
            if p.is_symlink() or p.name in EXCLUDE_HTML:continue
            old=p.read_text(encoding='utf-8'); new=patch_html(old,present)
            if new!=old:pending[p]=new.encode('utf-8')
    for name in sorted(SERVER):
        p=stage/'server'/name
        if p.is_file() and not p.is_symlink():
            old=p.read_text(encoding='utf-8'); new=renamed(old)
            if new!=old:
                ast.parse(new, filename=str(p))
                pending[p]=new.encode('utf-8')
    # Repair two known historical renderers if an earlier broad replacement changed them.
    legacy=stage/'server'/'finance_workspace.py'
    if legacy.is_file() and not legacy.is_symlink():
        old=legacy.read_text(encoding='utf-8')
        new=old.replace('"Начисление нянкоинов" if request.action == "grant"', '"Начисление лапкоинов" if request.action == "grant"')
        if new!=old:
            ast.parse(new, filename=str(legacy)); pending[legacy]=new.encode('utf-8')
    receipt=stage/'server'/'wallet_tools.py'
    if receipt.is_file() and not receipt.is_symlink():
        old=receipt.read_text(encoding='utf-8')
        new=''.join(line.replace('нянкоин','лапкоин').replace('Нянкоин','Лапкоин') if 'Чек перевода' in line else line for line in old.splitlines(keepends=True))
        if new!=old:
            ast.parse(new, filename=str(receipt)); pending[receipt]=new.encode('utf-8')
    if not pending:
        print('Уже установлено: текущие подписи и версии файлов обновлены.')
        return
    backup=private/('nyancoin-wording-backup-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    backup.mkdir(mode=0o700)
    snapshots={}
    for path in pending:
        snapshots[path]=path.read_bytes()
        base=stage if path.is_relative_to(stage) else public
        dest=backup/('stage' if base==stage else 'public')/path.relative_to(base)
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(snapshots[path]);dest.chmod(0o600)
    changed=[]
    try:
        for p,new in pending.items():
            if p.read_bytes()!=snapshots[p]:raise RuntimeError('Файл изменился во время установки: '+str(p))
            write_atomically(p,new,p.stat().st_mode & 0o777);changed.append(p)
    except BaseException:
        for p in reversed(changed):write_atomically(p,snapshots[p],p.stat().st_mode & 0o777)
        raise
    print('ГОТОВО: название обновлено в текущих разделах кошелька.')
    print('Обновлено файлов:',len(changed))
    print('Резервная копия:',backup)
    print('База, балансы и сохранённые описания старых операций не изменялись.')
    print('Для новых серверных сообщений может понадобиться перезапуск Python веб-сервера в панели.')

if __name__=='__main__':
    try: main()
    except Exception as e:
        print('ОСТАНОВЛЕНО:',type(e).__name__,str(e))
        raise SystemExit(1)
