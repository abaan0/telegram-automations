"""Prepare v2 in an existing clone, with preview by default. Never push or commit."""
import argparse
import shutil
import subprocess
from pathlib import Path

REMOVE = ['bot.py','notify.py','users.py','users.db','render.yaml','CASH_TRACKING_SETUP.md',
          'commands','services','scripts','tests/test_epic_games.py',
          '.github/workflows/btc-alert.yml','.github/workflows/epic-alert.yml','.github/workflows/steam-alert.yml']
COPY_ROOTS = ['core','monitors','tests','docs','.github','.env.example','.gitignore',
              'README.md','UPGRADE.md','CHANGELOG.md','CONTRIBUTING.md','LICENSE','requirements.txt']
BRANCH='v2/notification-first'


def git(repo,*args):
    result=subprocess.run(['git','-C',str(repo),*args],capture_output=True,text=True)
    if result.returncode:
        raise RuntimeError(f'Git command failed: {args[0]}\n{result.stderr.strip()}')
    return result.stdout.strip()


def source_files(source):
    for root in COPY_ROOTS:
        path=source/root
        for item in sorted(path.rglob('*') if path.is_dir() else [path]):
            if item.is_file() and '__pycache__' not in item.parts and not item.name.endswith(('.pyc','.pyo')):
                yield item


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--repo',required=True,type=Path);p.add_argument('--apply',action='store_true');args=p.parse_args()
    source=Path(__file__).resolve().parent;repo=args.repo.resolve()
    if repo==source or source.is_relative_to(repo):
        raise SystemExit('Extract the package outside the target repository.')
    if Path(git(repo,'rev-parse','--show-toplevel')).resolve()!=repo:
        raise SystemExit('Supply the root of the existing repository.')
    remote=git(repo,'remote','get-url','origin').lower().rstrip('/')
    if not (remote.endswith('github.com/abaan0/telegram-automations') or remote.endswith('github.com/abaan0/telegram-automations.git') or remote.endswith('github.com:abaan0/telegram-automations.git') or remote.endswith('github.com:abaan0/telegram-automations')):
        raise SystemExit('Destination is not the expected GitHub repository.')
    if git(repo,'branch','--show-current')!='main' or git(repo,'status','--porcelain'):
        raise SystemExit('Switch to a clean, up-to-date main branch first.')
    files=list(source_files(source))
    if not files or not (source/'core/runner.py').is_file():
        raise SystemExit('Incomplete replacement package.')
    print(f'Repository: {repo}\nNew branch: {BRANCH}\nPreserved: .git, .env, state/, unrelated files')
    print('\nRemove old tracked paths:');print('\n'.join(f'  {x}' for x in REMOVE))
    print('\nCopy replacement files:');print('\n'.join(f'  {x.relative_to(source)}' for x in files))
    if not args.apply:
        print('\nPreview only. Re-run with --apply after review.');return
    git(repo,'switch','-c',BRANCH)
    git(repo,'rm','-r','--ignore-unmatch','--',*REMOVE)
    for item in files:
        dest=repo/item.relative_to(source);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(item,dest)
    print('\nUpgrade files prepared. Review git status, run tests, commit, then publish the new branch. Nothing was committed or pushed.')


if __name__=='__main__':
    main()
