#!/usr/bin/env python3
"""Install the Nyancoin image without replacing local application changes."""
import argparse
import hashlib
import os
import re
import shutil
import sys
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path

EXPECTED = '17090ae189b61be8bcbae060f93a5d610afd4ca0eea39e7fc7c93d5d791989b1'
OLD_GIT_BLOB = '8b263ef8b93c95041b93ee73db9070f12ac2391d'
URL = 'https://raw.githubusercontent.com/qwertsyik0/nyan-wallet/main/assets/lapcoin/lapcoin.webp'
VERSION = 'nyancoin20261231t2'
JS = ('lapcoin-ui.js', 'achievements.js', 'fortune.js', 'nyan-lavka.js')

def git_blob(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()

def cache_js(text):
    return re.sub(r'(assets/lapcoin/lapcoin\.webp)(?:\?v=nyancoin20261231(?:t2)?)?', r'\1?v=' + VERSION, text)

def cache_html(text):
    names = '|'.join(re.escape(n) for n in JS)
    pattern = r'(?P<prefix>\bsrc=["\'][^"\']*(?:' + names + r'))(?P<query>\?[^"\']*)?(?P<quote>["\'])'
    def replace(m):
        query = m.group('query') or ''
        if 'nyancoin=' in query:
            query = re.sub(r'([?&]nyancoin=)[^&]*', r'\g<1>' + VERSION, query)
        else:
            query += ('&' if query else '?') + 'nyancoin=' + VERSION
        return m.group('prefix') + query + m.group('quote')
    return re.sub(pattern, replace, text)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--asset', type=Path, help='local asset for offline verification')
    args=parser.parse_args()
    private=Path.home()/'nyan-wallet-private'
    roots=[private/'site-preparation',Path.home()/'domains/nyanwallet.ru/public_html']
    if not all((root/'index.html').is_file() and (root/'assets/lapcoin/lapcoin.webp').is_file() for root in roots):
        raise RuntimeError('Не найдены подготовленная копия и опубликованный сайт')
    if args.asset:
        data=args.asset.read_bytes()
    else:
        with urllib.request.urlopen(URL,timeout=45) as response:
            data=response.read(5_000_001)
    if len(data)>5_000_000 or hashlib.sha256(data).hexdigest()!=EXPECTED:
        raise RuntimeError('Изображение не прошло проверку целостности')
    pending={}
    for root in roots:
        asset=root/'assets/lapcoin/lapcoin.webp'
        old=asset.read_bytes()
        if old!=data and git_blob(old) not in (OLD_GIT_BLOB, '0832f22239d1a1621c9f196330f9b24863db24ed'):
            raise RuntimeError('Текущее изображение неожиданно изменено: '+str(asset))
        if old!=data: pending[asset]=data
        for name in JS:
            path=root/name
            if path.exists():
                original=path.read_text(encoding='utf-8')
                changed=cache_js(original)
                if name=='achievements.js': changed=changed.replace('alt="лапкоин"','alt="нянкоин"')
                if changed!=original:pending[path]=changed.encode('utf-8')
        for path in root.glob('*.html'):
            original=path.read_text(encoding='utf-8')
            changed=cache_html(original)
            if changed!=original:pending[path]=changed.encode('utf-8')
    if not pending:
        print('Уже установлено: изображение нянкоина и версии файлов актуальны.')
        return
    backup=private/('nyancoin-image-backup-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
    backup.mkdir(mode=0o700)
    snapshots={}
    for path in pending:
        old=path.read_bytes()
        snapshots[path]=old
        root=next(r for r in roots if path.is_relative_to(r))
        rel=Path('stage' if root==roots[0] else 'public')/path.relative_to(root)
        target=backup/rel
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(old)
        target.chmod(0o600)
    changed=[]
    try:
        for path,data_out in pending.items():
            if path.read_bytes()!=snapshots[path]:
                raise RuntimeError('Файл изменился во время установки: '+str(path))
            fd,tmp=tempfile.mkstemp(prefix='.nyancoin-',dir=path.parent)
            try:
                with os.fdopen(fd,'wb') as f:f.write(data_out)
                os.chmod(tmp,path.stat().st_mode & 0o777)
                os.replace(tmp,path)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
            changed.append(path)
    except BaseException:
        for path in reversed(changed):
            path.write_bytes(snapshots[path])
        raise
    print('ГОТОВО: изображение нянкоина установлено на сайт и в подготовительную копию.')
    print('Обновлено файлов:',len(changed))
    print('Резервная копия:',backup)
    print('Балансы, цены, бот и база не менялись.')

if __name__=='__main__':
    try:main()
    except Exception as error:
        print('ОСТАНОВЛЕНО:', type(error).__name__, str(error))
        raise SystemExit(1)
