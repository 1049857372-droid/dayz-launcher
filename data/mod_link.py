# -*- coding: utf-8 -*-
"""
mod_link.py — 用目录联接（Junction）让客户端与服务端共享同一份模组

原理：模组实体只保留在 <ROOT>/模组/@XXX，
      <ROOT>/DayZ/@XXX 与 <ROOT>/DayZServer/@XXX 建成 Junction 指向它。
      引擎用普通文件 IO 读取，NTFS 层透明解析，等效于真实目录。

用法
----
在整合包根目录（F:\\games\\DAYZ1.30）下执行；放在 data\\ 里也行，脚本会自动
向上找含「模组」子目录的那层当根，不依赖当前工作目录，也不写死盘符。

python data\\mod_link.py --check          仅体检，不改任何东西
python data\\mod_link.py --apply          建立/修复全部联接（幂等，已存在则跳过）
python data\\mod_link.py --apply --only @CF   只对单个模组操作（先小范围验证）
python data\\mod_link.py --rollback       拆除联接（只删链接，不动源目录）
python data\\mod_link.py --rollback --force-dir   连真实目录也一并报告（不自动删，仅提示）
python data\\mod_link.py --materialize    把链接展开成实体副本（打包/分发前必做）

安全边界
--------
· 建链用 cmd /c mklink /J，不需要管理员权限（已实测）
· 拆链用 cmd /c rmdir，只删链接本身，绝不进入目标（已实测）
· 目标位置若已是真实目录且内容与源不一致，直接报冲突并跳过，绝不覆盖
"""

import argparse
import os
import subprocess
import sys


def _find_root(start):
    """从脚本所在目录向上找含「模组」子目录的那一层作为整合包根。

    这样脚本放根目录、放 data\\ 子目录都能直接用，不依赖当前工作目录，
    也不必写死 F:\\games\\DAYZ1.30（换盘符、改目录、给买家都还能跑）。
    """
    d = start
    for _ in range(3):
        if os.path.isdir(os.path.join(d, "模组")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return start


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = _find_root(HERE)
SRC = os.path.join(ROOT, "模组")
TARGETS = [("客户端", os.path.join(ROOT, "DayZ")),
           ("服务端", os.path.join(ROOT, "DayZServer"))]


def run(cmd):
    """跑 cmd 内建命令，返回 (ok, out)"""
    p = subprocess.run(["cmd", "/c"] + cmd, capture_output=True)
    out = (p.stdout + p.stderr).decode("gbk", "ignore").strip()
    return p.returncode == 0, out


def is_junction(path):
    """用 fsutil 判断是否为重解析点（Junction / Symlink）"""
    if not os.path.exists(path) and not os.path.isdir(path):
        return False
    ok, out = run(["dir", "/AL", os.path.dirname(path) or "."])
    name = os.path.basename(path)
    for line in out.splitlines():
        if "<JUNCTION>" in line.upper() or "<SYMLINKD>" in line.upper():
            if (" " + name + " ") in line or line.rstrip().endswith(name + "]") or (name + " [") in line:
                return True
    return False


def junction_target(path):
    """读出 Junction 指向的目标（失败返回空串）"""
    ok, out = run(["dir", "/AL", os.path.dirname(path) or "."])
    name = os.path.basename(path)
    for line in out.splitlines():
        if (name + " [") in line:
            return line.split("[", 1)[1].rstrip("]").strip()
    return ""


def dir_size(path):
    total = 0
    for dp, _, fns in os.walk(path):
        for fn in fns:
            try:
                total += os.path.getsize(os.path.join(dp, fn))
            except OSError:
                pass
    return total


def count_files(path):
    n = 0
    for _, _, fns in os.walk(path):
        n += len(fns)
    return n


def list_mods():
    if not os.path.isdir(SRC):
        sys.exit("[!] 源目录不存在：%s" % SRC)
    return sorted(d for d in os.listdir(SRC)
                  if d.startswith("@") and os.path.isdir(os.path.join(SRC, d)))


def check(only=None):
    mods = list_mods()
    if only:
        mods = [m for m in mods if m.lower() == only.lower()]
    print("源目录：%s" % SRC)
    print("模组数：%d" % len(mods))
    print("=" * 82)
    header = "%-32s %-10s %-9s %s" % ("模组", "文件数", "体积", "两端状态")
    print(header)
    print("-" * 82)
    total = 0
    for m in mods:
        sp = os.path.join(SRC, m)
        sz = dir_size(sp)
        total += sz
        states = []
        for label, dstroot in TARGETS:
            tp = os.path.join(dstroot, m)
            if not os.path.exists(tp):
                states.append("%s:缺失" % label)
            elif is_junction(tp):
                tgt = junction_target(tp)
                states.append("%s:链接→%s" % (label, os.path.basename(tgt) or "?"))
            else:
                states.append("%s:实体目录" % label)
        print("%-32s %-10d %-9s %s" % (m, count_files(sp), "%.0f MB" % (sz / 1048576), " / ".join(states)))
    print("-" * 82)
    print("源合计：%.1f GB" % (total / 1073741824))


def apply(only=None):
    mods = list_mods()
    if only:
        mods = [m for m in mods if m.lower() == only.lower()]
        if not mods:
            sys.exit("[!] 找不到模组：%s" % only)
    created = skipped = conflicted = failed = 0
    for m in mods:
        sp = os.path.join(SRC, m)
        for label, dstroot in TARGETS:
            tp = os.path.join(dstroot, m)
            if os.path.exists(tp):
                if is_junction(tp):
                    tgt = junction_target(tp)
                    if os.path.normcase(tgt) == os.path.normcase(sp):
                        skipped += 1
                        print("[SKIP] %s %s 已正确链接" % (label, m))
                    else:
                        # 指向别处 → 先拆再建
                        run(["rmdir", tp])
                        ok, out = run(["mklink", "/J", tp, sp])
                        (print("[FIX ] %s %s 重定向 → %s" % (label, m, sp)) or created) if ok else (print("[FAIL] %s %s %s" % (label, m, out)) or failed)
                else:
                    conflicted += 1
                    print("[CONFLICT] %s %s 是真实目录，未动。先确认内容再手动处理：" % (label, m))
                    print("           %s" % tp)
            else:
                ok, out = run(["mklink", "/J", tp, sp])
                if ok:
                    created += 1
                    print("[LINK] %s %s → %s" % (label, m, sp))
                else:
                    failed += 1
                    print("[FAIL] %s %s : %s" % (label, m, out))
    print("=" * 82)
    print("新建 %d，已存在跳过 %d，冲突 %d，失败 %d" % (created, skipped, conflicted, failed))
    if conflicted or failed:
        print("有冲突/失败项，先处理后再跑一次 --check 复核")


def rollback(only=None, list_real=False):
    mods = list_mods()
    if only:
        mods = [m for m in mods if m.lower() == only.lower()]
    removed = kept = 0
    for m in mods:
        for label, dstroot in TARGETS:
            tp = os.path.join(dstroot, m)
            if not os.path.exists(tp):
                continue
            if is_junction(tp):
                ok, out = run(["rmdir", tp])
                if ok:
                    removed += 1
                    print("[UNLINK] %s %s" % (label, m))
                else:
                    print("[FAIL  ] %s %s : %s" % (label, m, out))
            else:
                kept += 1
                if list_real:
                    print("[REAL  ] %s %s 是实体目录（未动，需人工确认）" % (label, m))
    print("=" * 82)
    print("已拆链接 %d，保留实体目录 %d" % (removed, kept))


def materialize(only=None, endpoint=None):
    """把两端链接展开成真实目录副本。

    场景：Junction 是绝对路径，进压缩包后在别人机器上必然失效。
    要打包分发，必须先跑这个把两端还原成实体。
    做法：robocopy 到临时目录 → 校验文件数 → 拆链接 → 改名占位，源目录全程只读。
    """
    import shutil
    mods = list_mods()
    if only:
        mods = [m for m in mods if m.lower() == only.lower()]
        if not mods:
            sys.exit("[!] 找不到模组：%s" % only)
    done = skipped = failed = 0
    for m in mods:
        sp = os.path.join(SRC, m)
        for label, dstroot in TARGETS:
            if endpoint and label != endpoint:
                continue
            tp = os.path.join(dstroot, m)
            if not os.path.exists(tp):
                continue
            if not is_junction(tp):
                skipped += 1
                print("[SKIP] %s %s 已是实体目录" % (label, m))
                continue
            tmp = tp + ".__real"
            if os.path.exists(tmp):
                print("[FAIL] %s %s 临时目录已存在，先人工清理：%s" % (label, m, tmp))
                failed += 1
                continue
            print("[COPY] %s %s → 实体副本（robocopy）..." % (label, m), flush=True)
            # robocopy 返回 0-7 均视为成功（8+ 才是错误）
            p = subprocess.run(["robocopy", sp, tmp, "/E", "/COPY:DAT",
                                "/NFL", "/NDL", "/NJH", "/NJS", "/MT:8"],
                               capture_output=True)
            if p.returncode >= 8:
                print("[FAIL] %s %s robocopy 返回 %d：%s"
                      % (label, m, p.returncode,
                         (p.stdout + p.stderr).decode("gbk", "ignore").strip()[:300]))
                failed += 1
                continue
            n_src, n_dst = count_files(sp), count_files(tmp)
            if n_src != n_dst:
                print("[FAIL] %s %s 文件数不一致（源 %d / 副本 %d），保留链接不动"
                      % (label, m, n_src, n_dst))
                failed += 1
                continue
            ok, out = run(["rmdir", tp])
            if not ok:
                print("[FAIL] %s %s 拆链接失败：%s（副本保留在 %s）" % (label, m, out, tmp))
                failed += 1
                continue
            try:
                os.rename(tmp, tp)
            except OSError as e:
                print("[FAIL] %s %s 改名失败：%s（副本保留在 %s）" % (label, m, e, tmp))
                failed += 1
                continue
            done += 1
            print("[REAL] %s %s 已展开为实体（%d 个文件）" % (label, m, n_dst))
    print("=" * 82)
    print("展开 %d，已是实体跳过 %d，失败 %d" % (done, skipped, failed))
    if done:
        print("提示：现在两端各占一份实体，共 %.1f GB；打包完成后再跑 --apply 可恢复共享。"
              % (dir_size(SRC) * 2 / 1073741824))


def relink(only=None, yes=False):
    """把两端已展开的实体副本收回链接（打包完成后用，回收 41 GB）。

    安全门槛：必须先满足「源目录完好 + 两端文件数与源一致」才允许删除实体副本。
    """
    import shutil
    mods = list_mods()
    if only:
        mods = [m for m in mods if m.lower() == only.lower()]
        if not mods:
            sys.exit("[!] 找不到模组：%s" % only)
    todo = []
    for m in mods:
        sp = os.path.join(SRC, m)
        ns = count_files(sp)
        if ns == 0:
            print("[SKIP] %s 源目录为空，不动" % m)
            continue
        for label, dstroot in TARGETS:
            tp = os.path.join(dstroot, m)
            if not os.path.isdir(tp) or is_junction(tp):
                continue
            nd = count_files(tp)
            if nd != ns:
                print("[FAIL] %s %s 文件数 %d != 源 %d，拒绝删除" % (label, m, nd, ns))
                continue
            todo.append((label, m, sp, tp, nd))
    if not todo:
        print("没有需要收回的实体副本")
        return
    total = len(todo)
    print("待收回 %d 个实体副本（校验均已通过）" % total)
    if not yes:
        print("这是删除操作。确认无误后加 --yes 再跑一次。")
        return
    done = failed = 0
    for label, m, sp, tp, nd in todo:
        try:
            shutil.rmtree(tp)
        except OSError as e:
            print("[FAIL] %s %s 删除失败：%s" % (label, m, e))
            failed += 1
            continue
        ok, out = run(["mklink", "/J", tp, sp])
        if ok:
            done += 1
            print("[RELINK] %s %s（删除 %d 个文件副本后重建链接）" % (label, m, nd))
        else:
            print("[FAIL] %s %s 建链失败：%s" % (label, m, out))
            failed += 1
    print("=" * 82)
    print("收回 %d，失败 %d" % (done, failed))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--rollback", action="store_true")
    ap.add_argument("--materialize", action="store_true")
    ap.add_argument("--relink", action="store_true")
    ap.add_argument("--only")
    ap.add_argument("--endpoint", choices=["客户端", "服务端"])
    ap.add_argument("--force-dir", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    if a.check:
        check(a.only)
    elif a.apply:
        apply(a.only)
    elif a.rollback:
        rollback(a.only, a.force_dir)
    elif a.materialize:
        materialize(a.only, a.endpoint)
    elif a.relink:
        relink(a.only, a.yes)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
