import streamlit as st
import urllib.request
import urllib.parse
import feedparser
import pandas as pd
from deep_translator import GoogleTranslator
import re
import requests
import json
import os
import datetime

st.set_page_config(page_title="Paper Searcher", page_icon="🔬", layout="wide")

# ==========================================
# 💾 本地資料庫設定 (永久保存收藏)
# ==========================================
DATA_FILE = "my_ic_papers.json"

def load_bookmarks():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return []
    return []

def save_bookmarks():
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(st.session_state.bookmarks, f, ensure_ascii=False, indent=4)

# ==========================================
# 🧠 記憶體區塊 (Session State)
# ==========================================
if 'bookmarks' not in st.session_state:
    st.session_state.bookmarks = load_bookmarks()
if 'search_results' not in st.session_state:
    st.session_state.search_results = []
if 'translations' not in st.session_state:
    st.session_state.translations = {}
if 'ai_specs' not in st.session_state:
    st.session_state.ai_specs = {}
if 'start_search' not in st.session_state:
    st.session_state.start_search = False

def trigger_search():
    st.session_state.start_search = True

st.title("🚀 專屬文獻搜尋系統")
st.caption("支援電腦、平板、手機跨裝置瀏覽")

# ==========================================
# 2. 側邊欄：搜尋控制區
# ==========================================
with st.sidebar:
    st.header("🔍 搜尋條件")
    
    db_options = [
        "📚 Semantic Scholar (推: 頂會/IEEE)", 
        "🌐 OpenAlex (推: 最廣泛開源)",
        "📄 arXiv (推: 預印本/物理)"
    ]
    db_choice = st.radio("選擇搜尋引擎", db_options)
    
    user_query = st.text_input(
        "輸入研究關鍵字 (英文)", 
        placeholder="例如: PLL, LDO, ADC...", 
        key="query_input",
        on_change=trigger_search
    )
    
    current_year = 2026
    year_filter = st.radio(
        "時間範圍 (保持高關聯度優先)", 
        ["不限年份 (經典優先)", "近 3 年 (2024-2026)", "近 5 年 (2022-2026)"]
    )
    
    ic_filter = st.checkbox("⚡ 鎖定 IC 設計領域", value=True)
    max_results = st.select_slider("顯示筆數", options=[5, 10, 20, 50], value=10)
    
    st.button("立即搜尋", on_click=trigger_search, use_container_width=True)

# ==========================================
# ⚡ 三引擎搜尋邏輯 
# ==========================================
if st.session_state.start_search and st.session_state.query_input:
    st.session_state.start_search = False
    query = st.session_state.query_input
    engine_name = db_choice.split(" ")[1]
    
    min_year = 0
    if "3 年" in year_filter:
        min_year = current_year - 2
    elif "5 年" in year_filter:
        min_year = current_year - 4
        
    if ic_filter:
        search_keyword = f"{query} (CMOS OR VLSI OR integrated circuit OR mixed-signal)"
    else:
        search_keyword = query
        
    with st.spinner(f'正在使用 {engine_name} 尋找 "{query}"...'):
        st.session_state.translations = {}
        st.session_state.ai_specs = {}
        parsed_results = []
        
        # 引擎 A：Semantic Scholar
        if "Semantic" in db_choice:
            year_param = f"&year={min_year}-{current_year}" if min_year > 0 else ""
            api_url = f"https://api.semanticscholar.org/graph/v1/paper/search?query={urllib.parse.quote(search_keyword)}&limit={max_results}{year_param}&fields=title,authors,year,abstract,url,openAccessPdf"
            headers = {'User-Agent': 'Mozilla/5.0'}
            try:
                r = requests.get(api_url, headers=headers, timeout=10)
                if r.status_code == 200:
                    data = r.json().get('data', [])
                    for paper in data:
                        authors = ", ".join([a['name'] for a in paper.get('authors', [])]) if paper.get('authors') else "Unknown"
                        pdf_link = paper.get('openAccessPdf')['url'] if paper.get('openAccessPdf') else paper.get('url')
                        abstract = paper.get('abstract') or "⚠️ 此篇論文未提供公開摘要。"
                        
                        parsed_results.append({
                            "id": paper.get('paperId', str(len(parsed_results))),
                            "Title": paper.get('title', 'Unknown Title'),
                            "Year": str(paper.get('year', 'N/A')),
                            "Authors": authors,
                            "Summary": abstract,
                            "Link": paper.get('url', '#'),
                            "PDF_Link": pdf_link
                        })
                else:
                    st.error(f"Semantic 伺服器忙碌中 (代碼: {r.status_code})。請改用 OpenAlex 引擎！")
            except Exception as e:
                st.error(f"連線錯誤: {e}")
                
        # 引擎 B：OpenAlex
        elif "OpenAlex" in db_choice:
            year_param = f"&filter=publication_year:>{min_year-1}" if min_year > 0 else ""
            api_url = f"https://api.openalex.org/works?search={urllib.parse.quote(search_keyword)}&per-page={max_results}{year_param}"
            try:
                r = requests.get(api_url, timeout=15)
                if r.status_code == 200:
                    data = r.json().get('results', [])
                    for paper in data:
                        title = paper.get('title') or 'Unknown Title'
                        year = str(paper.get('publication_year', 'N/A'))
                        authors = ", ".join([a['author']['display_name'] for a in paper.get('authorships', [])]) if paper.get('authorships') else "Unknown"
                        link = paper.get('doi') or paper.get('id')
                        pdf_link = paper.get('open_access', {}).get('oa_url') or link
                        
                        inv_idx = paper.get('abstract_inverted_index')
                        abstract = "⚠️ 此篇論文未提供公開摘要。"
                        if inv_idx:
                            word_index = []
                            for word, positions in inv_idx.items():
                                for pos in positions:
                                    word_index.append((pos, word))
                            word_index.sort()
                            abstract = " ".join([word for pos, word in word_index])
                            
                        parsed_results.append({
                            "id": paper.get('id', str(len(parsed_results))),
                            "Title": title,
                            "Year": year,
                            "Authors": authors,
                            "Summary": abstract,
                            "Link": link,
                            "PDF_Link": pdf_link
                        })
                else:
                    st.error(f"OpenAlex 發生錯誤 (代碼: {r.status_code})")
            except Exception as e:
                st.error(f"連線錯誤: {e}")

        # 引擎 C：arXiv
        else:
            base_url = 'http://export.arxiv.org/api/query?'
            if ic_filter:
                encoded_query = f'all:{urllib.parse.quote(query)}+AND+(all:CMOS+OR+all:VLSI+OR+all:%22integrated+circuit%22)'
            else:
                encoded_query = urllib.parse.quote(f'all:{query}')
            
            fetch_limit = max_results * 3 if min_year > 0 else max_results
            url = f"{base_url}search_query={encoded_query}&start=0&max_results={fetch_limit}&sortBy=relevance&sortOrder=descending"
            
            try:
                response = urllib.request.urlopen(url).read()
                feed = feedparser.parse(response)
                for entry in feed.entries:
                    pub_year = entry.published[:4]
                    if min_year > 0 and (not pub_year.isdigit() or int(pub_year) < min_year):
                        continue
                        
                    pdf_url = next((l.href for l in entry.links if 'pdf' in (l.get('title', ''), l.get('type', ''))), entry.link)
                    authors = ', '.join([a.name for a in entry.authors])
                    parsed_results.append({
                        "id": entry.id,
                        "Title": entry.title.replace('\n', ' ').strip(),
                        "Year": pub_year,
                        "Authors": authors,
                        "Summary": entry.summary.replace('\n', ' '),
                        "Link": entry.link,
                        "PDF_Link": pdf_url
                    })
                parsed_results = parsed_results[:max_results]
            except Exception as e:
                st.error(f"連線錯誤: {e}")

        st.session_state.search_results = parsed_results

# ==========================================
# 📚 四大核心功能分頁 (新增 Tab 4)
# ==========================================
tab_search, tab_kanban, tab_review, tab_citation = st.tabs(["🔍 搜尋", "📁 看板", "✍️ 報告", "📑 引用格式"])

# --- Tab 1: 論文搜尋 ---
with tab_search:
    if st.session_state.search_results:
        entries = st.session_state.search_results
        st.success(f"找到 {len(entries)} 筆文獻！")
        
        for entry in entries:
            # 建立標準 IEEE 格式
            ieee_citation = f"{entry['Authors']}, \"{entry['Title']},\" {entry['Year']}. [Online]. Available: {entry['Link']}"

            with st.container():
                st.subheader(entry['Title'])
                st.caption(f"📅 **{entry['Year']}** | 👤 {entry['Authors'][:40]}...")
                
                col1, col2 = st.columns(2)
                with col1:
                    st.markdown(f'<a href="{entry["PDF_Link"]}" target="_blank"><button style="width:100%; background-color:#4CAF50; color:white; border:none; padding:8px 10px; border-radius:5px; cursor:pointer;">📖 閱讀</button></a>', unsafe_allow_html=True)
                with col2:
                    is_saved = any(p['Title'] == entry['Title'] for p in st.session_state.bookmarks)
                    if st.button("⭐ 收藏" if not is_saved else "✅ 已收藏", key=f"bookmark_{entry['id']}", use_container_width=True):
                        if not is_saved:
                            st.session_state.bookmarks.append({
                                "id": entry['id'], "Title": entry['Title'], "Year": entry['Year'],
                                "Citation": ieee_citation, "PDF_Link": entry['PDF_Link'],
                                "Summary": entry['Summary'], "Status": "🔴 待讀"
                            })
                            save_bookmarks()
                            st.rerun()

                with st.expander("摘要、翻譯與規格"):
                    col_a, col_b = st.columns(2)
                    with col_a:
                        if st.button("🇹🇼 翻譯", key=f"trans_{entry['id']}", use_container_width=True):
                            with st.spinner("翻譯中..."):
                                try:
                                    st.session_state.translations[entry['id']] = GoogleTranslator(source='auto', target='zh-TW').translate(entry['Summary'])
                                except:
                                    st.error("翻譯失敗")
                    with col_b:
                        if st.button("🤖 抓規格", key=f"spec_{entry['id']}", use_container_width=True):
                            summary_text = entry['Summary']
                            tech = re.search(r'\b(\d{1,3}[-\s]*(?:nm|nanometer))\b', summary_text, re.IGNORECASE)
                            power = re.search(r'\b(\d+(?:\.\d+)?[-\s]*[uμm]?W)\b', summary_text, re.IGNORECASE)
                            freq = re.search(r'\b(\d+(?:\.\d+)?[-\s]*[kMG]?Hz)\b', summary_text, re.IGNORECASE)
                            
                            specs = f"- **製程:** {tech.group(1) if tech else '⚠️ 未提及'}\n"
                            specs += f"- **功耗:** {power.group(1) if power else '⚠️ 未提及'}\n"
                            specs += f"- **頻率:** {freq.group(1) if freq else '⚠️ 未提及'}"
                            st.session_state.ai_specs[entry['id']] = specs

                    if entry['id'] in st.session_state.translations:
                        st.info(f"**翻譯:** {st.session_state.translations[entry['id']]}")
                    if entry['id'] in st.session_state.ai_specs:
                        st.success(f"**⚡ 規格:**\n{st.session_state.ai_specs[entry['id']]}")
                        
                    st.write(entry['Summary'])
                st.divider()
    else:
        st.info("👈 手機版請點擊左上角 ☰ 打開側邊欄輸入關鍵字。")

# --- Tab 2: 我的文獻看板 ---
with tab_kanban:
    st.header(f"📁 看板 ({len(st.session_state.bookmarks)} 篇)")
    if st.session_state.bookmarks:
        bookmark_df = pd.DataFrame(st.session_state.bookmarks)[["Title", "Year", "Status", "Citation", "PDF_Link"]]
        st.download_button("📥 匯出 CSV 表格", data=bookmark_df.to_csv(index=False).encode('utf-8-sig'), file_name="My_IC_Papers.csv", mime="text/csv", use_container_width=True)
        st.divider()

        for idx, paper in enumerate(st.session_state.bookmarks):
            with st.container():
                st.markdown(f"**{paper['Title']}** ({paper['Year']})")
                col_status, col_del, col_link = st.columns([4, 2, 2])
                with col_status:
                    status_options = ["🔴 待讀", "🟡 閱讀中", "🟢 已讀完"]
                    current_status = paper.get("Status", "🔴 待讀")
                    new_status = st.selectbox("進度", status_options, index=status_options.index(current_status), key=f"status_{idx}", label_visibility="collapsed")
                    if new_status != current_status:
                        st.session_state.bookmarks[idx]["Status"] = new_status
                        save_bookmarks()
                        st.rerun()
                with col_del:
                    if st.button("❌ 移除", key=f"del_{paper['id']}_{idx}", use_container_width=True):
                        st.session_state.bookmarks.pop(idx)
                        save_bookmarks()
                        st.rerun() 
                with col_link:
                    st.markdown(f"[📄 連結]({paper['PDF_Link']})")
            st.divider()
    else:
        st.info("目前沒有收藏文獻。")

# --- Tab 3: 一鍵文獻回顧生成 ---
with tab_review:
    st.header("✍️ AI 報告助手")
    if not st.session_state.bookmarks:
        st.warning("請先收藏至少兩篇論文！")
    else:
        selected_papers = []
        for idx, paper in enumerate(st.session_state.bookmarks):
            if st.checkbox(f"[{paper['Status']}] {paper['Title'][:30]}...", key=f"chk_{idx}"):
                selected_papers.append(paper)
        
        if st.button("🚀 產生 Prompt", use_container_width=True):
            if len(selected_papers) < 2:
                st.error("請勾選 2 篇以上論文！")
            else:
                prompt_text = "請幫我用專業的語氣，為我的「Mixed-Signal IC 設計專題」寫一段文獻回顧。\n"
                prompt_text += "請比較以下幾篇論文的架構差異、製程技術、功耗，以及解決的核心問題：\n\n"
                for idx, sp in enumerate(selected_papers):
                    prompt_text += f"【文獻 {idx+1}】\n標題: {sp['Title']}\n摘要: {sp['Summary']}\n引用: {sp['Citation']}\n\n"
                prompt_text += "最後請統整一個比較表格，並列出參考文獻。"
                st.success("✅ 成功！請複製以下內容：")
                st.code(prompt_text, language="markdown")

# --- Tab 4: 🎯 參考文獻 (References) 一鍵匯出 ---
with tab_citation:
    st.header("📑 參考文獻清單 (IEEE 格式)")
    st.write("寫專題報告時，請直接點擊右上角的複製按鈕，貼到 Word 的最後一頁。")
    
    if st.session_state.bookmarks:
        # 把所有收藏的論文，依照 IEEE 格式加上 [1], [2] 排列好
        citation_text = ""
        for idx, paper in enumerate(st.session_state.bookmarks):
            citation_text += f"[{idx+1}] {paper['Citation']}\n\n"
            
        # 使用 st.code 讓使用者可以一鍵複製全部
        st.code(citation_text, language="markdown")
    else:
        st.info("請先到第一頁收藏論文，這裡會自動幫你排好所有格式！")