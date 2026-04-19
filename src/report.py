import csv
import json
import shutil
from pathlib import Path

from .checker import Bucket, BUCKET_FOLDERS, Result
from .discover import Kind


def _format_gifts(gifts):
    if not gifts:
        return []
    lines = ["gifts_list:"]
    for i, g in enumerate(gifts, 1):
        parts = []
        emoji = g.get("emoji")
        if emoji:
            parts.append(emoji)
        title = g.get("title")
        if title:
            parts.append(title)
        if g.get("unique"):
            parts.append("UNIQUE")
            if g.get("num") is not None:
                parts.append(f"#{g['num']}")
            if g.get("slug"):
                parts.append(g["slug"])
        if g.get("limited"):
            parts.append("limited")
        stars = g.get("stars")
        if stars is not None:
            parts.append(f"{stars} stars")
        conv = g.get("convert_stars")
        if conv is not None:
            parts.append(f"-> {conv}")
        flags = []
        if g.get("pinned"): flags.append("pinned")
        if g.get("hidden"): flags.append("hidden")
        if g.get("converted"): flags.append("converted")
        if g.get("refunded"): flags.append("refunded")
        if flags:
            parts.append(f"[{','.join(flags)}]")
        gid = g.get("id")
        if gid:
            parts.append(f"id={gid}")
        lines.append(f"  {i:>3}. " + " ".join(str(p) for p in parts))
    return lines


def _copy_or_move(src, dst_dir, move):
    dst_dir.mkdir(parents=True, exist_ok=True)
    target = dst_dir / src.name
    if target.resolve() == src.resolve():
        return
    try:
        if src.is_dir():
            if target.exists():
                return
            if move:
                shutil.move(str(src), str(target))
            else:
                shutil.copytree(str(src), str(target))
        else:
            if move:
                shutil.move(str(src), str(target))
            else:
                shutil.copy2(str(src), str(target))
    except Exception:
        pass


def _write_account_report(r, target_dir):
    target_dir.mkdir(parents=True, exist_ok=True)
    name = r.account.name
    info = target_dir / f"{name}.info.txt"
    lines = [
        f"name:       {name}",
        f"kind:       {r.account.kind.value}",
        f"bucket:     {r.bucket.value}",
        f"status:     {r.reason}",
        f"user_id:    {r.user_id or '-'}",
        f"username:   @{r.username}" if r.username else "username:   -",
        f"phone:      {r.phone or '-'}",
        f"first_name: {r.first_name or '-'}",
        f"premium:    {r.premium if r.premium is not None else '-'}",
        f"stars:      {r.stars if r.stars is not None else '-'}",
        f"gifts:      {r.gifts_count if r.gifts_count is not None else '-'}",
        *_format_gifts(r.gifts),
        f"dialogs:    {r.dialogs if r.dialogs is not None else '-'}",
        f"admin_in:   {r.admin_in if r.admin_in is not None else '-'}",
        f"2fa:        {r.has_2fa if r.has_2fa is not None else '-'}",
        f"dc_id:      {r.dc_id or '-'}",
    ]
    info.write_text("\n".join(lines) + "\n", encoding="utf-8")


def distribute(results, output_dir, move=False):
    for b in Bucket:
        (output_dir / BUCKET_FOLDERS[b]).mkdir(parents=True, exist_ok=True)

    for r in results:
        target_dir = output_dir / BUCKET_FOLDERS[r.bucket]
        src = r.account.path
        if r.account.kind == Kind.TDATA:
            _copy_or_move(src, target_dir / r.account.name, move)
        else:
            _copy_or_move(src, target_dir, move)
        _write_account_report(r, target_dir)


def write_summary(results, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)

    csv_path = output_dir / "summary.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([
            "name", "kind", "bucket", "status",
            "user_id", "username", "phone", "first_name",
            "premium", "stars", "gifts", "dialogs", "admin_in", "2fa", "dc_id",
        ])
        for r in results:
            w.writerow([
                r.account.name, r.account.kind.value, r.bucket.value, r.reason,
                r.user_id or "", r.username or "", r.phone or "", r.first_name or "",
                "" if r.premium is None else ("true" if r.premium else "false"),
                r.stars if r.stars is not None else "",
                r.gifts_count if r.gifts_count is not None else "",
                r.dialogs if r.dialogs is not None else "",
                r.admin_in if r.admin_in is not None else "",
                "" if r.has_2fa is None else ("true" if r.has_2fa else "false"),
                r.dc_id or "",
            ])

    json_path = output_dir / "summary.json"
    payload = [{
        "name": r.account.name, "kind": r.account.kind.value,
        "bucket": r.bucket.value, "status": r.reason,
        "user_id": r.user_id, "username": r.username, "phone": r.phone,
        "first_name": r.first_name, "premium": r.premium,
        "stars": r.stars, "gifts": r.gifts_count,
        "gifts_list": r.gifts,
        "dialogs": r.dialogs, "admin_in": r.admin_in,
        "has_2fa": r.has_2fa, "dc_id": r.dc_id,
    } for r in results]
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    txt_path = output_dir / "summary.txt"
    counts = {b: sum(1 for r in results if r.bucket == b) for b in Bucket}
    total = len(results)
    lines = [f"Total: {total}"]
    for b in Bucket:
        lines.append(f"  {b.value:<14} {counts[b]}")
    lines.append("")
    for b in (Bucket.VALID_GIFTS, Bucket.VALID_PREM, Bucket.VALID):
        group = [r for r in results if r.bucket == b]
        if not group:
            continue
        lines.append(f"[{b.value}]")
        for r in group:
            lines.append(
                f"  {r.account.name:<30} "
                f"@{r.username or '?':<18} "
                f"prem={'Y' if r.premium else '-'} "
                f"stars={r.stars or 0:<6} "
                f"gifts={r.gifts_count or 0:<4} "
                f"dialogs={r.dialogs or 0:<5} "
                f"admin={r.admin_in or 0}"
            )
        lines.append("")
    txt_path.write_text("\n".join(lines), encoding="utf-8")
