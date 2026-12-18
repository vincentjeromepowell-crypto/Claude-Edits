"""Make a clean copy of this repo to give to someone else, without your personal data.

    python3 -I pipeline/make_shareable.py DEST [--no-git]

DEST must be a new or empty folder. The copy has:
  - every committed file of this repo (git ls-files), so commit your changes first;
  - config.json reset to config.example.json (they fill in their own name and Drive folders);
  - empty B-roll, campaign-assets and sounds catalogs (yours describe your own files and brand deals);
  - pipeline/overnight.json with today's start date; the caption, overlay and hook-text defaults are kept;
  - none of the files measured from the Sideshift reference edit (its spec, report and the image lifted from it).
Then it makes DEST a git repo with one commit (unless --no-git), ready to push to a new GitHub repo.

Last, it searches the copy for anything still personal: your name from config.json, your GitHub account,
and any Drive file or folder id from your config or catalogs. Each hit is printed with its file and line.
Read them before you share: the copy is only as clean as that list.
"""
import datetime, json, os, re, shutil, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEAVE_OUT = {'pipeline/spec_sideshift.json', 'pipeline/autocut_report_sideshift.json',
             'pipeline/assets/hacker_card_from_reference.png'}
ID = re.compile(r'\b1[A-Za-z0-9_-]{24,}\b')          # Drive file and folder ids


def git(*a, cwd=ROOT):
    return subprocess.run(['git', *a], cwd=cwd, check=True, capture_output=True, text=True).stdout


def personal_strings():
    """What counts as personal: the owner's name, GitHub account and every Drive id they have recorded."""
    cfg = json.load(open(os.path.join(ROOT, 'config.json')))
    out = {cfg.get('name', '')}
    remote = subprocess.run(['git', 'remote', 'get-url', 'origin'], cwd=ROOT, capture_output=True, text=True).stdout
    m = re.search(r'github\.com[/:]([^/]+)/', remote) or re.search(r'/git/([^/]+)/', remote)
    if m: out.add(m.group(1))
    for v in (cfg.get('drive') or {}).values():
        if ID.fullmatch(str(v)): out.add(v)
    for cat in ('broll/catalog.json', 'sounds/catalog.json'):
        p = os.path.join(ROOT, cat)
        if os.path.exists(p): out |= set(ID.findall(open(p).read()))
    return {s for s in out if s and len(s) > 2}


def scan(dest, needles):
    hits = []
    for base, dirs, files in os.walk(dest):
        dirs[:] = [d for d in dirs if d != '.git']
        for f in files:
            p = os.path.join(base, f)
            try: lines = open(p, encoding='utf-8').read().splitlines()
            except (UnicodeDecodeError, OSError): continue
            for i, line in enumerate(lines, 1):
                found = [n for n in needles if re.search(r'(?<![A-Za-z0-9_-])' + re.escape(n) + r'(?![A-Za-z0-9_-])', line, re.I)]
                if found: hits.append(f"{os.path.relpath(p, dest)}:{i}: {', '.join(sorted(found))}")
    return hits


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if len(args) != 1: sys.exit(__doc__)
    dest = os.path.abspath(args[0])
    if os.path.exists(dest) and os.listdir(dest): sys.exit(f'{dest} is not empty')
    if git('status', '--porcelain', '--untracked-files=no').strip():
        print('note: you have uncommitted changes; the copy has only what is committed', file=sys.stderr)

    files = [f for f in git('ls-files', '-z').split('\0') if f and f not in LEAVE_OUT]
    for f in files:
        os.makedirs(os.path.dirname(os.path.join(dest, f)) or dest, exist_ok=True)
        subprocess.run(['git', 'show', f'HEAD:{f}'], cwd=ROOT, check=True,
                       stdout=open(os.path.join(dest, f), 'wb'))
        if os.path.exists(os.path.join(ROOT, f)): shutil.copymode(os.path.join(ROOT, f), os.path.join(dest, f))

    shutil.copy(os.path.join(ROOT, 'config.example.json'), os.path.join(dest, 'config.json'))
    for cat in ('broll/catalog.json', 'sounds/catalog.json'):
        open(os.path.join(dest, cat), 'w').write('[]\n')
    # the copy's own catalog.py and sounds.py rewrite the readable pages from the empty catalogs
    subprocess.run([sys.executable, '-I', 'pipeline/catalog.py', 'md'], cwd=dest, check=True)
    subprocess.run([sys.executable, '-I', '-c', 'import sys; sys.path.insert(0, "pipeline"); import sounds; sounds.save([])'],
                   cwd=dest, check=True)
    p = os.path.join(dest, 'pipeline', 'overnight.json')
    s = open(p).read()
    open(p, 'w').write(re.sub(r'"start_date": "[^"]*"', f'"start_date": "{datetime.date.today().isoformat()}"', s))

    hits = scan(dest, personal_strings())
    if '--no-git' not in sys.argv:
        git('init', '-q', '-b', 'main', cwd=dest)
        git('add', '-A', cwd=dest)
        git('-c', 'user.name=Claude-Edits', '-c', 'user.email=claude-edits@users.noreply.github.com',
            'commit', '-q', '-m', 'Claude-Edits: shareable copy', cwd=dest)
    print(f'clean copy in {dest}: {len(files)} files, catalogs empty, config.json to fill in (SETUP.md)')
    if hits:
        print(f'\n{len(hits)} line(s) still look personal; read them before you share:')
        print('\n'.join('  ' + h for h in hits))
    else:
        print('no personal names or Drive ids found in the copy')


if __name__ == '__main__':
    main()
