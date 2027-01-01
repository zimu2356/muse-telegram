"""Safe backup and one-step rollback helper for muse-telegram. Python 3.9+, stdlib."""
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from group import exclusive, Failure, VERSION, build_hash


def safe_dir(path, must_exist=True):
    p = Path(path).expanduser()
    if p.is_symlink():
        raise Failure('symlink_not_allowed')
    if must_exist and not p.is_dir():
        raise Failure('missing_directory')
    return p


def snapshot(skill_dir, backup_root):
    src = safe_dir(skill_dir, must_exist=True)
    broot = safe_dir(backup_root, must_exist=False)
    broot.mkdir(parents=True, exist_ok=True, mode=0o700)
    if src.resolve() == broot.resolve() or src.resolve() in broot.resolve().parents:
        raise Failure('backup_inside_skill')
    stamp = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime('%Y%m%d-%H%M%S')
    dest = broot / (src.name + '-backup-' + stamp)
    if dest.exists():
        raise Failure('backup_exists')
    shutil.copytree(src, dest, symlinks=False, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    meta = dict(created=stamp, source=str(src.resolve()), backup=str(dest.resolve()),
                version=VERSION, build=build_hash())
    (broot / 'latest.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), 'utf8')
    return dict(status='backed_up', **meta)


def restore(data_root, skill_dir, backup_dir=None, backup_root=None):
    data_root = Path(data_root).expanduser()
    data_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    (data_root / 'paused').write_text('manual', 'utf8')
    with exclusive(data_root):
        if backup_dir:
            src = safe_dir(backup_dir, must_exist=True)
        else:
            broot = safe_dir(backup_root, must_exist=True)
            latest = broot / 'latest.json'
            if not latest.is_file():
                raise Failure('no_backup_manifest')
            meta = json.loads(latest.read_text('utf8'))
            src = safe_dir(meta['backup'], must_exist=True)
        target = safe_dir(skill_dir, must_exist=False)
        if src.resolve() == target.resolve():
            raise Failure('same_directory')
        target.parent.mkdir(parents=True, exist_ok=True)
        stage = target.parent / (target.name + '.restore-tmp')
        old = target.parent / (target.name + '.failed-new')
        if stage.exists():
            shutil.rmtree(stage)
        shutil.copytree(src, stage, symlinks=False)
        if old.exists():
            shutil.rmtree(old)
        try:
            if target.exists():
                target.rename(old)
            stage.rename(target)
        except Exception:
            if old.exists() and not target.exists():
                old.rename(target)
            raise
        if old.exists():
            shutil.rmtree(old)
    return dict(status='restored', skill_dir=str(target), from_backup=str(src),
                note='用户数据与凭据未动；请先停掉新版补挂和成长定时任务，再按旧版方式恢复监听。')


if __name__ == '__main__':
    os.umask(0o077)
    try:
        cmd = sys.argv[1]
        raw = sys.stdin.buffer.read(16385) if not sys.stdin.isatty() else b''
        cfg = json.loads(raw or b'{}')
        default_skill = Path(__file__).resolve().parent.parent
        default_broot = Path.home() / 'workspace' / 'muse-telegram-backups'
        default_data = Path.home() / 'workspace' / 'muse-telegram-data'
        if cmd == 'backup':
            res = snapshot(cfg.get('skill_dir', default_skill), cfg.get('backup_root', default_broot))
        elif cmd == 'restore':
            res = restore(cfg.get('data_root', default_data), cfg.get('skill_dir', default_skill),
                          cfg.get('backup_dir'), cfg.get('backup_root', default_broot))
        else:
            raise Failure('bad_command')
    except Failure as exc:
        res = dict(status='error', code=exc.code)
    except Exception:
        res = dict(status='error', code='local_or_input_error')
    print(json.dumps(res, ensure_ascii=False))
