#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agent.py — HuggingFace Spaces version (local paths removed)"""

import os, shutil, json, re
from pathlib import Path
from datetime import datetime

BASE_DIR = Path("/tmp/law_enforce")
BASE_DIR.mkdir(parents=True, exist_ok=True)


class FileAgent:
    def __init__(self, base: Path = BASE_DIR):
        self.base = Path(base)
        self.base.mkdir(parents=True, exist_ok=True)

    def _safe(self, rel: str) -> Path:
        p = (self.base / rel).resolve()
        if not str(p).startswith(str(self.base.resolve())):
            raise ValueError(f"Base এর বাইরে যাওয়া নিষেধ: {rel}")
        return p

    def list_files(self, subdir: str = "", pattern: str = "*") -> list[dict]:
        folder = self._safe(subdir) if subdir else self.base
        if not folder.exists():
            return []
        items = []
        for p in sorted(folder.glob(pattern)):
            stat = p.stat()
            items.append({
                "name":     p.name,
                "path":     str(p.relative_to(self.base)),
                "type":     "folder" if p.is_dir() else "file",
                "size":     stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                "ext":      p.suffix.lower(),
            })
        return items

    def list_all(self) -> list[dict]:
        items = []
        for p in sorted(self.base.rglob("*")):
            if p.is_file():
                stat = p.stat()
                items.append({
                    "name":     p.name,
                    "path":     str(p.relative_to(self.base)),
                    "size":     stat.st_size,
                    "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                    "ext":      p.suffix.lower(),
                })
        return items

    def read(self, rel: str, encoding: str = "utf-8") -> str:
        p = self._safe(rel)
        if not p.exists():
            return f"ফাইল নেই: {rel}"
        try:
            return p.read_text(encoding=encoding, errors="replace")
        except Exception as e:
            return f"পড়তে পারিনি: {e}"

    def read_bytes(self, rel: str) -> bytes | None:
        p = self._safe(rel)
        return p.read_bytes() if p.exists() else None

    def save(self, rel: str, content: str, encoding: str = "utf-8", overwrite: bool = True) -> dict:
        p = self._safe(rel)
        if p.exists() and not overwrite:
            return {"ok": False, "msg": f"ফাইল আগে থেকে আছে: {rel}"}
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding=encoding)
        return {"ok": True, "msg": f"সেইভ হয়েছে: {rel}", "path": str(p), "size": p.stat().st_size}

    def save_bytes(self, rel: str, data: bytes) -> dict:
        p = self._safe(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return {"ok": True, "msg": f"সেইভ: {rel}", "size": len(data)}

    def append(self, rel: str, content: str, encoding: str = "utf-8") -> dict:
        p = self._safe(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding=encoding) as f:
            f.write(content)
        return {"ok": True, "msg": f"যোগ হয়েছে: {rel}"}

    def edit(self, rel: str, old_text: str, new_text: str) -> dict:
        p = self._safe(rel)
        if not p.exists():
            return {"ok": False, "msg": f"ফাইল নেই: {rel}"}
        content = p.read_text(encoding="utf-8", errors="replace")
        if old_text not in content:
            return {"ok": False, "msg": "টেক্সট পাওয়া যায়নি"}
        p.write_text(content.replace(old_text, new_text, 1), encoding="utf-8")
        return {"ok": True, "msg": f"এডিট হয়েছে: {rel}"}

    def rename(self, old_rel: str, new_name: str) -> dict:
        old = self._safe(old_rel)
        if not old.exists():
            return {"ok": False, "msg": f"নেই: {old_rel}"}
        new = old.parent / new_name
        old.rename(new)
        return {"ok": True, "msg": f"রিনেইম: {old.name} → {new_name}"}

    def delete(self, rel: str, confirm: bool = True) -> dict:
        p = self._safe(rel)
        if not p.exists():
            return {"ok": False, "msg": f"নেই: {rel}"}
        if confirm:
            trash = self.base / ".trash"
            trash.mkdir(exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            shutil.move(str(p), str(trash / f"{ts}_{p.name}"))
            return {"ok": True, "msg": f"Trash এ: {rel}"}
        if p.is_dir():
            shutil.rmtree(str(p))
        else:
            p.unlink()
        return {"ok": True, "msg": f"ডিলিট: {rel}"}

    def search_files(self, keyword: str, ext: str = "") -> list[dict]:
        results = []
        for p in self.base.rglob(f"*.{ext}" if ext else "*"):
            if p.is_file() and keyword.lower() in p.name.lower():
                results.append({"name": p.name, "path": str(p.relative_to(self.base)), "size": p.stat().st_size})
        return results

    def search_content(self, keyword: str, ext: str = "txt") -> list[dict]:
        results = []
        for p in self.base.rglob(f"*.{ext}"):
            try:
                content = p.read_text(encoding="utf-8", errors="ignore")
                if keyword.lower() in content.lower():
                    idx = content.lower().find(keyword.lower())
                    results.append({"name": p.name, "path": str(p.relative_to(self.base)),
                                    "snippet": content[max(0, idx-80):idx+120].strip()})
            except: pass
        return results

    def stats(self) -> dict:
        files = list(self.base.rglob("*"))
        total_size = sum(f.stat().st_size for f in files if f.is_file())
        return {"total_files": sum(1 for f in files if f.is_file()),
                "total_folders": sum(1 for f in files if f.is_dir()),
                "total_size_mb": round(total_size / 1024 / 1024, 2),
                "base": str(self.base)}

fa = FileAgent()
