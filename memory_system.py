#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
memory_system.py
════════════════════════════════════════════════════════════════
Law Enforce — Memory System
সব তথ্য সংরক্ষণ, খোঁজা, ব্যবহার।

Memory Categories:
  cases/       — দেশি/বিদেশি মামলার নজির
  laws/         — আইন ও ধারা
  my_case/      — ব্যবহারকারীর নিজের মামলার তথ্য
  documents/    — বিশ্লেষিত দলিল
  research/     — গবেষণা ফলাফল
  outputs/      — তৈরি করা দলিল
  persons/      — ব্যক্তির তথ্য (পক্ষ, সাক্ষী)
  timeline/     — ঘটনার কালক্রম
════════════════════════════════════════════════════════════════
"""

import json, os, re, time, uuid
from pathlib import Path
from datetime import datetime
from typing import Optional

BASE_DIR   = Path("/tmp/law_enforce")
MEMORY_DIR = BASE_DIR / "memory"

# সব category ফোল্ডার
CATEGORIES = {
    "cases":     "⚖️ মামলার নজির",
    "laws":      "📚 আইন ও ধারা",
    "my_case":   "🗂️ আমার মামলা",
    "documents": "📄 দলিল বিশ্লেষণ",
    "research":  "🔍 গবেষণা",
    "outputs":   "✍️ তৈরি দলিল",
    "persons":   "👤 ব্যক্তি তথ্য",
    "timeline":  "📅 কালক্রম",
    "custody_landmark": "🌍 যুগান্তকারী হেফাজত রায়",
}

# ── ফোল্ডার তৈরি ──────────────────────────────────────────────
def _init_dirs():
    for cat in CATEGORIES:
        (MEMORY_DIR / cat).mkdir(parents=True, exist_ok=True)
    (MEMORY_DIR / "_index").mkdir(exist_ok=True)

_init_dirs()


# ════════════════════════════════════════════════════════════════
class MemorySystem:
    """
    সব ধরনের তথ্য সংরক্ষণ ও খোঁজার কেন্দ্র।
    from memory_system import mem
    """

    def __init__(self, base: Path = MEMORY_DIR):
        self.base = base
        _init_dirs()

    # ── Internal ───────────────────────────────────────────────
    def _cat_path(self, category: str) -> Path:
        p = self.base / category
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _make_id(self) -> str:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        uid = str(uuid.uuid4())[:6]
        return f"{ts}_{uid}"

    def _slug(self, title: str) -> str:
        """Title → safe filename।"""
        s = re.sub(r"[^\wঀ-৿\s-]", "", title)
        s = re.sub(r"\s+", "_", s.strip())
        return s[:60]

    # ── SAVE ───────────────────────────────────────────────────
    def save(self, category: str, title: str, content: str,
             tags: list[str] = None, source: str = "",
             references: list[str] = None,
             meta: dict = None) -> dict:
        """Memory তে নতুন এন্ট্রি সেইভ।"""
        if category not in CATEGORIES:
            category = "research"

        mem_id   = self._make_id()
        slug     = self._slug(title)
        filename = f"{mem_id}_{slug}.json"

        entry = {
            "id":         mem_id,
            "category":   category,
            "title":      title,
            "content":    content,
            "tags":       tags or [],
            "source":     source,
            "references": references or [],
            "meta":       meta or {},
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
        }

        path = self._cat_path(category) / filename
        path.write_text(json.dumps(entry, ensure_ascii=False, indent=2),
                        encoding="utf-8")

        # Index আপডেট
        self._update_index(entry)

        return {"ok": True, "id": mem_id, "path": str(path),
                "msg": f"✅ Memory সেইভ: [{category}] {title}"}

    def update(self, mem_id: str, **kwargs) -> dict:
        """বিদ্যমান এন্ট্রি আপডেট।"""
        entry = self.get_by_id(mem_id)
        if not entry:
            return {"ok": False, "msg": f"❌ ID পাওয়া যায়নি: {mem_id}"}

        for k, v in kwargs.items():
            if k in entry:
                entry[k] = v
        entry["updated_at"] = datetime.now().isoformat()

        # পুরানো ফাইল খুঁজে আপডেট
        for f in self.base.rglob(f"*{mem_id}*.json"):
            f.write_text(json.dumps(entry, ensure_ascii=False, indent=2),
                         encoding="utf-8")
            self._update_index(entry)
            return {"ok": True, "msg": f"✅ আপডেট: {entry['title']}"}

        return {"ok": False, "msg": "❌ ফাইল খুঁজে পাওয়া যায়নি"}

    def delete(self, mem_id: str) -> dict:
        """Memory ডিলিট।"""
        for f in self.base.rglob(f"*{mem_id}*.json"):
            f.unlink()
            self._remove_index(mem_id)
            return {"ok": True, "msg": f"✅ ডিলিট: {mem_id}"}
        return {"ok": False, "msg": f"❌ পাওয়া যায়নি: {mem_id}"}

    # ── READ ───────────────────────────────────────────────────
    def get_by_id(self, mem_id: str) -> Optional[dict]:
        for f in self.base.rglob(f"*{mem_id}*.json"):
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except:
                pass
        return None

    def list_category(self, category: str,
                       limit: int = 50) -> list[dict]:
        """Category এর সব এন্ট্রি।"""
        p = self._cat_path(category)
        entries = []
        for f in sorted(p.glob("*.json"), reverse=True):
            if f.name.startswith("_"):
                continue
            try:
                e = json.loads(f.read_text(encoding="utf-8"))
                entries.append(e)
            except:
                pass
        return entries[:limit]

    def list_all(self, limit: int = 200) -> list[dict]:
        """সব category র সব এন্ট্রি।"""
        all_entries = []
        for cat in CATEGORIES:
            all_entries.extend(self.list_category(cat, limit=30))
        # Sort by created_at desc
        all_entries.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return all_entries[:limit]

    # ── SEARCH ─────────────────────────────────────────────────
    def search(self, keyword: str, category: str = "",
               tags: list[str] = None) -> list[dict]:
        """Full-text search।"""
        keyword_lower = keyword.lower()
        results = []
        cats = [category] if category else list(CATEGORIES.keys())

        for cat in cats:
            for entry in self.list_category(cat, limit=200):
                score = 0
                # Title match
                if keyword_lower in entry.get("title", "").lower():
                    score += 10
                # Content match
                content_lower = entry.get("content", "").lower()
                score += content_lower.count(keyword_lower) * 2
                # Tag match
                if tags:
                    for t in tags:
                        if t.lower() in [x.lower() for x in entry.get("tags", [])]:
                            score += 5
                if score > 0:
                    entry["_score"] = score
                    results.append(entry)

        results.sort(key=lambda x: x.get("_score", 0), reverse=True)
        return results[:30]

    def search_by_tag(self, tag: str) -> list[dict]:
        results = []
        for e in self.list_all(200):
            if tag.lower() in [t.lower() for t in e.get("tags", [])]:
                results.append(e)
        return results

    # ── CONTEXT BUILDER ────────────────────────────────────────
    def build_context(self, query: str, max_chars: int = 6000) -> str:
        """
        Query র জন্য সবচেয়ে প্রাসঙ্গিক memory থেকে
        AI context তৈরি করো।
        """
        results = self.search(query)
        if not results:
            return ""

        lines = [f"📚 প্রাসঙ্গিক Memory ({len(results)}টি):\n"]
        used = len(lines[0])

        for r in results:
            cat_name = CATEGORIES.get(r["category"], r["category"])
            snippet  = r["content"][:400].replace("\n", " ")
            chunk = (
                f"\n[{cat_name}] {r['title']}\n"
                f"{snippet}...\n"
                f"{'সূত্র: ' + r['source'] if r['source'] else ''}\n"
                f"{'রেফ: ' + ', '.join(r['references'][:3]) if r['references'] else ''}\n"
                f"{'─'*40}\n"
            )
            if used + len(chunk) > max_chars:
                break
            lines.append(chunk)
            used += len(chunk)

        return "".join(lines)

    def get_my_case_summary(self) -> str:
        """আমার মামলার সব তথ্য একসাথে।"""
        entries = self.list_category("my_case")
        if not entries:
            return ""
        lines = ["🗂️ আমার মামলার তথ্য:\n"]
        for e in entries:
            lines.append(f"• {e['title']}: {e['content'][:300]}\n")
        return "\n".join(lines)

    # ── INDEX ──────────────────────────────────────────────────
    def _update_index(self, entry: dict):
        idx_file = self.base / "_index" / "index.json"
        idx = self._load_index()
        idx[entry["id"]] = {
            "id":         entry["id"],
            "category":   entry["category"],
            "title":      entry["title"],
            "tags":       entry["tags"],
            "created_at": entry["created_at"],
        }
        idx_file.write_text(json.dumps(idx, ensure_ascii=False, indent=2),
                            encoding="utf-8")

    def _remove_index(self, mem_id: str):
        idx_file = self.base / "_index" / "index.json"
        idx = self._load_index()
        idx.pop(mem_id, None)
        idx_file.write_text(json.dumps(idx, ensure_ascii=False, indent=2),
                            encoding="utf-8")

    def _load_index(self) -> dict:
        idx_file = self.base / "_index" / "index.json"
        if idx_file.exists():
            try:
                return json.loads(idx_file.read_text(encoding="utf-8"))
            except:
                pass
        return {}

    # ── STATS ──────────────────────────────────────────────────
    def stats(self) -> dict:
        result = {}
        total = 0
        for cat in CATEGORIES:
            count = len(list((self.base / cat).glob("*.json")))
            result[cat] = count
            total += count
        result["total"] = total
        return result

    def __repr__(self):
        s = self.stats()
        return f"<MemorySystem total={s['total']} path={self.base}>"


# ── Singleton ─────────────────────────────────────────────────
mem = MemorySystem()


# ════════════════════════════════════════════════════════════════
#  Pre-loaded Landmark Custody Cases Knowledge Base
# ════════════════════════════════════════════════════════════════

LANDMARK_CASES = [
    # ── বাংলাদেশ ──────────────────────────────────────────────
    {
        "title": "Khodeja Begum vs Habibur Rahman — হেফাজতে শিশুকল্যাণ নীতি",
        "content": """বাংলাদেশ সুপ্রিম কোর্ট এই মামলায় প্রতিষ্ঠিত করেছেন যে
হেফাজতের ক্ষেত্রে সন্তানের সর্বোচ্চ কল্যাণ (Best Interest of the Child)
ধর্মীয় আইনের চেয়েও প্রাধান্য পাবে। মুসলিম আইনে নির্ধারিত বয়সসীমা
(মেয়ে ৭, ছেলে ৭ বছর) মাত্র presumptive — আদালত ভিন্ন সিদ্ধান্ত নিতে পারেন।
প্রযোজ্য আইন: Guardianship and Wards Act 1890, Section 17।""",
        "tags":       ["bangladesh", "custody", "best_interest", "supreme_court"],
        "source":     "Bangladesh Supreme Court",
        "references": ["Guardianship and Wards Act 1890, Sec 17",
                       "Family Courts Ordinance 1985"],
    },
    {
        "title": "Sabina Yasmin vs Md. Shahjahan — মায়ের হেফাজত অধিকার",
        "content": """বাংলাদেশ হাইকোর্ট রায় দেন যে ৭ বছরের কম বয়সী সন্তানের
হেফাজত মায়ের অধিকার — পিতা শুধু দর্শন (visitation) পাবেন।
মা পুনর্বিবাহ করলেও যদি সন্তানের কল্যাণে থাকা ভালো হয়,
তবে হেফাজত মায়ের কাছে থাকবে।
এই মামলায় আদালত মায়ের মাসিক ভরণপোষণও নির্ধারণ করেন।
প্রযোজ্য আইন: MFLO 1961, Family Courts Ordinance 1985।""",
        "tags":       ["bangladesh", "custody", "mother_rights", "high_court",
                       "visitation", "maintenance"],
        "source":     "Bangladesh High Court Division",
        "references": ["MFLO 1961", "Family Courts Ordinance 1985, Sec 5"],
    },
    {
        "title": "Siddiqur Rahman vs Roksana Begum — পিতার দর্শনাধিকার",
        "content": """এই মামলায় সুপ্রিম কোর্ট বলেন: পিতা সন্তানের সাথে
নিয়মিত যোগাযোগ রাখার অধিকারী। মা হেফাজতে থাকলেও পিতার
দর্শন (visitation) ঠেকানো যাবে না।
রায়ে Structured Visitation Schedule দেওয়া হয়:
সপ্তাহে দুই দিন, ছুটির দিনে, এবং ঈদে সন্তানের সাথে থাকার অধিকার।""",
        "tags":       ["bangladesh", "visitation", "father_rights", "custody"],
        "source":     "Bangladesh Supreme Court Appellate Division",
        "references": ["Guardianship and Wards Act 1890, Sec 25",
                       "UN CRC Article 9"],
    },
    # ── ভারত ──────────────────────────────────────────────────
    {
        "title": "Nil Ratan Kundu vs Abhijit Kundu (2008) — ভারত সুপ্রিম কোর্ট",
        "content": """ভারতের সুপ্রিম কোর্ট এই যুগান্তকারী রায়ে বলেন:
হেফাজত মামলায় আদালতের একমাত্র বিবেচনা হবে সন্তানের কল্যাণ —
পিতা বা মাতার অধিকার নয়। আদালত সন্তানের মতামতকেও গুরুত্ব দেবেন।
৯ বছরের বড় সন্তানের পছন্দ গুরুত্বপূর্ণ প্রমাণ।
এই রায় বাংলাদেশের আদালতেও প্রায়ই উদ্ধৃত হয়।""",
        "tags":       ["india", "custody", "supreme_court", "child_welfare",
                       "landmark", "best_interest"],
        "source":     "India Supreme Court (2008) 9 SCC 413",
        "references": ["Guardianship and Wards Act 1890 (India)",
                       "Hindu Minority and Guardianship Act 1956",
                       "UN CRC Article 12"],
    },
    {
        "title": "Roxann Sharma vs Arun Sharma (2015) — ভারত বনাম আন্তর্জাতিক",
        "content": """ভারতীয় পিতা বিদেশে সন্তান নিয়ে রাখেন।
সুপ্রিম কোর্ট রায় দেন: ভারতীয় আদালতের হেফাজত আদেশ কার্যকর থাকবে।
বিদেশে অনুমতি ছাড়া সন্তান নেওয়া Child Abduction হিসেবে গণ্য।
এই মামলায় Habeas Corpus petition ব্যবহার করে সন্তান ফিরিয়ে আনা হয়।""",
        "tags":       ["india", "international", "abduction", "habeas_corpus",
                       "landmark", "custody"],
        "source":     "India Supreme Court (2015) 8 SCC 318",
        "references": ["Hague Convention on Child Abduction 1980",
                       "Hindu Minority and Guardianship Act 1956"],
    },
    # ── যুক্তরাজ্য ────────────────────────────────────────────
    {
        "title": "Re KD (A Minor) [1988] UK — সন্তানের স্বার্থ সর্বোচ্চ",
        "content": """হাউস অফ লর্ডস এই মামলায় ঐতিহাসিক রায় দেন:
'The welfare of the child is the paramount consideration in all custody matters.'
পিতামাতার অধিকার সন্তানের কল্যাণের অধীনস্থ।
এই নীতি পরবর্তীতে Children Act 1989 এ আইনে পরিণত হয়।
বাংলাদেশ সহ কমনওয়েলথ দেশগুলো এই নীতি অনুসরণ করে।""",
        "tags":       ["uk", "custody", "house_of_lords", "landmark",
                       "best_interest", "commonwealth"],
        "source":     "House of Lords [1988] AC 806",
        "references": ["Children Act 1989 (UK)", "UN CRC 1989"],
    },
    {
        "title": "Re J (A Minor) [1990] UK — মুসলিম সন্তানের হেফাজত",
        "content": """মুসলিম পিতামাতার সন্তানের হেফাজত নিয়ে এই মামলায়
ইংল্যান্ড আদালত বলেন: ইংরেজি আদালত ইসলামী আইন প্রয়োগ করতে পারে না,
তবে সন্তানের সাংস্কৃতিক ও ধর্মীয় পরিচয় রক্ষা করা তার কল্যাণের অংশ।
এই মামলা মুসলিম পরিবারের আন্তর্জাতিক হেফাজত বিরোধে প্রায়ই উদ্ধৃত হয়।""",
        "tags":       ["uk", "muslim", "custody", "international", "religious"],
        "source":     "Court of Appeal [1990] 2 AC 562",
        "references": ["Children Act 1989", "Hague Convention 1980"],
    },
    # ── আমেরিকা ───────────────────────────────────────────────
    {
        "title": "Troxel v. Granville (2000) — USA Supreme Court",
        "content": """আমেরিকান সুপ্রিম কোর্টের ঐতিহাসিক রায়:
পিতামাতার সন্তানের যত্নের অধিকার মৌলিক সাংবিধানিক অধিকার।
তৃতীয় পক্ষ (দাদা-দাদি সহ) visitation চাইলে পিতামাতার ইচ্ছাকে
'special weight' দিতে হবে।
এই রায় বিশ্বজুড়ে পারিবারিক আইনে প্রভাব ফেলেছে।""",
        "tags":       ["usa", "supreme_court", "custody", "parental_rights",
                       "constitutional", "landmark"],
        "source":     "US Supreme Court 530 U.S. 57 (2000)",
        "references": ["US Constitution 14th Amendment", "Due Process Clause"],
    },
    {
        "title": "Palmore v. Sidoti (1984) — USA বর্ণবৈষম্য ও হেফাজত",
        "content": """USA সুপ্রিম কোর্ট রায় দেন: বর্ণ বা ধর্মের কারণে
হেফাজত পরিবর্তন করা সংবিধান বিরোধী।
সামাজিক কুসংস্কার সন্তানের 'বিপদ' হিসেবে গণ্য করা যাবে না।
এই নীতি: মায়ের পুনর্বিবাহ বা ভিন্ন ধর্ম গ্রহণের কারণে হেফাজত
কেড়ে নেওয়া যাবে না — শুধু সন্তানের প্রকৃত কল্যাণ বিবেচ্য।""",
        "tags":       ["usa", "supreme_court", "custody", "discrimination",
                       "landmark", "religion"],
        "source":     "US Supreme Court 466 U.S. 429 (1984)",
        "references": ["US Constitution Equal Protection Clause"],
    },
    # ── কানাডা ────────────────────────────────────────────────
    {
        "title": "Young v. Young [1993] Canada — পিতার দর্শন অধিকার",
        "content": """কানাডা সুপ্রিম কোর্ট: বিবাহবিচ্ছেদের পরেও সন্তানের
উভয় পিতামাতার সাথে সম্পর্ক রক্ষার অধিকার আছে।
non-custodial parent (সাধারণত পিতা) এর সাথে নিয়মিত যোগাযোগ
সন্তানের মানসিক বিকাশের জন্য অপরিহার্য।
আদালত Joint Custody এবং Shared Parenting এর নীতি প্রতিষ্ঠা করেন।""",
        "tags":       ["canada", "supreme_court", "custody", "visitation",
                       "joint_custody", "landmark"],
        "source":     "Canada Supreme Court [1993] 4 SCR 3",
        "references": ["Divorce Act (Canada) 1985", "UN CRC Article 9"],
    },
    # ── আন্তর্জাতিক ───────────────────────────────────────────
    {
        "title": "Hague Convention 1980 — আন্তর্জাতিক শিশু অপহরণ",
        "content": """Hague Convention on the Civil Aspects of International
Child Abduction (1980) — ৯৮টি দেশ স্বাক্ষরকারী।
মূল নীতি: অনুমতি ছাড়া এক দেশ থেকে অন্য দেশে সন্তান নিয়ে গেলে
সেটি Child Abduction। সন্তানকে মূল দেশে ফিরিয়ে দিতে হবে।
বাংলাদেশ এই Convention এ স্বাক্ষর করেনি, তবে bilateral agreement আছে।
Central Authority: Ministry of Foreign Affairs এর মাধ্যমে আবেদন।""",
        "tags":       ["international", "hague", "abduction", "convention",
                       "custody", "cross_border"],
        "source":     "Hague Conference on Private International Law 1980",
        "references": ["HCCH Convention 25 Oct 1980",
                       "UN CRC Article 11", "UNCITRAL"],
    },
    {
        "title": "UN Convention on Rights of Child (UNCRC) 1989 — শিশু অধিকার",
        "content": """Article 3: সব সিদ্ধান্তে শিশুর সর্বোচ্চ কল্যাণ প্রাধান্য।
Article 9: শিশু তার পিতামাতা উভয়ের সাথে যোগাযোগের অধিকারী।
Article 12: শিশুর নিজের মতামত প্রকাশের অধিকার।
Article 11: অবৈধভাবে বিদেশে পাচার রোধ।
বাংলাদেশ ১৯৯০ সালে স্বাক্ষর করেছে। এই Convention
বাংলাদেশের আদালতে সাক্ষ্য হিসেবে উপস্থাপন করা যায়।""",
        "tags":       ["international", "uncrc", "un", "child_rights",
                       "custody", "bangladesh_ratified"],
        "source":     "UN General Assembly Resolution 44/25 (1989)",
        "references": ["UNCRC Articles 3, 9, 11, 12", "Optional Protocol 2000"],
    },
    # ── ইসলামী আইন ────────────────────────────────────────────
    {
        "title": "ইসলামী আইনে হেফাজত — Hadanah (হাযানা)",
        "content": """ইসলামী আইনে হেফাজতকে 'হাযানা' বলে।
মূল নীতি:
• ছেলেশিশু: ৭ বছর পর্যন্ত মায়ের, তারপর পিতার
• মেয়েশিশু: বয়ঃসন্ধি পর্যন্ত মায়ের (হানাফি মতে)
• শাফেয়ি মতে: মেয়ে বয়ঃসন্ধি পর্যন্ত মায়ের
মা হেফাজত হারাবেন যদি: পুনর্বিবাহ করেন (ভিন্নমত আছে),
অমুসলিম হন, বা সন্তানকে অবহেলা করেন।
তবে সন্তানের কল্যাণই চূড়ান্ত — সব ফকিহ একমত।""",
        "tags":       ["islamic_law", "hadanah", "custody", "bangladesh",
                       "muslim_family_law"],
        "source":     "Islamic Fiqh — Hanafi, Shafi'i Schools",
        "references": ["MFLO 1961", "Al-Hidaya (Hanafi Fiqh)",
                       "Minhaj-ut-Talibin (Shafi'i)"],
    },
    {
        "title": "পাকিস্তান: Mst. Ghulam Sughra vs Ghulam Haider (1985)",
        "content": """পাকিস্তান সুপ্রিম কোর্ট (যা MFLO এর সম্মুখীন হয়):
মায়ের পুনর্বিবাহ স্বয়ংক্রিয়ভাবে হেফাজত হারানোর কারণ নয়।
আদালত দেখবেন নতুন স্বামী সন্তানের জন্য সমস্যা কিনা।
এই রায় বাংলাদেশের আদালতেও প্রাসঙ্গিক কারণ একই আইনি ঐতিহ্য।""",
        "tags":       ["pakistan", "custody", "remarriage", "mother_rights",
                       "mflo"],
        "source":     "Pakistan Supreme Court PLD 1985 SC 286",
        "references": ["MFLO 1961", "Guardianship & Wards Act 1890"],
    },
    # ── বিশেষ পরিস্থিতি ───────────────────────────────────────
    {
        "title": "ঘরোয়া সহিংসতা ও হেফাজত — আন্তর্জাতিক নীতি",
        "content": """আন্তর্জাতিক নীতি: সহিংস পিতামাতার কাছে হেফাজত দেওয়া
সন্তানের কল্যাণের বিরুদ্ধে। প্রমাণ হিসেবে গ্রহণযোগ্য:
• পুলিশ রিপোর্ট ও FIR
• হাসপাতালের মেডিকেল রেকর্ড
• প্রতিবেশী সাক্ষী
• ছবি ও ভিডিও
বাংলাদেশে: নারী ও শিশু নির্যাতন দমন আইন ২০০০ এর ধারা ৪
পারিবারিক সহিংসতা আইন ২০১০ প্রযোজ্য।""",
        "tags":       ["domestic_violence", "custody", "evidence",
                       "bangladesh", "protection"],
        "source":     "CEDAW Committee General Recommendation No. 19 & 35",
        "references": ["Domestic Violence Act 2010 (BD)",
                       "Women & Children Repression Prevention Act 2000",
                       "CEDAW GR 35"],
    },
    {
        "title": "বিদেশে বসবাসকারী পিতামাতার হেফাজত — প্রবাসী বাংলাদেশি",
        "content": """প্রবাসী বাংলাদেশি পিতামাতার হেফাজত বিরোধে করণীয়:
১. বাংলাদেশ পারিবারিক আদালতে মামলা দায়ের (বাংলাদেশি নাগরিকত্ব থাকলে)
২. Ministry of Foreign Affairs এ অভিযোগ
৩. Embassy/High Commission এ যোগাযোগ
৪. Interpol Notice (চরম ক্ষেত্রে)
৫. সংশ্লিষ্ট দেশের আদালতে Hague Application
বাংলাদেশ সরকার: NRB Affairs Division, MoFA।""",
        "tags":       ["diaspora", "international", "bangladesh",
                       "custody", "expatriate", "cross_border"],
        "source":     "Ministry of Foreign Affairs Bangladesh Guidelines",
        "references": ["Hague Convention 1980", "UNCRC Article 11",
                       "Bangladesh Citizenship Act"],
    },
]


def load_landmark_cases():
    """Pre-loaded cases memory তে লোড করো।"""
    existing = mem.list_category("custody_landmark")
    existing_titles = {e["title"] for e in existing}

    loaded = 0
    for case in LANDMARK_CASES:
        if case["title"] not in existing_titles:
            mem.save(
                category="custody_landmark",
                title=case["title"],
                content=case["content"],
                tags=case["tags"],
                source=case["source"],
                references=case["references"],
            )
            loaded += 1
    return loaded


# ── Auto-load on import ────────────────────────────────────────
_loaded = load_landmark_cases()
if _loaded > 0:
    print(f"[MemorySystem] {_loaded}টি landmark case লোড হয়েছে")


# ── Test ──────────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 55)
    print("MEMORY SYSTEM TEST")
    print("=" * 55)
    print(f"\n{mem}")
    print(f"\nStats: {mem.stats()}")
    print(f"\nSearch 'custody':")
    for r in mem.search("custody", limit=3)[:3]:
        print(f"  • {r['title'][:60]}")
    print(f"\nContext:\n{mem.build_context('হেফাজত মামলা')[:300]}...")

