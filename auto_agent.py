#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
auto_agent.py
════════════════════════════════════════════════════════════════
Law Enforce — Autonomous Agent
নির্দেশনা নাও → Plan করো → ধাপে ধাপে execute করো →
ফলাফল memory তে সেইভ করো → Dashboard এ দেখাও।
════════════════════════════════════════════════════════════════
"""

import sys, os, json, time, threading, uuid
from pathlib import Path
from datetime import datetime
from typing import Callable, Optional

# HF: api_connect in same folder
from api_connect import API

# HF: same folder
from agent        import FileAgent
from memory_system import mem, CATEGORIES

import google.genai as genai
from groq import Groq
import requests

BASE_DIR   = Path("/tmp/law_enforce")
AGENT_LOG  = BASE_DIR / ".agent_log"
AGENT_LOG.mkdir(exist_ok=True)

fa = FileAgent()


# ════════════════════════════════════════════════════════════════
#  LLM helpers
# ════════════════════════════════════════════════════════════════

def _llm(prompt: str, system: str = None, json_mode: bool = False) -> str:
    if API.gemini:
        try:
            client = genai.Client(api_key=API.gemini)
            cfg = {}
            if system:
                cfg["system_instruction"] = system
            if json_mode:
                cfg["response_mime_type"] = "application/json"
            r = client.models.generate_content(
                model=API.gemini_model or "gemini-2.5-flash",
                contents=prompt,
                config=genai.types.GenerateContentConfig(**cfg) if cfg else None,
            )
            return r.text
        except Exception as e:
            if "429" in str(e) or "quota" in str(e).lower():
                try:
                    from gemini_rotator import GeminiKey
                    GeminiKey.mark_dead(API.gemini)
                except:
                    pass
    if API.groq:
        try:
            msgs = []
            if system:
                msgs.append({"role": "system", "content": system})
            msgs.append({"role": "user", "content": prompt})
            r = Groq(api_key=API.groq).chat.completions.create(
                model=API.groq_model or "llama-3.3-70b-versatile",
                messages=msgs,
                response_format={"type": "json_object"} if json_mode else None,
            )
            return r.choices[0].message.content
        except Exception:
            pass
    if API.openrouter:
        try:
            r = requests.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": f"Bearer {API.openrouter}"},
                json={"model": "mistralai/mistral-7b-instruct:free",
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=45,
            )
            return r.json()["choices"][0]["message"]["content"]
        except:
            pass
    return "❌ LLM unavailable"


# ════════════════════════════════════════════════════════════════
#  Task & Log structures
# ════════════════════════════════════════════════════════════════

class AgentLog:
    """Agent এর সব কার্যক্রম লগ করে। Dashboard রিড করে।"""

    LOG_FILE = AGENT_LOG / "current_session.json"

    def __init__(self):
        self._entries: list[dict] = []
        self._load()

    def _load(self):
        if self.LOG_FILE.exists():
            try:
                self._entries = json.loads(
                    self.LOG_FILE.read_text(encoding="utf-8"))
            except:
                self._entries = []

    def _flush(self):
        self.LOG_FILE.write_text(
            json.dumps(self._entries[-200:], ensure_ascii=False, indent=2),
            encoding="utf-8")

    def add(self, level: str, agent: str, message: str, data: dict = None):
        entry = {
            "ts":      datetime.now().strftime("%H:%M:%S"),
            "level":   level,   # INFO / STEP / DONE / ERROR / SAVE / THINK
            "agent":   agent,
            "message": message,
            "data":    data or {},
        }
        self._entries.append(entry)
        self._flush()
        return entry

    def info(self,  agent, msg, data=None): return self.add("INFO",  agent, msg, data)
    def step(self,  agent, msg, data=None): return self.add("STEP",  agent, msg, data)
    def done(self,  agent, msg, data=None): return self.add("DONE",  agent, msg, data)
    def error(self, agent, msg, data=None): return self.add("ERROR", agent, msg, data)
    def save(self,  agent, msg, data=None): return self.add("SAVE",  agent, msg, data)
    def think(self, agent, msg, data=None): return self.add("THINK", agent, msg, data)

    def get_recent(self, n: int = 50) -> list[dict]:
        self._load()
        return self._entries[-n:]

    def clear(self):
        self._entries = []
        self._flush()


log = AgentLog()


# ════════════════════════════════════════════════════════════════
#  Sub-agents (বিশেষজ্ঞ)
# ════════════════════════════════════════════════════════════════

LAW_SYSTEM = """তুমি একজন অভিজ্ঞ বাংলাদেশি আইনজীবী ও গবেষক।
বাংলাদেশের পারিবারিক আইন, হেফাজত আইন, দেওয়ানি ও ফৌজদারি আইন এবং
আন্তর্জাতিক আইনে তোমার গভীর জ্ঞান আছে।
সব উত্তর বাংলায় দাও। ধারা নম্বর ও রেফারেন্স দাও।"""


class ResearchAgent:
    """আইনি গবেষণা করে, landmark cases খোঁজে।"""
    NAME = "গবেষণা এজেন্ট"

    def run(self, topic: str, save: bool = True) -> str:
        log.step(self.NAME, f"গবেষণা শুরু: {topic[:60]}")

        # Memory তে আগে খোঁজো
        mem_context = mem.build_context(topic, max_chars=3000)
        if mem_context:
            log.think(self.NAME, f"Memory তে প্রাসঙ্গিক তথ্য পাওয়া গেছে")

        prompt = f"""বিষয়: {topic}

{mem_context}

উপরের বিষয়ে বিস্তারিত আইনি গবেষণা করো:
১. প্রযোজ্য আইন ও ধারা (Section নম্বর সহ)
২. বাংলাদেশের মামলার নজির
৩. আন্তর্জাতিক মামলার নজির ও রায়
৪. ব্যবহারিক পরামর্শ
৫. সম্ভাব্য দুর্বলতা ও সমাধান"""

        result = _llm(prompt, system=LAW_SYSTEM)
        log.done(self.NAME, f"গবেষণা সম্পন্ন ({len(result)} অক্ষর)")

        if save:
            r = mem.save(
                category="research",
                title=f"গবেষণা: {topic[:60]}",
                content=result,
                tags=["auto_research", "agent"],
                source="AI Research Agent",
            )
            log.save(self.NAME, r["msg"])

        return result


class DocumentAgent:
    """দলিল বিশ্লেষণ করে, দুর্বলতা খোঁজে।"""
    NAME = "দলিল এজেন্ট"

    def analyze(self, content: str, filename: str = "",
                analysis_type: str = "সামগ্রিক") -> str:
        log.step(self.NAME, f"দলিল বিশ্লেষণ: {filename or 'অজানা'}")

        prompt = f"""নিচের দলিল/তথ্য বিশ্লেষণ করো ({analysis_type}):

{content[:6000]}

বিশ্লেষণে অন্তর্ভুক্ত করো:
১. দলিলের মূল বিষয় ও উদ্দেশ্য
২. আইনি বৈধতা ও ফাঁকফোকর
৩. প্রমাণ হিসেবে শক্তি/দুর্বলতা
৪. আদালতে কীভাবে ব্যবহার করা যাবে
৫. পরবর্তী করণীয়"""

        result = _llm(prompt, system=LAW_SYSTEM)
        log.done(self.NAME, "বিশ্লেষণ সম্পন্ন")

        mem.save(
            category="documents",
            title=f"দলিল বিশ্লেষণ: {filename or datetime.now().strftime('%Y%m%d_%H%M')}",
            content=result,
            tags=["document_analysis", "agent"],
        )
        log.save(self.NAME, "Memory তে সেইভ")
        return result


class WriterAgent:
    """আইনি দলিল লেখে।"""
    NAME = "লেখক এজেন্ট"

    def write(self, doc_type: str, facts: str, relief: str,
              party_info: str = "", court: str = "পারিবারিক আদালত",
              lang: str = "বাংলা") -> str:
        log.step(self.NAME, f"{doc_type} লেখা শুরু")

        # Memory থেকে context নাও
        case_ctx = mem.get_my_case_summary()
        mem_ctx  = mem.build_context(doc_type, max_chars=2000)

        prompt = f"""নিচের তথ্য অনুযায়ী একটি পেশাদার {doc_type} লেখো।
আদালত: {court}
ভাষা: {lang}

{case_ctx}
{mem_ctx}

পক্ষের তথ্য:
{party_info or "[বাদী/বিবাদীর নাম]"}

ঘটনা:
{facts}

প্রার্থিত প্রতিকার:
{relief}

সঠিক আদালতীয় ফরম্যাট, হেডার, ধারা উল্লেখ সহ লেখো।"""

        result = _llm(prompt, system=LAW_SYSTEM)
        log.done(self.NAME, f"{doc_type} লেখা সম্পন্ন")

        fname = f"আইনি_দলিল/{doc_type}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        fa.save(fname, result)
        mem.save(
            category="outputs",
            title=f"{doc_type} — {datetime.now().strftime('%Y-%m-%d %H:%M')}",
            content=result,
            tags=["written_document", doc_type, "agent"],
        )
        log.save(self.NAME, f"ফাইল ও memory সেইভ: {fname}")
        return result


class CaseLandmarkAgent:
    """যুগান্তকারী মামলা খোঁজে ও সেইভ করে।"""
    NAME = "নজির এজেন্ট"

    def find_and_save(self, topic: str, country: str = "সব") -> list[dict]:
        log.step(self.NAME, f"Landmark case খোঁজা: {topic} [{country}]")

        # Memory তে আগে দেখো
        existing = mem.search(topic, category="custody_landmark")
        if existing:
            log.info(self.NAME,
                     f"Memory তে {len(existing)}টি মামলা পাওয়া গেছে")

        # AI দিয়ে আরো খোঁজো
        prompt = f"""হেফাজত ও পারিবারিক আইনে '{topic}' বিষয়ক
{country if country != 'সব' else 'বিশ্বের যেকোনো দেশের'} যুগান্তকারী মামলা খোঁজো।

প্রতিটি মামলার জন্য JSON array তে দাও:
[
  {{
    "title": "মামলার নাম ও বছর",
    "country": "দেশ",
    "court": "আদালত",
    "year": "বছর",
    "summary": "৩-৫ বাক্যে সারসংক্ষেপ",
    "principle": "এই মামলায় প্রতিষ্ঠিত নীতি",
    "relevance": "বাংলাদেশের ক্ষেত্রে প্রাসঙ্গিকতা",
    "citation": "মামলার citation",
    "tags": ["tag1", "tag2"]
  }}
]

কমপক্ষে ৫টি মামলা দাও।"""

        raw = _llm(prompt, system=LAW_SYSTEM, json_mode=True)

        new_cases = []
        try:
            # JSON parse
            cases = json.loads(raw)
            if isinstance(cases, dict):
                cases = list(cases.values())[0] if cases else []
            log.think(self.NAME, f"AI {len(cases)}টি মামলা খুঁজে পেয়েছে")

            for c in cases:
                title = c.get("title", "Unknown")
                # Duplicate check
                if mem.search(title, category="custody_landmark"):
                    continue
                content = f"""{c.get('summary', '')}

প্রতিষ্ঠিত নীতি: {c.get('principle', '')}

বাংলাদেশে প্রাসঙ্গিকতা: {c.get('relevance', '')}

Citation: {c.get('citation', '')}
দেশ: {c.get('country', '')} | আদালত: {c.get('court', '')} | বছর: {c.get('year', '')}"""

                r = mem.save(
                    category="custody_landmark",
                    title=title,
                    content=content,
                    tags=c.get("tags", []) + [c.get("country", "").lower()],
                    source=f"{c.get('court', '')} ({c.get('year', '')})",
                    references=[c.get("citation", "")],
                )
                log.save(self.NAME, f"নজির সেইভ: {title[:50]}")
                new_cases.append(c)

        except Exception as e:
            log.error(self.NAME, f"JSON parse error: {e}")
            # Raw text হিসেবে সেইভ করো
            mem.save(
                category="custody_landmark",
                title=f"AI Research: {topic} [{country}]",
                content=raw,
                tags=["auto_research", "landmark"],
                source="AI Agent",
            )
            log.save(self.NAME, "Raw research memory তে সেইভ")

        log.done(self.NAME,
                 f"{len(new_cases)}টি নতুন নজির সেইভ হয়েছে")
        return existing + new_cases


class MemoryAgent:
    """Memory manage করে — তথ্য যোগ, আপডেট, সংগঠিত করে।"""
    NAME = "Memory এজেন্ট"

    def save_my_info(self, category: str, title: str, content: str,
                     tags: list = None) -> dict:
        log.step(self.NAME, f"তথ্য সেইভ: {title[:50]}")
        r = mem.save(category, title, content, tags=tags or ["my_case"])
        log.save(self.NAME, r["msg"])
        return r

    def search_and_report(self, query: str) -> str:
        log.step(self.NAME, f"Memory সার্চ: {query}")
        results = mem.search(query)
        if not results:
            return "Memory তে এই বিষয়ে কোনো তথ্য নেই।"
        report = f"'{query}' — {len(results)}টি ফলাফল:\n\n"
        for r in results[:10]:
            cat = CATEGORIES.get(r["category"], r["category"])
            report += f"📌 [{cat}] {r['title']}\n"
            report += f"   {r['content'][:200]}...\n\n"
        log.done(self.NAME, f"{len(results)}টি ফলাফল")
        return report


# ════════════════════════════════════════════════════════════════
#  Master Agent — সব কাজ সমন্বয় করে
# ════════════════════════════════════════════════════════════════

class MasterAgent:
    """
    ব্যবহারকারীর নির্দেশনা বিশ্লেষণ করে →
    সঠিক sub-agent এ পাঠায় → ফলাফল দেয়।

    from auto_agent import master_agent
    result = master_agent.execute("আমার হেফাজত মামলার আরজি লিখে দাও")
    """
    NAME = "Master Agent"

    def __init__(self):
        self.research  = ResearchAgent()
        self.docagent  = DocumentAgent()
        self.writer    = WriterAgent()
        self.landmark  = CaseLandmarkAgent()
        self.memory    = MemoryAgent()
        self._running  = False
        self._result   = None
        self._progress = []   # [(step_name, status)]

    @property
    def is_running(self): return self._running

    @property
    def last_result(self): return self._result

    def _plan(self, instruction: str) -> list[dict]:
        """
        নির্দেশনা বিশ্লেষণ করে execution plan বানাও।
        """
        prompt = f"""একজন আইন সহকারী AI হিসেবে এই নির্দেশনাটি বিশ্লেষণ করো:

"{instruction}"

এই কাজটি করতে কোন কোন ধাপ লাগবে তা JSON array তে দাও:
[
  {{
    "step": 1,
    "task": "কাজের নাম",
    "agent": "research/document/writer/landmark/memory",
    "description": "কী করবে",
    "params": {{"key": "value"}}
  }}
]

Available agents:
- research: আইনি গবেষণা করে
- document: দলিল বিশ্লেষণ করে
- writer: আইনি দলিল লেখে (params: doc_type, facts, relief)
- landmark: যুগান্তকারী মামলা খোঁজে (params: topic, country)
- memory: তথ্য সেইভ ও খোঁজে (params: query বা title, content, category)

সর্বোচ্চ ৫টি ধাপ। JSON ছাড়া কিছু লিখবে না।"""

        raw = _llm(prompt, json_mode=True)
        try:
            plan = json.loads(raw)
            if isinstance(plan, dict):
                plan = list(plan.values())[0]
            return plan if isinstance(plan, list) else []
        except:
            # Fallback: সরাসরি research
            return [{"step": 1, "agent": "research",
                     "task": "গবেষণা",
                     "description": instruction,
                     "params": {"topic": instruction}}]

    def execute(self, instruction: str,
                on_progress: Callable = None) -> str:
        """
        নির্দেশনা execute করো।
        on_progress(step_name, status) callback দিলে live update পাবে।
        """
        self._running  = True
        self._result   = None
        self._progress = []
        results        = []

        try:
            log.info(self.NAME, f"নির্দেশনা পেয়েছি: {instruction[:80]}")

            # Plan
            log.think(self.NAME, "Plan তৈরি হচ্ছে...")
            if on_progress:
                on_progress("Plan তৈরি", "⏳ চলছে")
            plan = self._plan(instruction)
            log.info(self.NAME,
                     f"Plan তৈরি: {len(plan)}টি ধাপ",
                     data={"plan": plan})
            if on_progress:
                on_progress(f"Plan তৈরি ({len(plan)} ধাপ)", "✅ সম্পন্ন")

            # Execute each step
            for step in plan:
                step_name = f"ধাপ {step.get('step', '?')}: {step.get('task', '')}"
                agent_name = step.get("agent", "research")
                params     = step.get("params", {})

                log.step(self.NAME,
                         f"{step_name} [{agent_name}]", data=params)
                if on_progress:
                    on_progress(step_name, "⏳ চলছে")

                try:
                    result = self._run_step(agent_name, params, instruction)
                    results.append(f"### {step_name}\n\n{result}")
                    log.done(self.NAME, f"{step_name} সম্পন্ন")
                    if on_progress:
                        on_progress(step_name, "✅ সম্পন্ন")

                except Exception as e:
                    log.error(self.NAME, f"{step_name} এ সমস্যা: {e}")
                    if on_progress:
                        on_progress(step_name, f"❌ সমস্যা: {str(e)[:40]}")

            # Final summary
            log.think(self.NAME, "সারসংক্ষেপ তৈরি হচ্ছে...")
            combined = "\n\n---\n\n".join(results)
            summary_prompt = f"""নিচের কাজগুলো করা হয়েছে:

{combined[:4000]}

মূল নির্দেশনা: {instruction}

এখন একটি সুসংগত, সম্পূর্ণ উত্তর দাও।
প্রথমে: কী কী করা হয়েছে (সংক্ষেপে)
তারপর: মূল ফলাফল বা দলিল
শেষে: পরবর্তী করণীয়"""

            final = _llm(summary_prompt, system=LAW_SYSTEM)

            # Final output memory তে সেইভ
            fname = f"agent_output/output_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
            fa.save(fname, f"নির্দেশনা: {instruction}\n\n{final}")
            log.save(self.NAME, f"চূড়ান্ত ফলাফল সেইভ: {fname}")

            self._result = final
            log.done(self.NAME,
                     "✅ সব কাজ সম্পন্ন!",
                     data={"output_file": fname})
            if on_progress:
                on_progress("সব কাজ সম্পন্ন", "✅ Done!")

            return final

        except Exception as e:
            log.error(self.NAME, f"Critical error: {e}")
            self._result = f"❌ এজেন্টে সমস্যা হয়েছে: {e}"
            return self._result

        finally:
            self._running = False

    def execute_async(self, instruction: str,
                      on_progress: Callable = None) -> threading.Thread:
        """Background এ execute করো।"""
        t = threading.Thread(
            target=self.execute,
            args=(instruction, on_progress),
            daemon=True,
        )
        t.start()
        return t

    def _run_step(self, agent_name: str, params: dict,
                  original_instruction: str) -> str:
        """একটি ধাপ execute করো।"""
        if agent_name == "research":
            topic = params.get("topic", original_instruction)
            return self.research.run(topic)

        elif agent_name == "document":
            content = params.get("content", original_instruction)
            return self.docagent.analyze(content,
                                         params.get("filename", ""),
                                         params.get("type", "সামগ্রিক"))

        elif agent_name == "writer":
            return self.writer.write(
                doc_type   = params.get("doc_type", "দরখাস্ত"),
                facts      = params.get("facts", original_instruction),
                relief     = params.get("relief", "ন্যায়বিচার"),
                party_info = params.get("party_info", ""),
                court      = params.get("court", "পারিবারিক আদালত"),
                lang       = params.get("lang", "বাংলা"),
            )

        elif agent_name == "landmark":
            cases = self.landmark.find_and_save(
                topic   = params.get("topic", original_instruction),
                country = params.get("country", "সব"),
            )
            return f"{len(cases)}টি landmark case পাওয়া ও সেইভ হয়েছে।"

        elif agent_name == "memory":
            if "query" in params:
                return self.memory.search_and_report(params["query"])
            else:
                r = self.memory.save_my_info(
                    category = params.get("category", "my_case"),
                    title    = params.get("title", "তথ্য"),
                    content  = params.get("content", original_instruction),
                )
                return r["msg"]

        else:
            # Default: research
            return self.research.run(original_instruction)


# ── Singletons ────────────────────────────────────────────────
master_agent = MasterAgent()


# ── Quick test ────────────────────────────────────────────────
if __name__ == "__main__":
    print("=" * 55)
    print("AUTO AGENT TEST")
    print("=" * 55)

    def progress_cb(step, status):
        print(f"  [{status}] {step}")

    result = master_agent.execute(
        "হেফাজত মামলায় মায়ের অধিকার নিয়ে বাংলাদেশ ও ভারতের "
        "যুগান্তকারী রায় খুঁজে বের করো",
        on_progress=progress_cb,
    )
    print("\nফলাফল:")
    print(result[:500])
    print("\nLog (শেষ ১০):")
    for e in log.get_recent(10):
        print(f"  {e['ts']} [{e['level']:5s}] {e['agent']}: {e['message'][:60]}")

