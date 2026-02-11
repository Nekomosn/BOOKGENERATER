import streamlit as st
import openai
from streamlit_mermaid import st_mermaid as stm
import re
import markdown
import os
import tempfile
from ebooklib import epub

# --- 1. システム設定 ---
st.set_page_config(page_title="Strategic Book Factory v5.2", layout="wide")

# シークレット管理（ローカル動作確認用にサイドバーでも入力可能にする安全策を追加）
api_key = st.secrets.get("DEEPSEEK_API_KEY")
if not api_key:
    # secrets.tomlがない場合、サイドバーで入力を求める
    api_key = st.sidebar.text_input("DeepSeek API Key", type="password")
    if not api_key:
        st.error("APIキーが設定されていません。.streamlit/secrets.toml を設定するか、サイドバーに入力してください。")
        st.stop()

# --- 2. ステート管理 ---
if 'book_content' not in st.session_state: st.session_state.book_content = {}
if 'current_step_idx' not in st.session_state: st.session_state.current_step_idx = 0
if 'selected_titles' not in st.session_state: st.session_state.selected_titles = {}

# --- 3. 工程定義 ---
STEPS = [
    {"id": "planning", "label": "1. 企画・戦略設定"},
    {"id": "toc", "label": "2. 目次構成 & タイトル選定"},
    {"id": "writing", "label": "3. 本文一括執筆"},
    {"id": "calibration", "label": "4. 戦略的校正（レベル・抽象度調整）"},
    {"id": "packaging", "label": "5. 表紙デザイン & EPUB生成"},
    {"id": "marketing", "label": "6. Amazonマーケティング戦略"},
    {"id": "sales_copy", "label": "7. Amazon販売説明文 & A+コンテンツ"},
    {"id": "yt_script", "label": "8. YouTube動画台本生成"}
]

# --- 4. ロジック関数群 ---

def call_deepseek(system_msg, user_msg):
    """DeepSeek API呼び出し"""
    client = openai.OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    try:
        response = client.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "system", "content": system_msg}, {"role": "user", "content": user_msg}],
            temperature=0.3
        )
        return response.choices[0].message.content
    except Exception as e:
        st.error(f"API Error: {e}")
        return "Error generating content."

def display_content(text, show_diagrams, show_illos):
    """Mermaid図解とイラスト案を処理・表示"""
    if not text:
        return
        
    parts = re.split(r'(``mermaid.*?````)', text, flags=re.DOTALL)
    illo_pattern = re.compile(r'\[IMAGE_PROMPT:(.*?)\]', re.DOTALL)

    for part in parts:
        if part.startswith("```mermaid"):
            if show_diagrams:
                mermaid_code = re.sub(r'^```mermaid\s*', '', part, flags=re.MULTILINE).replace('```', '').strip()
                stm(mermaid_code, height="400px")
        else:
            # イラストプロンプトの処理
            if show_illos:
                html_part = illo_pattern.sub(r"<div style='border:2px dashed #ff4b4b; padding:15px; background:#fff5f5; border-radius:10px; margin:20px 0;'>🎨 <b>イラスト発注指示:</b> \1</div>", part)
                st.markdown(html_part, unsafe_allow_html=True)
            else:
                st.markdown(illo_pattern.sub(r"*(📷 \1)*", part))

def get_cover_html(title, biz_style):
    bg = "#1a1a1a" if biz_style == "狩猟型" else "#f0f4f0"
    color = "#ff4500" if biz_style == "狩猟型" else "#2e4a2e"
    return f"""
    <div style="background:{bg}; color:{color}; padding:40px; border:10px solid {color}; text-align:center; aspect-ratio:3/4; width:300px; margin:auto; font-family:serif;">
        <h2 style="font-size:1.8em; line-height:1.2;">{title}</h2>
        <div style="height:100px;"></div>
        <p style="font-size:0.9em;">Strategic Business Edition</p>
    </div>
    """

def create_epub(title, content_dict):
    """MarkdownからEPUBを生成 (修正版: tempfile使用)"""
    book = epub.EpubBook()
    book.set_identifier('id123456')
    book.set_title(title)
    book.set_language('ja')
    book.add_author('AI Author')

    # 目次の作成用リスト
    chapters = []

    for step in STEPS:
        step_id = step['id']
        text = content_dict.get(step_id, "")
        
        # 本文以外のメタデータ系ステップは除外、またはあとがき等にする
        if step_id in ["planning", "packaging", "marketing", "sales_copy", "yt_script"]: 
            continue
            
        if text:
            # HTML変換
            html_content = markdown.markdown(text)
            chapter_file = f"{step_id}.xhtml"
            chapter = epub.EpubHtml(title=step['label'], file_name=chapter_file, lang='ja')
            chapter.content = f"<h1>{step['label']}</h1>{html_content}"
            book.add_item(chapter)
            chapters.append(chapter)

    # 目次とナビゲーションの設定
    book.toc = (tuple(chapters))
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    
    # スタイル定義（基本）
    style = 'body { font-family: sans-serif; } h1 { text-align: left; }'
    nav_css = epub.EpubItem(uid="style_nav", file_name="style/nav.css", media_type="text/css", content=style)
    book.add_item(nav_css)

    book.spine = ['nav'] + chapters

    # BytesIOに直接書き込めないため、一時ファイルを経由する
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".epub") as tmp:
            tmp_path = tmp.name
        
        epub.write_epub(tmp_path, book, {})
        
        with open(tmp_path, "rb") as f:
            epub_data = f.read()
            
        os.unlink(tmp_path) # 一時ファイル削除
        return epub_data
    except Exception as e:
        st.error(f"EPUB作成エラー: {e}")
        return None

# --- 5. プロンプト生成 ---

def get_sys_prompt(mode="writing", focus="バランス", reader="一般・実務", style="農耕型", diagram=True, illo=True):
    inst = {"理論・原理重視": "Whyを深掘りせよ。", "バランス": "理論と実践を両立せよ。", "実践・行動重視": "HowとKPIに集中せよ。"}
    base = f"レベル:{reader} / スタイル:{style}。{inst.get(focus, '')}"
    
    if mode == "calibration": return f"あなたはプロのエディターです。{base}に基き、文章の具体性を強化し、論理的飛躍を修正してください。"
    if mode == "marketing": return "あなたはAmazonベストセラー作家兼マーケターです。Amazon SEO（キーワード選定）と、購買転換率を高める導線設計を行ってください。"
    if mode == "yt": return "あなたはYouTube構成作家です。視聴維持率(Retention)を最大化するための、フックのある台本を書いてください。"
    
    # Writing mode
    p = f"あなたはプロのビジネス書執筆者です。{base} 抽象論で終わらせず、必ず具体へ落とし込んでください。読者への媚びや過度な賞賛は禁止です。"
    if diagram: p += " 複雑な概念は必ずMermaid記法(```mermaid ... ```)を用いて図解してください。"
    if illo: p += " 章の要所には、挿絵の指示を [IMAGE_PROMPT: 具体的な描写] の形式で挿入してください。"
    return p

def run_pipeline_step(idx, current_topic):
    """ステップ実行ロジック"""
    step = STEPS[idx]
    
    # 過去の文脈を構築
    prev = ""
    for s in STEPS[:idx]:
        content = st.session_state.book_content.get(s['id'], '')
        if content:
            prev += f"\n【{s['label']}】(要約):\n{content[:400]}...\n"
    
    # 状態の取得
    focus = st.session_state.get('content_focus', 'バランス')
    reader = st.session_state.get('reader_level', '一般・実務')
    style = st.session_state.get('biz_style', '農耕型')
    diag = st.session_state.get('sw_diagram', True)
    illo = st.session_state.get('sw_illustration', True)

    mode = "writing"
    if step['id'] in ["calibration", "marketing", "sales_copy", "yt_script"]: 
        mode = step['id']
    
    sys = get_sys_prompt(mode, focus, reader, style, diag, illo)
    
    user_msg = f"テーマ「{current_topic}」における「{step['label']}」のタスクを実行してください。\n\n## 既成のコンテキスト:\n{prev}"
    
    return call_deepseek(sys, user_msg)

# --- 6. UI構築 ---

st.sidebar.title("🛠 パラメータ")
gen_mode = st.sidebar.radio("モード", ["段階的生成 (Manual) / 本番採用", "一括生成 (Batch) / プロトタイプ"])
st.sidebar.divider()

st.session_state.content_focus = st.sidebar.select_slider(
    "内容の焦点", options=["理論・原理重視", "バランス", "実践・行動重視"], value="バランス"
)
st.session_state.reader_level = st.sidebar.select_slider("読者レベル", options=["初学者", "一般・実務", "上級・専門"])
st.session_state.biz_style = st.sidebar.radio("スタイル", ["狩猟型", "農耕型"])

st.sidebar.divider()
st.session_state.sw_diagram = st.sidebar.toggle("Mermaid図解を表示", value=True)
st.session_state.sw_illustration = st.sidebar.toggle("イラスト案を表示", value=True)

st.title("📖 Strategic Book Factory v5.2")
topic = st.text_input("テーマ", placeholder="例：2026年のAI経営戦略", value="2026年のAI経営戦略")

# --- 7. 実行パイプライン ---

if gen_mode == "段階的生成 (Manual) / 本番採用":
    idx = st.session_state.current_step_idx
    
    if idx < len(STEPS):
        curr_step = STEPS[idx]
        st.subheader(f"Current: {curr_step['label']}")
        
        # 実行ボタン
        if st.button(f"🚀 {curr_step['label']} を実行"):
            if not topic:
                st.warning("テーマを入力してください")
            else:
                with st.spinner("AI Engine 稼働中..."):
                    result = run_pipeline_step(idx, topic)
                    st.session_state.book_content[curr_step['id']] = result

        # 生成結果の表示・修正エリア
        if curr_step['id'] in st.session_state.book_content:
            
            # TOC（目次）ステップ固有のロジック: タイトル案出し
            if curr_step['id'] == "toc":
                st.info("💡 タイトル案の生成と選択")
                if st.button("タイトル案を生成する"):
                    with st.spinner("タイトル案を思考中..."):
                        # ここだけ簡易呼び出し
                        prompt = f"テーマ「{topic}」のビジネス書について、売れる章タイトル（第1章〜第5章）の案を各章10個ずつリストアップしてください。"
                        st.session_state['temp_titles_raw'] = call_deepseek("敏腕編集者", prompt)

                if 'temp_titles_raw' in st.session_state:
                    st.text_area("AI提案タイトルリスト", st.session_state['temp_titles_raw'], height=150)
                    st.caption("※ここから気に入ったものをコピーして下の本文（修正）に反映させてください。")

            # エディタエリア
            new_content = st.text_area(
                "内容修正:", 
                st.session_state.book_content[curr_step['id']], 
                height=400,
                key=f"editor_{curr_step['id']}" # keyを一意にする
            )
            # 修正を即時反映
            st.session_state.book_content[curr_step['id']] = new_content

            # プレビュー表示
            st.markdown("---")
            st.caption("プレビュー")
            display_content(new_content, st.session_state.sw_diagram, st.session_state.sw_illustration)
            
            # Packagingステップ固有: EPUB DL
            if curr_step['id'] == "packaging":
                st.markdown(get_cover_html(topic, st.session_state.biz_style), unsafe_allow_html=True)
                epub_data = create_epub(topic, st.session_state.book_content)
                if epub_data:
                    st.download_button("📥 EPUBをダウンロード", epub_data, file_name=f"{topic}.epub", mime="application/epub+zip")

            # 次へ進むボタン
            if st.button("✅ 確定して次へ"):
                st.session_state.current_step_idx += 1
                st.rerun()
    else:
        st.success("全ての工程が完了しました！")
        if st.button("最初からやり直す"):
            st.session_state.clear()
            st.rerun()

else:
    # 一括生成モード
    if st.button("一括生成スタート"):
        if not topic:
            st.error("テーマを入力してください")
        else:
            with st.status("フルパイプライン実行中...", expanded=True) as status:
                for i in range(len(STEPS)):
                    step_label = STEPS[i]['label']
                    status.write(f"実行中: {step_label}")
                    st.session_state.book_content[STEPS[i]['id']] = run_pipeline_step(i, topic)
                status.update(label="完了", state="complete", expanded=False)
            st.session_state.current_step_idx = len(STEPS)

# --- 8. 最終表示 ---
if st.session_state.book_content:
    st.divider()
    st.subheader("📚 成果物一覧")
    
    # タブ生成（データがあるものだけ）
    valid_steps = [s for s in STEPS if s['id'] in st.session_state.book_content]
    if valid_steps:
        tabs = st.tabs([s['label'] for s in valid_steps])
        for i, tab in enumerate(tabs):
            step = valid_steps[i]
            with tab:
                display_content(st.session_state.book_content[step['id']], st.session_state.sw_diagram, st.session_state.sw_illustration)

    full_md = "\n\n".join([f"# {s['label']}\n{st.session_state.book_content.get(s['id'], '')}" for s in STEPS])
    st.download_button("📥 全データ(Markdown)を保存", full_md, file_name=f"{topic}_all.md")

if st.sidebar.button("リセット"):
    st.session_state.clear()
    st.rerun()