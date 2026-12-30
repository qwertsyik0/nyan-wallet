from pathlib import Path
import re, shutil, datetime, os, tempfile
home=Path.home()
private=home/'nyan-wallet-private'
roots=[private/'site-preparation',home/'domains/nyanwallet.ru/public_html']
assert all((r/'index.html').is_file() for r in roots), 'Site roots missing'
backup=private/('currency-names-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
backup.mkdir(mode=0o700)
changes=[]
for i,root in enumerate(roots):
    for p in root.rglob('*'):
        if not p.is_file() or p.is_symlink() or p.suffix.lower() not in {'.js','.html','.css','.py'}: continue
        rel=p.relative_to(root)
        if any(x.startswith('.') or x in {'tools','tests','__pycache__','node_modules','migrations','backups','venv'} for x in rel.parts): continue
        if p.suffix=='.py' and rel.parts[0]!='server': continue
        old=p.read_bytes()
        try: s=old.decode('utf-8')
        except UnicodeError: continue
        new=re.sub(r'(?i)лапкоин',lambda m:'НЯНКОИН' if m[0].isupper() else 'Нянкоин' if m[0][0].isupper() else 'нянкоин',s)
        if new==s: continue
        if p.suffix=='.py': compile(new,str(p),'exec')
        target=backup/str(i)/rel
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,target)
        changes.append((p,old,new.encode('utf-8')))
done=[]
try:
    for p,old,new in changes:
        if p.read_bytes()!=old: raise RuntimeError('Concurrent modification: '+str(p))
        fd,tmp=tempfile.mkstemp(dir=p.parent)
        with os.fdopen(fd,'wb') as f: f.write(new)
        os.chmod(tmp,p.stat().st_mode & 0o777)
        os.replace(tmp,p)
        done.append((p,old))
except BaseException:
    for p,old in reversed(done): p.write_bytes(old)
    raise
print('ГОТОВО. Файлов:',len(done),'Резервная копия:',backup)
print('База и балансы не изменены. Старые подписи, формируемые кодом, могут измениться.')
