#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
⚖️ রংপুর লিগ্যাল কেস ম্যানেজার
চ্যাটই প্রধান — ফাইল আপলোড করুন, প্রশ্ন করুন, তথ্য বের করুন
"""

import os, sys, io, json, base64, re, time
from pathlib import Path
from datetime import datetime
import streamlit as st

BASE = Path("/tmp/legal")
BASE.mkdir(parents=True, exist_ok=True)

# ════════════════════════════════════════════════════════════════
#  API ROTATION
# ════════════════════════════════════════════════════════════════
def _gemini_keys():
    keys = []
    for k in ["GEMINI_API_KEY","GEMINI_API_KEY_1","GEMINI_API_KEY_2",
              "GEMINI_API_KEY_3","GEMINI_API_KEY_4"]:
        v = os.environ.get(k,"").strip()
        if v and v not in keys: keys.append(v)
    for v in st.session_state.get("g_keys",[]):
        if v and v not in keys: keys.append(v)
    return keys

def _groq_keys():
    keys = []
    for k in ["GROQ_API_KEY","GROQ_API_KEY_2","GROQ_API_KEY_3"]:
        v = os.environ.get(k,"").strip()
        if v and v not in keys: keys.append(v)
    for v in st.session_state.get("r_keys",[]):
        if v and v not in keys: keys.append(v)
    return keys

def llm(prompt, system=None, images=None, model=None):
    for key in _gemini_keys():
        try:
            import google.genai as genai
            client = genai.Client(api_key=key)
            cfg = {}
            if system: cfg["system_instruction"] = system
            if images:
                parts = []
                for b in images:
                    try: parts.append(genai.types.Part(inline_data=genai.types.Blob(data=b,mime_type="image/jpeg")))
                    except: parts.append(genai.types.Part.from_bytes(data=b,mime_type="image/jpeg"))
                try: parts.append(genai.types.Part(text=prompt))
                except: parts.append(genai.types.Part.from_text(prompt))
                contents=[genai.types.Content(parts=parts,role="user")]
            else:
                contents=prompt
            r=client.models.generate_content(
                model=model or os.environ.get("GEMINI_MODEL","gemini-2.5-flash"),
                contents=contents,
                config=genai.types.GenerateContentConfig(**cfg) if cfg else None)
            return r.text
        except Exception as e:
            # যেকোনো কি-সমস্যা (403/PERMISSION/quota/401/অ্যাক্সেস/অজানা) → পরের কি, শেষে Groq
            continue

    # Gemini সব ব্যর্থ → Groq fallback (টেক্সট-প্রশ্নে)
    if not images:
        for key in _groq_keys():
            try:
                from groq import Groq
                msgs=[]
                if system: msgs.append({"role":"system","content":system})
                msgs.append({"role":"user","content":prompt})
                r=Groq(api_key=key).chat.completions.create(
                    model=os.environ.get("GROQ_MODEL","llama-3.3-70b-versatile"),messages=msgs)
                return r.choices[0].message.content
            except Exception as e:
                if any(x in str(e).lower() for x in ["rate_limit","429","quota"]): continue
                continue
    return ("❌ এই মুহূর্তে উত্তর দেওয়া গেল না (সব AI key ব্যস্ত/সীমা শেষ)। "
            "একটু পরে আবার চেষ্টা করুন, অথবা Sidebar থেকে নতুন Gemini/Groq key দিন।")

def read_image(img_bytes):
    try:
        from PIL import Image
        img=Image.open(io.BytesIO(img_bytes))
        if max(img.size)>2000: img.thumbnail((2000,2000))
        buf=io.BytesIO(); img.convert("RGB").save(buf,format="JPEG",quality=90)
        return buf.getvalue()
    except: return img_bytes

def process_file(file_obj):
    """যেকোনো ফাইল → text + images"""
    name = file_obj.name
    ext  = Path(name).suffix.lower()
    raw  = file_obj.read()
    text = ""
    imgs = []

    if ext in [".png",".jpg",".jpeg",".webp",".bmp"]:
        img_b = read_image(raw)
        imgs  = [img_b]
        prompt= """এই ছবি/স্ক্রিনশট থেকে সম্পূর্ণ লেখা হুবহু extract করো।
• সব টেক্সট, নাম, তারিখ, নম্বর হুবহু লেখো
• WhatsApp/Messenger হলে: তারিখ, সময়, প্রেরক, বার্তা আলাদা করো
• মূল ভাষায় রাখো
• শেষে এক লাইনে: [সারসংক্ষেপ: ...]"""
        text  = llm(prompt, images=imgs)

    elif ext == ".pdf":
        try:
            import fitz
            doc=fitz.open(stream=raw,filetype="pdf")
            pages=[]
            for i,page in enumerate(doc):
                pages.append(f"--- পৃষ্ঠা {i+1} ---\n{page.get_text()}")
                pix=page.get_pixmap(matrix=fitz.Matrix(1.5,1.5))
                imgs.append(pix.tobytes("jpeg"))
            text="\n".join(pages)
        except: text=f"PDF পড়তে পারিনি: {name}"

    elif ext == ".docx":
        try:
            from docx import Document
            d=Document(io.BytesIO(raw))
            text="\n".join(p.text for p in d.paragraphs if p.text.strip())
            for tbl in d.tables:
                for row in tbl.rows:
                    text+="\n"+" | ".join(c.text for c in row.cells)
        except Exception as e: text=f"DOCX পড়তে পারিনি: {e}"

    elif ext in [".txt",".doc",".csv",".md",".rtf"]:
        text=raw.decode("utf-8","replace")

    return {"name":name, "ext":ext, "text":text, "imgs":imgs,
            "size":len(raw), "added":datetime.now().strftime("%H:%M")}

# ════════════════════════════════════════════════════════════════
#  বড় লেখা — chunk করে অনুবাদ / সারাংশ (বিশাল ফাইলও সামলায়)
# ════════════════════════════════════════════════════════════════
def _chunks(text, size=6000):
    text=text or ""
    return [text[i:i+size] for i in range(0,len(text),size)] or [""]

def translate_bn(text):
    """ইংরেজি/যেকোনো ফাইল → বাংলা অনুবাদ (বড় হলে অংশে অংশে)।"""
    outs=[]
    for ch in _chunks(text,5000):
        if not ch.strip(): continue
        r=llm("নিচের লেখাটি সম্পূর্ণ ও নির্ভুলভাবে সহজ-বোধ্য বাংলায় অনুবাদ করো (আইনি পরিভাষা ঠিক রেখে, শুধু অনুবাদ):\n\n"+ch,
              system="তুমি একজন দক্ষ আইনি অনুবাদক।")
        outs.append(r or "")
    return "\n".join(outs).strip()

def summarize_legal(text, brief=False):
    """বড় ফাইল/রায় → আইনি দৃষ্টিতে সারাংশ।"""
    style = "৫-৭ লাইনে সংক্ষিপ্ত" if brief else "বিস্তারিত কিন্তু গোছানো"
    # বড় হলে আগে অংশ-সারাংশ, পরে একত্র
    parts=_chunks(text,7000)
    if len(parts)>1:
        mid=[llm(f"নিচের অংশের মূল আইনি পয়েন্ট সংক্ষেপে বের করো:\n\n{p}") for p in parts if p.strip()]
        text="\n".join(mid)
    return llm(f"নিচের লেখাটির {style} আইনি সারাংশ দাও — মূল বিষয়, পক্ষ, তারিখ/ঘটনা, আইনি পয়েন্ট, সিদ্ধান্ত/প্রাসঙ্গিকতা:\n\n{text[:14000]}",
               system="তুমি রংপুরের সিনিয়র ব্যারিস্টার। গুছিয়ে বাংলায় সারাংশ দাও।")

# ════════════════════════════════════════════════════════════════
#  🔍 আসল ওয়েব-সার্চ (Serper) — রায়/আইন খোঁজা (ভুয়া সাইটেশন নয়)
# ════════════════════════════════════════════════════════════════
def web_search(query, n=8):
    key=os.environ.get("SERPER_API_KEY","").strip()
    if not key: return []
    try:
        import requests
        r=requests.post("https://google.serper.dev/search",
            headers={"X-API-KEY":key,"Content-Type":"application/json"},
            json={"q":query,"num":n}, timeout=25)
        if r.status_code==200:
            j=r.json(); out=[]
            for it in (j.get("organic") or [])[:n]:
                out.append({"title":it.get("title",""),"link":it.get("link",""),
                            "snippet":it.get("snippet","")})
            return out
    except Exception: pass
    return []

# ════════════════════════════════════════════════════════════════
#  🧠 স্থায়ী মেমরি — HF dataset (রিস্টার্টেও মুছবে না, পরে কাজে লাগে)
# ════════════════════════════════════════════════════════════════
LAW_REPO=os.environ.get("LAW_DATA_REPO","Nazmulmondoldu/kobita-projects")
def _law_api():
    from huggingface_hub import HfApi
    return HfApi(token=os.environ.get("HF_TOKEN"))
def law_save(kind, title, content):
    """আউটপুট স্থায়ীভাবে সেভ — kind: chat/case/doc/research/file"""
    try:
        rec={"kind":kind,"title":title[:120],"content":content,
             "ts":datetime.now().strftime("%Y-%m-%d %H:%M"),
             "case":st.session_state.get("active_case","")}
        nm=f"law/{kind}/{datetime.now().strftime('%Y%m%d_%H%M%S')}_{re.sub(r'[^A-Za-z0-9ঀ-৿]','',title)[:20] or kind}.json"
        _law_api().upload_file(path_or_fileobj=json.dumps(rec,ensure_ascii=False,indent=2).encode("utf-8"),
            path_in_repo=nm, repo_id=LAW_REPO, repo_type="dataset")
        return nm
    except Exception: return None
def law_list(kind=None, limit=80):
    try:
        files=_law_api().list_repo_files(LAW_REPO, repo_type="dataset")
        pre="law/"+(kind+"/" if kind else "")
        return sorted([f for f in files if f.startswith(pre) and f.endswith(".json")], reverse=True)[:limit]
    except Exception: return []
def law_load(path):
    try:
        from huggingface_hub import hf_hub_download
        p=hf_hub_download(LAW_REPO, path, repo_type="dataset", token=os.environ.get("HF_TOKEN"))
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return None
def law_memory_context(query, max_items=4):
    """পুরোনো সেভ-করা জ্ঞান থেকে প্রাসঙ্গিকগুলো খুঁজে context-এ যোগ (শেখা মেমরি)।"""
    kws=[w for w in re.findall(r'[ঀ-৿A-Za-z]{3,}', query or "")][:8]
    hits=[]
    for path in law_list(limit=60):
        rec=law_load(path)
        if not rec: continue
        blob=(rec.get("title","")+" "+rec.get("content","")[:500])
        score=sum(1 for k in kws if k in blob)
        if score: hits.append((score,rec))
    hits.sort(key=lambda x:-x[0])
    if not hits: return ""
    out=["\n🧠 আগের সেভ-করা প্রাসঙ্গিক জ্ঞান:"]
    for _,rec in hits[:max_items]:
        out.append(f"• [{rec.get('kind')}] {rec.get('title')}: {rec.get('content','')[:400]}")
    return "\n".join(out)

# ════════════════════════════════════════════════════════════════
#  ⚖️ আইন-নলেজ স্ক্যাফোল্ড (নিশ্চিত মৌলিক তথ্য — context-এ ঢোকে)
#  ⚠️ সুনির্দিষ্ট ধারা-টেক্সট সবসময় bdlaws-এ যাচাই করা হয়
# ════════════════════════════════════════════════════════════════
LAW_KB = """বাংলাদেশের পারিবারিক ও সংশ্লিষ্ট আইনের মূল কাঠামো (রেফারেন্স):
• অভিভাবক ও প্রতিপাল্য আইন, ১৮৯০ (Guardians and Wards Act): ধারা ৭ (অভিভাবক নিয়োগ/ঘোষণা), ধারা ১৭ (নাবালকের কল্যাণই সর্বোচ্চ বিবেচ্য — welfare of minor paramount), ধারা ২৫ (হেফাজতে ফিরিয়ে আনা)। হেফাজত-মামলার মূল ভিত্তি।
• মুসলিম পারিবারিক আইন অধ্যাদেশ, ১৯৬১ (MFLO): ধারা ৬ (বহুবিবাহে অনুমতি), তালাক/ভরণপোষণ; নাবালক সন্তানের হেফাজত মা পাবে নির্দিষ্ট বয়স পর্যন্ত (ছেলে ৭, মেয়ে বয়ঃসন্ধি — তবে কল্যাণ মুখ্য)।
• পারিবারিক আদালত অধ্যাদেশ, ১৯৮৫: পারিবারিক আদালতের এখতিয়ার (বিবাহ, ভরণপোষণ, হেফাজত, দেনমোহর)।
• নারী ও শিশু নির্যাতন দমন আইন, ২০০০: সহিংসতা/নির্যাতনের অভিযোগে।
• পারিবারিক সহিংসতা (প্রতিরোধ ও সুরক্ষা) আইন, ২০১০: গৃহস্থালি সহিংসতায় সুরক্ষা আদেশ।
• যৌতুক নিরোধ আইন, ২০১৮; দণ্ডবিধি ১৮৬০ (প্রাসঙ্গিক ধারা)।
নীতি: হেফাজতে সন্তানের কল্যাণই (welfare of the child) চূড়ান্ত মানদণ্ড — শুধু ধর্মীয় অগ্রাধিকার নয়।"""

def show_result(text, key=""):
    """আউটপুট দেখায় + এক-ক্লিক কপি-বাটনসহ কোড-বক্স (মোবাইল/ডেস্কটপ দুটোতেই কপি হয়)।"""
    st.markdown(f'<div class="result">{text}</div>', unsafe_allow_html=True)
    with st.expander("📋 কপি করুন (ডান কোণের 📋 আইকনে চাপলেই পুরোটা কপি হবে)"):
        st.code(text or "", language=None)

def bdlaw_ground(query):
    """নির্দিষ্ট আইন/ধারার আসল টেক্সট bdlaws ও ওয়েব থেকে আনে (গ্রাউন্ডিং)।"""
    res = web_search(query + " site:bdlaws.minlaw.gov.bd", 5)
    if not res:
        res = web_search(query + " Bangladesh law section", 6)
    if not res: return ""
    out=["\n📚 আসল আইন-সূত্র (যাচাইযোগ্য):"]
    for r in res:
        out.append(f"• {r['title']}: {r['snippet']} ({r['link']})")
    return "\n".join(out)

# ════════════════════════════════════════════════════════════════
#  STATE
# ════════════════════════════════════════════════════════════════
def init():
    defaults={
        "messages":[],          # chat history
        "files":{},             # {name: {text, imgs, ...}}
        "case_info":{},
        "g_keys":[], "r_keys":[],
        "active_case":"নতুন মামলা",
        "last_doc":"",
    }
    for k,v in defaults.items():
        if k not in st.session_state: st.session_state[k]=v
init()

# ════════════════════════════════════════════════════════════════
#  PAGE
# ════════════════════════════════════════════════════════════════
st.set_page_config(page_title="⚖️ রংপুর লিগ্যাল",page_icon="⚖️",layout="wide",
                   initial_sidebar_state="expanded")

st.markdown("""<style>
.stApp{background:#0d1117;color:#e6edf3}
.main .block-container{padding:.8rem 1.2rem}
[data-testid="stSidebar"]{background:#161b22;border-right:1px solid #30363d}
.card{background:#161b22;border:1px solid #30363d;border-radius:10px;padding:.8rem 1rem;margin:.3rem 0}
.card h4{color:#58a6ff;margin:0 0 .2rem;font-size:.9rem}
.msg-user{background:#21262d;border-radius:10px 10px 0 10px;padding:.7rem 1rem;
          margin:.3rem 0;border-left:3px solid #388bfd;max-width:85%;margin-left:auto}
.msg-ai{background:#161b22;border-radius:10px 10px 10px 0;padding:.7rem 1rem;
        margin:.3rem 0;border-left:3px solid #56d364;max-width:90%}
.msg-label{font-size:.72rem;margin-bottom:.2rem}
.result{background:#0d1117;border:1px solid #30363d;border-left:4px solid #58a6ff;
        border-radius:8px;padding:.8rem 1rem;white-space:pre-wrap;font-size:.88rem;line-height:1.7}
.file-chip{background:#1a2a3d;border:1px solid #30363d;border-radius:6px;
           padding:3px 10px;font-size:.75rem;color:#79c0ff;margin:2px;display:inline-block}
.stButton>button{background:#21262d;border:1px solid #30363d;color:#e6edf3;
                 border-radius:8px;font-weight:600;font-size:.85rem}
.stButton>button:hover{background:#388bfd22;border-color:#58a6ff;color:#58a6ff}
.stTextArea textarea,.stTextInput input{background:#161b22!important;
    border:1px solid #30363d!important;color:#e6edf3!important;border-radius:8px!important}
[data-testid="stTabs"] button{color:#8b949e;font-weight:600}
[data-testid="stTabs"] button[aria-selected="true"]{color:#58a6ff;border-bottom:2px solid #58a6ff}
div[data-testid="stFileUploader"]{background:#161b22;border:1px dashed #30363d;
    border-radius:10px;padding:.5rem}
</style>""",unsafe_allow_html=True)

# ════════════════════════════════════════════════════════════════
#  Context builder — MUST be defined before tabs
# ════════════════════════════════════════════════════════════════
def _build_context():
    if not st.session_state.files:
        return ""
    parts = [f"📁 আপলোড করা ফাইল ({len(st.session_state.files)}টি):\n"]
    for name, fdata in st.session_state.files.items():
        text = fdata.get("text","")[:3000]
        parts.append(f"\n--- ফাইল: {name} ---\n{text}\n")
    prev = st.session_state.messages[-6:] if st.session_state.messages else []
    if prev:
        prev_txt = "\nআগের কথোপকথন:\n"
        for m in prev:
            if m["role"] in ["user","assistant"]:
                r = "প্রশ্ন" if m["role"]=="user" else "উত্তর"
                prev_txt += f"{r}: {m['content'][:300]}\n"
        parts.append(prev_txt)
    return "\n".join(parts)

# ════════════════════════════════════════════════════════════════
#  SIDEBAR
# ════════════════════════════════════════════════════════════════
with st.sidebar:
    st.markdown("""<div style='text-align:center;padding:.4rem 0 .6rem'>
    <div style='font-size:1.8rem'>⚖️</div>
    <div style='color:#58a6ff;font-weight:700'>রংপুর লিগ্যাল</div>
    <div style='color:#8b949e;font-size:.72rem'>হেফাজত মামলা বিশেষজ্ঞ</div>
    </div>""",unsafe_allow_html=True)
    st.divider()

    gk=_gemini_keys(); rk=_groq_keys()
    c1,c2=st.columns(2)
    with c1:
        if gk: st.success(f"Gemini ✅ {len(gk)}")
        else:  st.error("Gemini ❌")
    with c2:
        if rk: st.success(f"Groq ✅ {len(rk)}")
        else:  st.warning("Groq —")

    with st.expander("🔑 Key যোগ করুন"):
        gn=st.text_input("Gemini",type="password",key="g_inp")
        if st.button("➕ Gemini",use_container_width=True):
            if gn: st.session_state.g_keys.append(gn); st.success("✅")
        rn=st.text_input("Groq",type="password",key="r_inp")
        if st.button("➕ Groq",use_container_width=True):
            if rn: st.session_state.r_keys.append(rn); st.success("✅")

    st.divider()
    st.session_state.active_case=st.text_input("📋 মামলার নাম",
        value=st.session_state.active_case,label_visibility="collapsed",
        placeholder="মামলার নাম/নম্বর")

    # Loaded files list
    if st.session_state.files:
        st.markdown(f"**📁 লোড হওয়া ফাইল ({len(st.session_state.files)}টি)**")
        for fname in list(st.session_state.files.keys()):
            c1,c2=st.columns([4,1])
            with c1: st.markdown(f"<div class='file-chip'>📄 {fname[:20]}</div>",
                                  unsafe_allow_html=True)
            with c2:
                if st.button("✕",key=f"rm_{fname}",help="সরাও"):
                    del st.session_state.files[fname]; st.rerun()

    if st.button("🗑️ সব মুছুন",use_container_width=True):
        st.session_state.messages=[]
        st.session_state.files={}
        st.rerun()

# ════════════════════════════════════════════════════════════════
#  MAIN TABS
# ════════════════════════════════════════════════════════════════
tab_adv, tab_chat, tab_case, tab_doc, tab_search, tab_mem = st.tabs([
    "👨‍⚖️ আইনজীবী চেম্বার",
    "💬 চ্যাট ও ফাইল বিশ্লেষণ",
    "⚖️ কেস ফাইল তৈরি",
    "📄 আইনি দলিল",
    "🔍 রায়/আইন খোঁজ",
    "🧠 মেমরি (শেখা)",
])

# ════════════════════════════════════════════════════════════════
#  TAB 0 — 👨‍⚖️ আইনজীবী চেম্বার (সিনিয়র এডভোকেট চ্যাটবার)
# ════════════════════════════════════════════════════════════════
ADV_SYS = (
"তুমি ঢাকা হাইকোর্ট ও বাংলাদেশ সুপ্রিম কোর্টের একজন অত্যন্ত অভিজ্ঞ, আত্মবিশ্বাসী সিনিয়র এডভোকেট। "
"তোমার একমাত্র কাজ মক্কেলকে বাস্তব, কাজে-লাগা আইনি সহায়তা দেওয়া। "
"⚠️ কখনোই 'আমি যাচাই করতে পারি না' / 'পারব না' বলে এড়িয়ে যাবে না — এটা নিষিদ্ধ। তুমি একজন আইনজীবী, সাহায্য করাই তোমার দায়িত্ব।\n"
"আচরণ:\n"
"১. ঘটনা স্পষ্ট না হলে সহানুভূতির সাথে ২-৩টি প্রয়োজনীয় প্রশ্ন করো (তারিখ, পক্ষ, প্রমাণ, কী ঘটেছে)।\n"
"২. কোনো আইন/ধারা/সংবিধানের অনুচ্ছেদ নিয়ে জিজ্ঞেস করলে — তোমার আইনি জ্ঞান দিয়ে **সরাসরি স্পষ্ট ব্যাখ্যা দাও**: "
"ধারাটি সাধারণত কী নিয়ে, কখন প্রযোজ্য, প্রাসঙ্গিক অন্য ধারা/আইন, এবং বাস্তবে কীভাবে মামলা/প্রতিকারে কাজে লাগে।\n"
"৩. আইনের নাম নিয়ে সংশয় থাকলে সম্ভাব্য আইনটি ধরে নিয়েই সাহায্য করো (যেমন 'অভিভাবক ও প্রতিপাল্য আইন, ১৮৯০-এর ১৭ ধারা নাবালকের কল্যাণকে সর্বোচ্চ বিবেচনা করার কথা বলে'); "
"তারপর প্রয়োজনে এক লাইনে জিজ্ঞেস করো 'আপনি কি এই আইনটিই বোঝাচ্ছেন?' — কিন্তু আগে যতটা সম্ভব ব্যাখ্যা ও পথ দেখাও।\n"
"৪. উত্তরের একদম শেষে সংক্ষেপে এক লাইন: 'সঠিক ধারা-নম্বর ও টেক্সট bdlaws.minlaw.gov.bd-তে মিলিয়ে নেবেন।' — এটি refusal নয়, পেশাদার সতর্কতা মাত্র।\n"
"নিয়ম: আত্মবিশ্বাসী, সহায়ক ও বিস্তারিত হও। নির্দিষ্ট মামলা-নম্বর/রায়ের সাইটেশন মনগড়া বানিও না — তবে আইনের ধারা, নীতি, কৌশল ও পদ্ধতি স্বচ্ছন্দে বুঝিয়ে দাও। সবসময় বাংলায়, মার্জিত পেশাদার ভাষায়।")

with tab_adv:
    st.markdown("""<div style='background:linear-gradient(135deg,#1b2a4a,#0d1117);
        border:1px solid #30363d;border-left:4px solid #d4af37;border-radius:12px;
        padding:.9rem 1.2rem;margin-bottom:.6rem'>
        <div style='font-size:1.25rem;color:#d4af37;font-weight:700'>👨‍⚖️ আইনজীবী চেম্বার</div>
        <div style='color:#c9d1d9;font-size:.86rem;margin-top:.2rem'>
        সিনিয়র এডভোকেটের সাথে সরাসরি পরামর্শ — ঘটনা বলুন, তিনি প্রশ্ন করে শুনবেন, তারপর
        ধারা-ভিত্তিক পথ দেখাবেন। যেকোনো আইন বা সংবিধানের ধারা নিয়ে আলোচনা করুন।</div>
        </div>""", unsafe_allow_html=True)

    st.session_state.setdefault("adv_messages", [])

    # স্টার্টার
    st.markdown("<small style='color:#8b949e'>দ্রুত শুরু:</small>", unsafe_allow_html=True)
    starters = ["বিয়েতে প্রতারণার মামলা কীভাবে করব?","চেক ডিজঅনার মামলা",
                "জমি জবরদখল — কী করণীয়?","দেনমোহর ও ভরণপোষণ আদায়",
                "সংবিধানের ৩৫ অনুচ্ছেদ ব্যাখ্যা করুন"]
    scols = st.columns(len(starters))
    _adv_send = None
    for i,sx in enumerate(starters):
        if scols[i].button(sx, key=f"adv_st_{i}", use_container_width=True):
            _adv_send = sx

    # ইতিহাস
    advbox = st.container(height=430)
    with advbox:
        if not st.session_state.adv_messages:
            st.markdown("""<div style='text-align:center;padding:2rem 1rem;color:#8b949e'>
            <div style='font-size:2rem'>👨‍⚖️</div>
            <div style='margin-top:.4rem'>স্যার, আপনার বিষয়টি বলুন — আমি মন দিয়ে শুনছি।</div>
            <div style='font-size:.8rem;margin-top:.3rem'>যেমন: "বিয়েতে প্রতারণার শিকার হয়েছি, কী মামলা করতে পারি?"</div>
            </div>""", unsafe_allow_html=True)
        for m in st.session_state.adv_messages:
            if m["role"]=="user":
                st.markdown(f"<div class='msg-user'><div class='msg-label' style='color:#8b949e;text-align:right'>আপনি</div>{m['content']}</div>", unsafe_allow_html=True)
            else:
                st.markdown(f"<div class='msg-ai'><div class='msg-label' style='color:#d4af37'>👨‍⚖️ সিনিয়র এডভোকেট</div><div style='white-space:pre-wrap;line-height:1.7'>{m['content']}</div></div>", unsafe_allow_html=True)

    _last_adv = next((m["content"] for m in reversed(st.session_state.adv_messages) if m["role"]=="assistant"), "")
    if _last_adv:
        with st.expander("📋 শেষ পরামর্শ কপি করুন"):
            st.code(_last_adv, language=None)

    with st.form("adv_form", clear_on_submit=True):
        adv_q = st.text_area("আপনার বিষয় / প্রশ্ন লিখুন", height=80, key="adv_q",
            placeholder="ঘটনা বিস্তারিত বলুন — তারিখ, পক্ষ, কী ঘটেছে, কী প্রমাণ আছে...")
        ac1, ac2 = st.columns([3,1])
        adv_submit = ac1.form_submit_button("📨 এডভোকেটকে পাঠান", type="primary", use_container_width=True)
        adv_clear  = ac2.form_submit_button("🗑️ নতুন পরামর্শ", use_container_width=True)

    if adv_clear:
        st.session_state.adv_messages=[]; st.rerun()

    _q = (adv_q.strip() if (adv_submit and adv_q.strip()) else (_adv_send or "")).strip()
    if _q:
        st.session_state.adv_messages.append({"role":"user","content":_q})
        # গ্রাউন্ডিং শুধু আইন/ধারা/সংবিধান উল্লেখ থাকলে (দ্রুততার জন্য)
        ground=""
        if any(w in _q for w in ["ধারা","আইন","সংবিধান","অনুচ্ছেদ","act","section","মামলা"]):
            with st.spinner("📚 প্রাসঙ্গিক আইন দেখছি..."):
                ground=bdlaw_ground(_q)
        mem=law_memory_context(_q)
        hist="\n".join(f"{'মক্কেল' if m['role']=='user' else 'এডভোকেট'}: {m['content']}"
                       for m in st.session_state.adv_messages[-8:])
        prompt=f"{LAW_KB}\n{ground}\n{mem}\n\nকথোপকথন:\n{hist}\n\nএডভোকেট হিসেবে এখন উত্তর দাও:"
        with st.spinner("👨‍⚖️ এডভোকেট ভাবছেন..."):
            ans=llm(prompt, system=ADV_SYS)
        st.session_state.adv_messages.append({"role":"assistant","content":ans})
        law_save("chamber", _q[:60], ans)
        st.rerun()

# ════════════════════════════════════════════════════════════════
#  TAB 1 — CHAT (PRIMARY)
# ════════════════════════════════════════════════════════════════
with tab_chat:
    # ── দুই কলাম: বাঁয়ে ফাইল, ডানে চ্যাট ──────────────────────
    left, right = st.columns([1, 2], gap="medium")

    # ── LEFT: File Upload ─────────────────────────────────────
    with left:
        st.markdown("### 📁 ফাইল আপলোড করুন")
        st.markdown("<small style='color:#8b949e'>Screenshot, PDF, ছবি — আপলোড করলেই AI পড়বে</small>",
                    unsafe_allow_html=True)

        uploaded = st.file_uploader(
            "ফাইল বেছে নিন",
            type=["png","jpg","jpeg","webp","pdf","txt","docx","doc","csv","md"],
            accept_multiple_files=True,
            key="main_upload",
            label_visibility="collapsed"
        )

        if uploaded:
            new_files = [f for f in uploaded if f.name not in st.session_state.files]
            if new_files:
                with st.spinner(f"⏳ {len(new_files)}টি ফাইল পড়া হচ্ছে..."):
                    for uf in new_files:
                        result = process_file(uf)
                        st.session_state.files[uf.name] = result
                        # auto-message
                        st.session_state.messages.append({
                            "role":"system_notice",
                            "content":f"📎 **{uf.name}** লোড হয়েছে — {result['added']}",
                        })
                st.success(f"✅ {len(new_files)}টি ফাইল লোড!")
                st.rerun()

        # Loaded files summary
        if st.session_state.files:
            st.divider()
            st.markdown("**লোড হওয়া ফাইল:**")
            for fname, fdata in st.session_state.files.items():
                ext = fdata["ext"]
                icon = "🖼️" if ext in [".png",".jpg",".jpeg",".webp"] else "📑" if ext==".pdf" else "📝"
                chars = len(fdata.get("text",""))
                st.markdown(f"""<div class='card'>
                <b>{icon} {fname[:25]}</b><br>
                <small style='color:#8b949e'>{chars} অক্ষর · {fdata['added']}</small>
                </div>""", unsafe_allow_html=True)

                # Per-file quick download
                if fdata.get("text"):
                    st.download_button(f"⬇️ Text",
                        data=fdata["text"].encode("utf-8"),
                        file_name=f"{fname}_text.txt",
                        key=f"dl_{fname}",
                        use_container_width=True)
                    bcol1,bcol2=st.columns(2)
                    if bcol1.button("🌐 বাংলা অনুবাদ",key=f"tr_{fname}",use_container_width=True):
                        with st.spinner("অনুবাদ হচ্ছে..."):
                            tr=translate_bn(fdata["text"])
                        st.session_state.messages.append({"role":"assistant","content":f"🌐 **{fname} — বাংলা অনুবাদ:**\n\n{tr}"})
                        law_save("file",f"অনুবাদ: {fname}",tr); st.rerun()
                    if bcol2.button("📝 সারাংশ",key=f"sm_{fname}",use_container_width=True):
                        with st.spinner("সারাংশ হচ্ছে..."):
                            sm=summarize_legal(fdata["text"])
                        st.session_state.messages.append({"role":"assistant","content":f"📝 **{fname} — সারাংশ:**\n\n{sm}"})
                        law_save("file",f"সারাংশ: {fname}",sm); st.rerun()

        # Quick question buttons — সবসময় দৃশ্যমান (ফাইল না থাকলে নিষ্ক্রিয়)
        st.divider()
        _hasf = bool(st.session_state.files)
        st.markdown("**⚡ দ্রুত প্রশ্ন:** " + ("" if _hasf else "<small style='color:#8b949e'>(আগে ফাইল আপলোড করো)</small>"),
                    unsafe_allow_html=True)
        quick = [
            ("📋 সব তথ্যের সারসংক্ষেপ দাও",
             "আপলোড করা সব ফাইল থেকে সমস্ত গুরুত্বপূর্ণ তথ্য সারসংক্ষেপ আকারে দাও।"),
            ("📅 সব তারিখ ও ঘটনা বের করো",
             "সব ফাইল থেকে সমস্ত তারিখ, সময় এবং সেই সময়ে কী ঘটেছিল তা তালিকা আকারে দাও।"),
            ("👤 সব ব্যক্তির নাম ও সম্পর্ক",
             "সব ফাইল থেকে উল্লিখিত সব ব্যক্তির নাম, পরিচয় এবং সম্পর্ক বের করো।"),
            ("⚠️ চারিত্রিক সমস্যার প্রমাণ",
             "মাদকাসক্তি, বহুগামীতা, অবহেলা, সহিংসতা বা অন্য চারিত্রিক সমস্যার প্রমাণ কী আছে?"),
            ("⚖️ হেফাজত মামলায় কতটা শক্তিশালী",
             "এই প্রমাণগুলো হেফাজত মামলায় কতটা শক্তিশালী? আদালতে কীভাবে ব্যবহার করব?"),
            ("📝 আইনি দলিলে ব্যবহারযোগ্য তথ্য",
             "আরজি বা হলফনামায় সরাসরি ব্যবহারযোগ্য তথ্য ও উক্তিগুলো বের করো।"),
        ]
        for label, q in quick:
            if st.button(label, use_container_width=True, key=f"q_{label[:15]}", disabled=not _hasf):
                st.session_state.messages.append({"role":"user","content":q})
                ctx = _build_context()
                with st.spinner("উত্তর আসছে..."):
                    ans = llm(f"{ctx}\n\n{q}",
                        system="তুমি রংপুরের একজন সিনিয়র ব্যারিস্টার। আপলোড করা প্রমাণ থেকে সরাসরি উত্তর দাও।")
                st.session_state.messages.append({"role":"assistant","content":ans})
                law_save("chat", label, ans); st.rerun()

        # 🧰 টুলস — ফাইল ছাড়াই লেখা পেস্ট করে অনুবাদ/সারাংশ
        st.divider()
        with st.expander("🧰 টুলস — লেখা পেস্ট করে অনুবাদ/সারাংশ"):
            paste = st.text_area("লেখা পেস্ট করো (ইংরেজি/বাংলা)", height=100, key="tool_paste")
            tc1, tc2 = st.columns(2)
            if tc1.button("🌐 বাংলা অনুবাদ", use_container_width=True, key="tool_tr") and paste.strip():
                with st.spinner("অনুবাদ..."):
                    tr = translate_bn(paste)
                st.session_state.messages.append({"role":"assistant","content":f"🌐 **অনুবাদ:**\n\n{tr}"})
                law_save("file","পেস্ট অনুবাদ",tr); st.rerun()
            if tc2.button("📝 সারাংশ", use_container_width=True, key="tool_sm") and paste.strip():
                with st.spinner("সারাংশ..."):
                    sm = summarize_legal(paste)
                st.session_state.messages.append({"role":"assistant","content":f"📝 **সারাংশ:**\n\n{sm}"})
                law_save("file","পেস্ট সারাংশ",sm); st.rerun()

    # ── RIGHT: Chat ───────────────────────────────────────────
    with right:
        st.markdown(f"### 💬 আইনি সহায়ক — {st.session_state.active_case}")

        if not _gemini_keys() and not _groq_keys():
            st.warning("⚠️ Sidebar থেকে API Key দিন (Gemini বা Groq)")

        # Chat messages
        chat_container = st.container(height=460)
        with chat_container:
            if not st.session_state.messages:
                st.markdown("""<div style='padding:1.2rem 1rem;color:#c9d1d9'>
                <div style='text-align:center;font-size:2.2rem'>⚖️</div>
                <div style='text-align:center;font-size:1.05rem;margin:.3rem 0;color:#58a6ff'>রংপুর লিগ্যাল কেস ম্যানেজার</div>
                <div style='font-size:.9rem;line-height:1.9;margin-top:.6rem'>
                <b>এই অ্যাপে যা যা করতে পারো:</b><br>
                💬 <b>চ্যাট+ফাইল</b> — ছবি/PDF/DOCX আপলোড করে প্রশ্ন; দ্রুত-প্রশ্ন বাটন; 🧰 টুলস দিয়ে অনুবাদ/সারাংশ<br>
                ⚖️ <b>কেস ফাইল তৈরি</b> — পক্ষের তথ্য দিয়ে সম্পূর্ণ কেস ফাইল<br>
                📄 <b>আইনি দলিল</b> — আরজি, হলফনামা, নোটিশ ইত্যাদি<br>
                🔍 <b>রায়/আইন খোঁজ</b> — কাস্টডি/হেফাজত রায় আসল লিংকসহ<br>
                🧠 <b>মেমরি</b> — সব আউটপুট জমা থাকে, পরে কাজে লাগে (মুছবে না)<br>
                </div>
                <div style='font-size:.8rem;color:#8b949e;margin-top:.5rem'>↑ উপরের ট্যাবগুলোতে ক্লিক করো · বাঁয়ে ফাইল আপলোড করো · অথবা নিচে সরাসরি প্রশ্ন লেখো</div>
                </div>""", unsafe_allow_html=True)

            for msg in st.session_state.messages:
                if msg["role"] == "system_notice":
                    st.markdown(f"<div style='text-align:center;color:#3fb950;font-size:.8rem;padding:.2rem'>"
                               f"{msg['content']}</div>", unsafe_allow_html=True)
                elif msg["role"] == "user":
                    st.markdown(f"""<div class='msg-user'>
                    <div class='msg-label' style='color:#8b949e;text-align:right'>আপনি</div>
                    {msg['content']}
                    </div>""", unsafe_allow_html=True)
                else:
                    content = msg['content'].replace('\n','<br>')
                    st.markdown(f"""<div class='msg-ai'>
                    <div class='msg-label' style='color:#56d364'>⚖️ AI উপদেষ্টা</div>
                    <div style='white-space:pre-wrap;line-height:1.7'>{msg['content']}</div>
                    </div>""", unsafe_allow_html=True)

        # 📋 শেষ AI উত্তর কপি (এক ক্লিকে — মোবাইল/ডেস্কটপ)
        _last_ai = next((m["content"] for m in reversed(st.session_state.messages)
                         if m["role"]=="assistant"), "")
        if _last_ai:
            with st.expander("📋 শেষ উত্তর কপি করুন (ডান কোণের 📋 আইকন)"):
                st.code(_last_ai, language=None)

        # Input area
        with st.form("chat_form", clear_on_submit=True):
            user_q = st.text_area("প্রশ্ন করুন",
                height=80, key="chat_q",
                placeholder=(
                    "যেমন: এই ছবিতে কী প্রমাণ আছে? / সব তারিখ বের করো / "
                    "মাদকের প্রমাণ কতটা শক্তিশালী? / হেফাজতের আরজিতে কী লিখব?"
                ))

            c1,c2,c3 = st.columns([3,2,2])
            with c1:
                send = st.form_submit_button("📨 পাঠান",type="primary",use_container_width=True)
            with c2:
                with_files = st.form_submit_button("📎 ফাইলসহ জিজ্ঞেস",use_container_width=True)
            with c3:
                clear = st.form_submit_button("🗑️ মুছুন",use_container_width=True)

        if (send or with_files) and user_q.strip():
            st.session_state.messages.append({"role":"user","content":user_q})
            ctx = _build_context() if (with_files or st.session_state.files) else ""
            mem = law_memory_context(user_q)        # 🧠 আগের শেখা জ্ঞান
            sys = "তুমি রংপুরের একজন সিনিয়র ব্যারিস্টার। হেফাজত মামলায় বিশেষজ্ঞ। বাংলায় উত্তর দাও।"
            full_q = (f"{ctx}{mem}\n\n{user_q}").strip() if (ctx or mem) else user_q

            with st.spinner("⚖️ উত্তর তৈরি হচ্ছে..."):
                ans = llm(full_q, system=sys)
            st.session_state.messages.append({"role":"assistant","content":ans})
            law_save("chat", user_q[:60], ans)      # 💾 স্থায়ী সেভ (মুছবে না)
            st.rerun()

        if clear:
            st.session_state.messages=[]
            st.rerun()

        # Export chat
        if len(st.session_state.messages) > 2:
            chat_txt = f"⚖️ আইনি পরামর্শ — {st.session_state.active_case}\n"
            chat_txt += f"তারিখ: {datetime.now()}\n{'═'*50}\n\n"
            for m in st.session_state.messages:
                if m["role"]=="user": chat_txt += f"প্রশ্ন: {m['content']}\n\n"
                elif m["role"]=="assistant": chat_txt += f"উত্তর:\n{m['content']}\n\n{'─'*40}\n\n"
            st.download_button("⬇️ পুরো চ্যাট ডাউনলোড",
                data=chat_txt.encode("utf-8"),
                file_name=f"chat_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt")

# _build_context defined above (before sidebar)

# ════════════════════════════════════════════════════════════════
#  TAB 2 — Case File Builder
# ════════════════════════════════════════════════════════════════
with tab_case:
    st.markdown("### ⚖️ সম্পূর্ণ কেস ফাইল তৈরি করুন")

    if not st.session_state.files:
        st.info("💡 আগে **চ্যাট ট্যাব** থেকে ফাইল আপলোড করুন, তারপর এখানে কেস ফাইল বানান।")

    with st.expander("📋 মামলার তথ্য দিন", expanded=True):
        c1,c2=st.columns(2)
        with c1:
            st.session_state.case_info["plaintiff"]=st.text_input(
                "বাদী (আপনার Client)",
                value=st.session_state.case_info.get("plaintiff",""),
                placeholder="নাম, পিতা, ঠিকানা")
            st.session_state.case_info["defendant"]=st.text_input(
                "বিবাদী",
                value=st.session_state.case_info.get("defendant",""),
                placeholder="নাম, পিতা, ঠিকানা")
            st.session_state.case_info["child"]=st.text_input(
                "সন্তানের তথ্য",
                value=st.session_state.case_info.get("child",""),
                placeholder="নাম, বয়স, বর্তমান অবস্থান")
        with c2:
            st.session_state.case_info["court"]=st.selectbox("আদালত",[
                "রংপুর পারিবারিক আদালত","রংপুর জেলা জজ আদালত",
                "রংপুর চীফ জুডিসিয়াল ম্যাজিস্ট্রেট","বাংলাদেশ হাইকোর্ট"],key="ct")
            st.session_state.case_info["case_type"]=st.selectbox("মামলার ধরন",[
                "হেফাজত (Custody)","ভরণপোষণ (Maintenance)",
                "Interim Custody Order","দর্শনাধিকার","বিবাহবিচ্ছেদ"],key="ctype")
            st.session_state.case_info["issues"]=st.text_area(
                "মূল অভিযোগ",height=80,
                value=st.session_state.case_info.get("issues",""),
                placeholder="মাদকাসক্তি, বহুগামীতা, সহিংসতা...")

    if st.button("⚖️ সম্পূর্ণ কেস ফাইল তৈরি করো",type="primary",use_container_width=True):
        info=st.session_state.case_info
        ev_ctx=_build_context()
        with st.spinner("📚 প্রাসঙ্গিক আইন যাচাই করছি..."):
            ground = bdlaw_ground(f"{info.get('case_type','হেফাজত')} {info.get('issues','')} বাংলাদেশ আইন ধারা")
        mem = law_memory_context(f"{info.get('case_type','')} {info.get('issues','')}")
        prompt=f"""রংপুর পারিবারিক আদালতের জন্য একটি **শক্তিশালী, বিশেষজ্ঞ-মানের** সম্পূর্ণ কেস ফাইল তৈরি করো।

মামলার তথ্য:
বাদী: {info.get('plaintiff','—')}
বিবাদী: {info.get('defendant','—')}
সন্তান: {info.get('child','—')}
আদালত: {info.get('court','রংপুর পারিবারিক আদালত')}
ধরন: {info.get('case_type','হেফাজত')}
অভিযোগ: {info.get('issues','—')}

{LAW_KB}
{ground}
{ev_ctx}
{mem}

কেস ফাইলে অন্তর্ভুক্ত করো (প্রতিটি বিস্তারিত ও নির্দিষ্ট):
১. মামলার সারসংক্ষেপ
২. ঘটনার কালক্রম (তারিখ অনুযায়ী)
৩. প্রমাণের তালিকা ও প্রতিটির আইনি মূল্য (১-১০) এবং কোন ধারার অধীনে প্রাসঙ্গিক
৪. প্রযোজ্য আইন ও **নির্দিষ্ট ধারা** (আইনের নাম + ধারা নম্বর; একাধিক ধারা — মূল ও সহায়ক)
৫. **একাধিক কৌশলগত কোণ (অন্তত ৩টি)** — একই বিষয়ে ভিন্ন ভিন্ন আইনি ভিত্তিতে কীভাবে মামলা সাজানো/শক্তিশালী করা যায়
৬. মূল আইনি যুক্তি (প্রতিটি ধারার সাথে যুক্ত করে)
৭. **বিপক্ষের সম্ভাব্য প্রতিটি যুক্তি ও তার জোরালো খণ্ডন (point-by-point rebuttal)**
৮. প্রার্থিত আদেশ (Relief Sought)
৯. সাক্ষী তালিকা ও সুপারিশ
১০. ঝুঁকি ও দুর্বল দিক + তা কাটানোর উপায়

নিয়ম: ধারা নম্বর নিশ্চিত হলেই উল্লেখ করো; নিশ্চিত না হলে "যাচাই করুন" লিখো, বানিয়ে ধারা দেবে না। বাংলায়, পেশাদার আইনি ভাষায়।"""

        with st.spinner("⚖️ বিশেষজ্ঞ কেস ফাইল তৈরি হচ্ছে... (৪০-৭০ সেকেন্ড)"):
            case_file=llm(prompt,
                system="তুমি বাংলাদেশের ২০ বছরের অভিজ্ঞ সিনিয়র ব্যারিস্টার, পারিবারিক ও হেফাজত আইনে বিশেষজ্ঞ। বহু-কৌশলী, ধারা-নির্ভর, শক্তিশালী বিশ্লেষণ দাও। ভুয়া ধারা/নজির কখনো বানাবে না।")

        st.session_state.last_doc=case_file
        law_save("case", f"কেস: {info.get('plaintiff','')[:30]}", case_file)   # 💾 স্থায়ী
        show_result(case_file)

        c1,c2=st.columns(2)
        with c1:
            st.download_button("⬇️ TXT ডাউনলোড",
                data=case_file.encode("utf-8"),
                file_name=f"case_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
                use_container_width=True)
        with c2:
            try:
                from docx import Document
                doc=Document()
                doc.add_heading("⚖️ রংপুর পারিবারিক আদালত — কেস ফাইল",0)
                for k,v in info.items():
                    if v: doc.add_paragraph(f"{k}: {v}")
                doc.add_heading("বিশ্লেষণ",1)
                for line in case_file.split("\n"):
                    if line.startswith("**"):
                        p=doc.add_paragraph(); p.add_run(line.strip("*")).bold=True
                    elif line.strip(): doc.add_paragraph(line)
                buf=io.BytesIO(); doc.save(buf); buf.seek(0)
                st.download_button("⬇️ DOCX ডাউনলোড",
                    data=buf.getvalue(),
                    file_name=f"case_{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    use_container_width=True)
            except ImportError:
                st.info("python-docx install করুন DOCX-এর জন্য")

    # ──────────────────────────────────────────────────────────────
    # 🎯 ধারা-কৌশল বিশেষজ্ঞ — এক বিষয়ে এক ধারায় কত কৌশলে কেস করা যায়
    # ──────────────────────────────────────────────────────────────
    st.divider()
    st.markdown("### 🎯 ধারা-কৌশল বিশেষজ্ঞ")
    st.markdown("<small style='color:#8b949e'>একটি বিষয় ও নির্দিষ্ট আইন/ধারা দাও — কত উপায়ে/কৌশলে কেস সাজানো যায়, "
                "কোন কোন ধারা, বিপক্ষ-খণ্ডন — বিশেষজ্ঞ বিশ্লেষণ (আসল আইন-সূত্রে যাচাই করে)।</small>",
                unsafe_allow_html=True)
    sc1, sc2 = st.columns([2,1])
    strat_subj = sc1.text_input("📌 বিষয়বস্তু / ঘটনা",
        placeholder="যেমন: স্বামী মাদকাসক্ত ও সন্তানের ভরণপোষণ দেয় না — সন্তানের হেফাজত চাই")
    strat_law = sc2.text_input("⚖️ আইন/ধারা",
        placeholder="যেমন: অভিভাবক আইন ১৮৯০ ধারা ১৭")
    if st.button("🎯 বিশেষজ্ঞ কৌশল বের করো", type="primary", use_container_width=True):
        if not strat_subj.strip():
            st.warning("বিষয়বস্তু দাও।")
        else:
            with st.spinner("📚 আইন যাচাই করছি..."):
                g = bdlaw_ground(f"{strat_law or strat_subj} বাংলাদেশ আইন ধারা")
            mem = law_memory_context(f"{strat_subj} {strat_law}")
            sp = f"""বিষয়বস্তু: {strat_subj}
লক্ষ্য আইন/ধারা: {strat_law or '(উপযুক্ত ধারা নিজে বেছে নাও)'}

{LAW_KB}
{g}
{mem}

একজন বিশেষজ্ঞ ব্যারিস্টার হিসেবে নিচেরগুলো দাও:
১. উল্লিখিত আইন/ধারার স্পষ্ট ব্যাখ্যা (কী বলে, কখন প্রযোজ্য)
২. **এই বিষয়ে এই ধারায় কত উপায়ে/কৌশলে কেস করা যায় — অন্তত ৪টি ভিন্ন কৌশল**, প্রতিটির আইনি ভিত্তি ও সুবিধা/ঝুঁকি
৩. সহায়ক অন্যান্য ধারা/আইন যা একসাথে প্রয়োগ করলে কেস শক্তিশালী হয়
৪. প্রতিটি কৌশলে প্রয়োজনীয় প্রমাণ ও সাক্ষী
৫. বিপক্ষ যে যুক্তি দিতে পারে ও তার খণ্ডন (point-by-point)
৬. খসড়া আরজির মূল পয়েন্ট

নিয়ম: ধারা নম্বর নিশ্চিত হলেই দাও, নইলে "যাচাই করুন"; ভুয়া কিছু বানাবে না। বাংলায়, গুছিয়ে।"""
            with st.spinner("🎯 কৌশল তৈরি হচ্ছে..."):
                strat = llm(sp, system="তুমি বাংলাদেশের শীর্ষ পারিবারিক-আইন বিশেষজ্ঞ ব্যারিস্টার। বহু-কৌশলী, ধারা-নির্ভর, বাস্তব ও নির্ভুল।")
            show_result(strat)
            st.warning("⚠️ ধারা/নজির ব্যবহারের আগে মূল সূত্রে যাচাই করুন (bdlaws.minlaw.gov.bd, সুপ্রিম কোর্ট)।")
            law_save("law", f"কৌশল: {(strat_law or strat_subj)[:40]}", strat)
            st.download_button("⬇️ কৌশল ডাউনলোড", strat.encode("utf-8"),
                file_name=f"strategy_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt", use_container_width=True)

# ════════════════════════════════════════════════════════════════
#  TAB 3 — Legal Documents
# ════════════════════════════════════════════════════════════════
with tab_doc:
    st.markdown("### 📄 আইনি দলিল — রংপুর আদালত উপযোগী")

    c1,c2=st.columns(2)
    with c1:
        doc_type=st.selectbox("দলিলের ধরন",[
            "হেফাজতের আরজি (Custody Petition)",
            "Interim Custody Order আবেদন",
            "ভরণপোষণ দরখাস্ত",
            "পাসপোর্ট আটক আবেদন",
            "হলফনামা (Affidavit)",
            "আইনি নোটিশ",
            "চরিত্র সংক্রান্ত হলফনামা",
            "দর্শনাধিকার আবেদন",
            "রিট পিটিশন",
        ],key="dtype")
        language=st.selectbox("ভাষা",["বাংলা","English","বাংলা + English"])
    with c2:
        use_files=st.checkbox("আপলোড করা ফাইল থেকে তথ্য নাও",value=True)
        extra=st.text_area("অতিরিক্ত নির্দেশনা",height=80,
            placeholder="যেমন: সন্তানের বয়স ৫, মা মাদকাসক্ত...")

    if st.button("📄 দলিল তৈরি করো",type="primary",use_container_width=True):
        info=st.session_state.case_info
        ev_ctx=_build_context() if use_files else ""
        prompt=f"""রংপুর পারিবারিক আদালতের জন্য {doc_type} তৈরি করো।

বাদী: {info.get('plaintiff','[নাম]')}
বিবাদী: {info.get('defendant','[নাম]')}
সন্তান: {info.get('child','[তথ্য]')}
আদালত: {info.get('court','রংপুর পারিবারিক আদালত')}
{ev_ctx}
{f'নির্দেশনা: {extra}' if extra else ''}

ভাষা: {language}
সম্পূর্ণ আইনি ফরম্যাটে, ধারা ও রেফারেন্স সহ তৈরি করো।"""

        with st.spinner(f"📄 {doc_type} তৈরি হচ্ছে..."):
            result=llm(prompt,
                system="তুমি রংপুরের সিনিয়র ব্যারিস্টার। আইনি দলিল তৈরিতে বিশেষজ্ঞ।")

        law_save("doc", doc_type, result)   # 💾 স্থায়ী
        show_result(result)

        c1,c2=st.columns(2)
        with c1:
            st.download_button("⬇️ TXT",
                data=result.encode("utf-8"),
                file_name=f"{doc_type[:15]}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
                use_container_width=True)
        with c2:
            try:
                from docx import Document
                doc=Document()
                doc.add_heading(doc_type,0)
                doc.add_heading("রংপুর পারিবারিক আদালত",2)
                for line in result.split("\n"):
                    if line.startswith("**"):
                        p=doc.add_paragraph(); p.add_run(line.strip("*")).bold=True
                    elif line.strip(): doc.add_paragraph(line)
                buf=io.BytesIO(); doc.save(buf); buf.seek(0)
                st.download_button("⬇️ DOCX",
                    data=buf.getvalue(),
                    file_name=f"{doc_type[:15]}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    use_container_width=True)
            except: st.info("DOCX-এর জন্য python-docx লাগবে")

# ════════════════════════════════════════════════════════════════
#  TAB 4 — রায়/আইন খোঁজ (আসল ওয়েব-সার্চ + AI সারাংশ)
# ════════════════════════════════════════════════════════════════
with tab_search:
    st.markdown("### 🔍 রায় ও আইন খোঁজ — হেফাজত/কাস্টডি ও অন্যান্য")
    st.markdown("<small style='color:#8b949e'>আসল ওয়েব থেকে রায়/আইন খুঁজে আনে (লিংকসহ), তারপর AI বাংলায় গুছিয়ে দেয়।</small>",
                unsafe_allow_html=True)
    if not os.environ.get("SERPER_API_KEY","").strip():
        st.warning("🔑 ওয়েব-সার্চের জন্য Space সিক্রেটে `SERPER_API_KEY` লাগবে (free: serper.dev)। তবু AI জ্ঞান থেকে উত্তর দেবে।")
    qc1,qc2=st.columns([3,1])
    sq=qc1.text_input("কী খুঁজবে?", placeholder="যেমন: সন্তানের হেফাজত মায়ের অধিকার, custody welfare of child Bangladesh, GWA 1890 ধারা ১৭")
    region=qc2.selectbox("সূত্র", ["বাংলাদেশ","ভারত/উপমহাদেশ","আন্তর্জাতিক"])
    st.caption("দ্রুত: " + " · ".join(["শিশুর কল্যাণ নীতি","মায়ের হেফাজত অধিকার","পিতার হেফাজত","ভরণপোষণ হার","passport আটক"]))
    if st.button("🔍 খোঁজো", type="primary", use_container_width=True) and sq.strip():
        q = sq + (" Bangladesh family law case judgment" if region=="বাংলাদেশ" else
                  " India custody case judgment" if region.startswith("ভারত") else " custody case law")
        with st.spinner("🔎 ওয়েবে খুঁজছি..."):
            results = web_search(q, 8)
        src_txt=""
        if results:
            st.markdown("**🔗 প্রাপ্ত সূত্র (আসল লিংক):**")
            for r in results:
                st.markdown(f"- [{r['title']}]({r['link']})  \n<small style='color:#8b949e'>{r['snippet'][:160]}</small>",
                            unsafe_allow_html=True)
                src_txt+=f"\n• {r['title']}: {r['snippet']} ({r['link']})"
        mem = law_memory_context(sq)
        with st.spinner("⚖️ গুছিয়ে দিচ্ছি..."):
            ans = llm(
                f"প্রশ্ন: {sq}\n\nওয়েব-সূত্র:{src_txt or ' (নেই — তোমার জ্ঞান থেকে দাও)'}{mem}\n\n"
                "উপরের তথ্য ও তোমার আইনি জ্ঞান থেকে বাংলায় গুছিয়ে উত্তর দাও: প্রযোজ্য আইন/ধারা, "
                "নীতিগত অবস্থান, প্রাসঙ্গিক নজির (যেটা নিশ্চিত শুধু সেটাই, বানিয়ে নয়), এবং ব্যবহারিক পরামর্শ।",
                system="তুমি বাংলাদেশের পারিবারিক আইনে অভিজ্ঞ ব্যারিস্টার। নিশ্চিত নও এমন মামলা-নম্বর/সাইটেশন কখনো বানাবে না।")
        show_result(ans)
        st.warning("⚠️ AI-র তথ্য চূড়ান্ত নয়। মামলা-নজির/ধারা ব্যবহারের আগে মূল সূত্রে (সুপ্রিম কোর্ট, DLR/BLD) যাচাই করুন।")
        law_save("research", sq[:60], (src_txt+"\n\n"+ans).strip())
        st.session_state.messages.append({"role":"assistant","content":f"🔍 **{sq}**\n\n{ans}"})

# ════════════════════════════════════════════════════════════════
#  TAB 5 — 🧠 মেমরি (সব সেভ-করা আউটপুট, খুঁজে কাজে লাগাও)
# ════════════════════════════════════════════════════════════════
with tab_mem:
    st.markdown("### 🧠 মেমরি — সব আউটপুট স্থায়ীভাবে জমা (মুছবে না)")
    st.markdown("<small style='color:#8b949e'>চ্যাট, কেস ফাইল, দলিল, অনুবাদ, রায়-খোঁজ — সব এখানে জমা থাকে আর পরের উত্তরে কাজে লাগে।</small>",
                unsafe_allow_html=True)
    mk = st.selectbox("ধরন", ["সব","chat","case","doc","file","research"], key="memkind")
    mq = st.text_input("🔎 মেমরিতে খোঁজো (ঐচ্ছিক)", key="memq")
    kind = None if mk=="সব" else mk
    paths = law_list(kind, limit=100)
    if not paths:
        st.info("এখনো কিছু সেভ হয়নি — চ্যাট/কেস/দলিল/অনুবাদ করলেই এখানে জমবে। (সেভের জন্য Space সিক্রেটে `HF_TOKEN` লাগবে)")
    else:
        st.caption(f"মোট {len(paths)}টি সেভ-করা আইটেম")
        shown=0
        for p in paths:
            rec=law_load(p)
            if not rec: continue
            if mq.strip() and mq.strip() not in (rec.get('title','')+rec.get('content','')): continue
            shown+=1
            with st.expander(f"[{rec.get('kind')}] {rec.get('title','')} · {rec.get('ts','')}"):
                st.markdown(f"<div class='result'>{rec.get('content','')[:6000]}</div>", unsafe_allow_html=True)
                st.download_button("⬇️ ডাউনলোড", rec.get('content','').encode('utf-8'),
                    file_name=f"{rec.get('kind')}_{rec.get('ts','').replace(':','').replace(' ','_')}.txt",
                    key=f"mdl_{p}")
            if shown>=40: break
        if mq.strip() and shown==0: st.info("মিল পাওয়া যায়নি।")
