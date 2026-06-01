import streamlit as st
import subprocess
import os
import sys
import shutil
import base64
import zipfile
import pytesseract
import time
import io
from PIL import Image

# --- 1. 页面与全局配置 ---
st.set_page_config(page_title="OCR 智能改造工作站 | 手抓饼出品", page_icon="🏥", layout="wide")

st.markdown("""
<style>
    [data-testid="stFileUploadDropzone"] div div::before {
        content: "拖拽文件到此处 (支持批量上传)";
        color: #31333F; font-weight: 600; font-size: 16px; display: block; margin-bottom: 5px;
    }
    [data-testid="stFileUploadDropzone"] div div span { display: none; }
    [data-testid="stFileUploadDropzone"] div div small { display: none !important; }
    [data-testid="baseButton-secondary"] { position: relative; }
    [data-testid="baseButton-secondary"]::after {
        content: "📁 浏览并选择文件"; position: absolute; top: 0; left: 0; right: 0; bottom: 0;
        background-color: white; display: flex; align-items: center; justify-content: center;
        border-radius: 0.5rem; z-index: 10;
    }
    .shouzhuabing-footer {
        position: fixed; bottom: 10px; right: 15px; font-size: 13px; color: #888;
        z-index: 100; background: rgba(255,255,255,0.8); padding: 4px 8px; border-radius: 4px;
    }
    @keyframes fadeUp {
        from { opacity: 0; transform: translateY(10px); }
        to { opacity: 1; transform: translateY(0); }
    }
    @keyframes softPulse {
        0%, 100% { box-shadow: 0 0 0 rgba(40, 167, 69, 0); }
        50% { box-shadow: 0 0 0 4px rgba(40, 167, 69, 0.10); }
    }
    .block-container {
        padding-top: 2rem;
        animation: fadeUp 0.35s ease-out;
    }
    [data-testid="stFileUploadDropzone"] {
        border: 1px dashed #7aa7c7;
        transition: border-color 0.2s ease, background-color 0.2s ease, transform 0.2s ease;
    }
    [data-testid="stFileUploadDropzone"]:hover {
        border-color: #2b7a78;
        background: rgba(43, 122, 120, 0.06);
        transform: translateY(-1px);
    }
    .stButton > button, .stDownloadButton > button {
        transition: transform 0.16s ease, box-shadow 0.16s ease, filter 0.16s ease;
    }
    .stButton > button:hover, .stDownloadButton > button:hover {
        transform: translateY(-1px);
        box-shadow: 0 6px 18px rgba(22, 45, 58, 0.14);
        filter: brightness(1.01);
    }
    .job-card {
        animation: fadeUp 0.28s ease-out;
        border-left: 4px solid #2b7a78;
        background: linear-gradient(90deg, rgba(43,122,120,0.08), rgba(255,255,255,0));
        padding: 0.75rem 0.9rem;
        margin: 0.6rem 0 1rem 0;
        border-radius: 6px;
    }
    .running-dot {
        display: inline-block;
        width: 0.65rem;
        height: 0.65rem;
        margin-right: 0.35rem;
        border-radius: 999px;
        background: #28a745;
        animation: softPulse 1.2s ease-in-out infinite;
    }
</style>
<div class="shouzhuabing-footer">© 2026 手抓饼 (SZB) 保留所有权利.</div>
""", unsafe_allow_html=True)

# --- 目录配置 ---
WORK_DIR = "/tmp/workspace"      # 网页上传的临时处理区
LOCAL_INPUT = "/app/input"       # 映射到你电脑物理硬盘的 input 文件夹
LOCAL_OUTPUT = "/app/output"     # 映射到你电脑物理硬盘的 output 文件夹

os.makedirs(WORK_DIR, exist_ok=True)
os.makedirs(LOCAL_INPUT, exist_ok=True)
os.makedirs(LOCAL_OUTPUT, exist_ok=True)

# 初始化 Session State
if 'processed_pdfs' not in st.session_state: st.session_state['processed_pdfs'] = []
if 'img_ocr_results' not in st.session_state: st.session_state['img_ocr_results'] = {}
if 'last_job' not in st.session_state: st.session_state['last_job'] = None

def clean_directory(directory):
    for name in os.listdir(directory):
        path = os.path.join(directory, name)
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        else:
            os.remove(path)

def file_size_label(size_bytes):
    size = float(size_bytes)
    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024

def build_ocr_command(input_path, output_path, optimize_level, text_mode):
    cmd = ["ocrmypdf", "-l", "chi_sim+eng", "--optimize", str(optimize_level)]
    if "Skip" in text_mode:
        cmd.append("--skip-text")
    elif "Redo" in text_mode:
        cmd.append("--redo-ocr")
    elif "Force" in text_mode:
        cmd.extend(["--force-ocr", "--oversample", "300"])
    cmd.extend([input_path, output_path])
    return cmd

def run_command(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True)

def mark_job(title, total, ok_count, failed_count, seconds):
    st.session_state['last_job'] = {
        "title": title,
        "total": total,
        "ok": ok_count,
        "failed": failed_count,
        "seconds": seconds,
    }

def render_last_job():
    job = st.session_state.get('last_job')
    if not job:
        return
    st.markdown(
        f"""
        <div class="job-card">
            <span class="running-dot"></span>
            <strong>{job['title']}</strong>
            · 共 {job['total']} 个 · 成功 {job['ok']} 个 · 失败 {job['failed']} 个 · 用时 {job['seconds']:.1f}s
        </div>
        """,
        unsafe_allow_html=True,
    )

st.title("🏥 OCR 智能改造工作站")
render_last_job()

# --- 🎯 界面切分：五大核心功能 ---
tab_web, tab_local, tab_img, tab_img2pdf, tab_merge = st.tabs([
    "📄 网页上传处理 (日常使用)", 
    "📁 本地目录批量处理 (超大课件专属)", 
    "🖼️ 纯图片文字提取",
    "🖼️ 图片合成 PDF",
    "📑 文档合并 (PDF/PPT)"
])

# ==========================================
# 标签页 1：网页上传处理 (保留原有)
# ==========================================
with tab_web:
    st.markdown("> **💡 提示：** 适合处理日常几十 MB 以内的小课件，处理完直接在网页预览下载。")
    with st.expander("⚙️ 展开调整 PDF 处理参数", expanded=True):
        col1, col2 = st.columns(2)
        with col1: optimize = st.selectbox("🗜️ 压缩优化等级", [1, 2, 3], index=0, key="web_opt")
        with col2: text_handling = st.selectbox("🚨 自带文字层处理方式", ["1. 跳过 (Skip)", "2. 覆盖 (Redo)", "3. 强制 (Force)"], index=0, key="web_txt")

    uploaded_pdfs = st.file_uploader(" ", type="pdf", accept_multiple_files=True, key="pdf_uploader")
    if uploaded_pdfs:
        total_upload_size = sum(uploaded_file.size for uploaded_file in uploaded_pdfs)
        m1, m2, m3 = st.columns(3)
        m1.metric("待处理 PDF", len(uploaded_pdfs))
        m2.metric("上传总大小", file_size_label(total_upload_size))
        m3.metric("处理模式", text_handling.split(" ")[-1].strip("()"))
        if st.session_state['processed_pdfs'] and st.button("🧹 清空上一轮结果", use_container_width=True):
            st.session_state['processed_pdfs'] = []
            st.rerun()
        if st.button("🚀 开始网页改造 PDF", type="primary", use_container_width=True):
            clean_directory(WORK_DIR)
            processed_files = []
            failed_count = 0
            started_at = time.time()
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            for i, uploaded_file in enumerate(uploaded_pdfs):
                status_text.text(f"⏳ 正在处理: {uploaded_file.name} ...")
                input_path = os.path.join(WORK_DIR, f"IN_{uploaded_file.name}")
                output_path = os.path.join(WORK_DIR, f"OCR_{uploaded_file.name}")
                with open(input_path, "wb") as f: f.write(uploaded_file.getbuffer())
                
                cmd = build_ocr_command(input_path, output_path, optimize, text_handling)
                
                try:
                    run_command(cmd)
                    processed_files.append(output_path)
                except subprocess.CalledProcessError as e:
                    failed_count += 1
                    st.error(f"❌ {uploaded_file.name} 处理失败: \n{e.stderr}")
                progress_bar.progress((i + 1) / len(uploaded_pdfs))
                
            status_text.success("✅ PDF 处理完成！")
            st.session_state['processed_pdfs'] = processed_files
            mark_job("网页 PDF 改造完成", len(uploaded_pdfs), len(processed_files), failed_count, time.time() - started_at)
            st.rerun()

    if st.session_state['processed_pdfs']:
        st.divider()
        files_to_show = st.session_state['processed_pdfs']
        if len(files_to_show) > 1:
            zip_path = os.path.join(WORK_DIR, "All_OCR_Documents.zip")
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                for file_path in files_to_show: zipf.write(file_path, os.path.basename(file_path))
            with open(zip_path, "rb") as f:
                st.download_button("📦 一键下载全部 (ZIP)", f.read(), "改造完成的课件.zip", "application/zip", type="primary", use_container_width=True)
        for file_path in files_to_show:
            file_name = os.path.basename(file_path)
            with st.expander(f"👁️ 点击预览 / 下载：{file_name}", expanded=False):
                with open(file_path, "rb") as f:
                    pdf_bytes = f.read()
                    st.download_button(f"⬇️ 下载当前文件", pdf_bytes, file_name, "application/pdf", key=f"dl_{file_name}")
                base64_pdf = base64.b64encode(pdf_bytes).decode('utf-8')
                st.markdown(f'<iframe src="data:application/pdf;base64,{base64_pdf}" width="100%" height="800px"></iframe>', unsafe_allow_html=True)

# ==========================================
# 标签页 2：本地物理目录处理 (全新核心功能)
# ==========================================
with tab_local:
    st.markdown("> **💡 提示：** 请打开电脑本机代码目录下的 `input` 文件夹，把几个 G 的课件直接扔进去，处理结果会自动输出到 `output` 文件夹。")
    
    col_btn, col_info = st.columns([1, 4])
    with col_btn:
        # 核心刷新逻辑：点击按钮重载页面读取最新物理硬盘文件
        if st.button("🔄 重新读取 input 目录", use_container_width=True):
            st.rerun()
            
    # 扫描绑定的物理目录
    valid_pdfs = [f for f in os.listdir(LOCAL_INPUT) if f.lower().endswith(".pdf")]
    
    if not valid_pdfs:
        st.warning("⚠️ 你的 `input` 文件夹现在是空的。请先将 PDF 复制进去，然后点击左侧的【刷新读取】按钮。")
    else:
        st.success(f"📦 发现 {len(valid_pdfs)} 个排队等待处理的 PDF 文件：")
        total_local_size = sum(os.path.getsize(os.path.join(LOCAL_INPUT, f)) for f in valid_pdfs)
        done_files = [f for f in valid_pdfs if os.path.exists(os.path.join(LOCAL_OUTPUT, f"OCR_{f}"))]
        m1, m2, m3 = st.columns(3)
        m1.metric("input 文件", len(valid_pdfs))
        m2.metric("总大小", file_size_label(total_local_size))
        m3.metric("已存在输出", len(done_files))
        with st.expander("📋 查看待处理文件", expanded=False):
            st.code("\n".join(valid_pdfs))
        
        with st.expander("⚙️ 展开调整 PDF 处理参数", expanded=True):
            col1, col2 = st.columns(2)
            with col1: local_optimize = st.selectbox("🗜️ 压缩优化等级 ", [1, 2, 3], index=0, key="loc_opt")
            with col2: local_text_handling = st.selectbox("🚨 自带文字层处理方式 ", ["1. 跳过 (Skip)", "2. 覆盖 (Redo)", "3. 强制 (Force)"], index=0, key="loc_txt")
            skip_existing = st.checkbox("跳过 output 中已经存在的 OCR 文件", value=True, key="loc_skip_existing")
        
        if st.button("🚀 开始批量轰炸处理", type="primary", use_container_width=True):
            queued_pdfs = [
                filename for filename in valid_pdfs
                if not (skip_existing and os.path.exists(os.path.join(LOCAL_OUTPUT, f"OCR_{filename}")))
            ]
            if not queued_pdfs:
                st.info("所有文件都已经有对应输出了。如果需要重跑，请取消“跳过已存在 OCR 文件”。")
                st.stop()

            progress_bar = st.progress(0)
            status_text = st.empty()
            success_count = 0
            failed_count = 0
            skipped_count = len(valid_pdfs) - len(queued_pdfs)
            started_at = time.time()
            
            for i, filename in enumerate(queued_pdfs):
                status_text.text(f"⏳ 正在处理 [{i+1}/{len(queued_pdfs)}]: {filename} ...")
                
                input_path = os.path.join(LOCAL_INPUT, filename)
                output_path = os.path.join(LOCAL_OUTPUT, f"OCR_{filename}")
                
                cmd = build_ocr_command(input_path, output_path, local_optimize, local_text_handling)
                
                try:
                    run_command(cmd)
                    success_count += 1
                except subprocess.CalledProcessError as e:
                    failed_count += 1
                    st.error(f"❌ {filename} 处理失败: \n{e.stderr}")
                    
                progress_bar.progress((i + 1) / len(queued_pdfs))
                
            status_text.success(f"🎉 目录批量处理完成！成功 {success_count} 个，失败 {failed_count} 个，跳过 {skipped_count} 个。请直接去本机的 `output` 文件夹提取你的文件。")
            mark_job("本地目录批量处理完成", len(valid_pdfs), success_count, failed_count, time.time() - started_at)

# ==========================================
# 标签页 3：纯图片 OCR (保留原有)
# ==========================================
with tab_img:
    st.markdown("> **💡 提示：** 上传截图或照片，直接提取其中的中英文字符。")
    uploaded_images = st.file_uploader(" ", type=["png", "jpg", "jpeg", "webp"], accept_multiple_files=True, key="img_uploader")
    if uploaded_images:
        m1, m2 = st.columns(2)
        m1.metric("图片数量", len(uploaded_images))
        m2.metric("图片总大小", file_size_label(sum(img.size for img in uploaded_images)))
        if st.button("🔍 开始提取图片文字", type="primary", use_container_width=True):
            img_results = {}
            progress_bar = st.progress(0)
            status_text = st.empty()
            started_at = time.time()
            with st.spinner("正在全力识别中..."):
                for i, img_file in enumerate(uploaded_images):
                    status_text.text(f"⏳ 正在识别 [{i+1}/{len(uploaded_images)}]: {img_file.name} ...")
                    img_bytes = img_file.getvalue()
                    image = Image.open(io.BytesIO(img_bytes))
                    extracted_text = pytesseract.image_to_string(image, lang="chi_sim+eng")
                    img_results[img_file.name] = {"text": extracted_text, "image": img_bytes}
                    progress_bar.progress((i + 1) / len(uploaded_images))
            st.session_state['img_ocr_results'] = img_results
            mark_job("图片文字提取完成", len(uploaded_images), len(img_results), 0, time.time() - started_at)
            st.success("✅ 提取完成！")

    if st.session_state['img_ocr_results']:
        st.divider()
        for filename, data in st.session_state['img_ocr_results'].items():
            st.markdown(f"### 📄 {filename}")
            col_img, col_text = st.columns([1, 2])
            with col_img: st.image(data["image"], caption="原始图片", use_container_width=True)
            with col_text:
                if data["text"].strip():
                    st.text_area("✨ 识别结果：", value=data["text"], height=250, key=f"text_{filename}")
                    st.download_button("📥 导出为 txt", data["text"].encode('utf-8'), f"{filename.split('.')[0]}.txt", "text/plain", key=f"dl_txt_{filename}")
                else: st.warning("未能识别到文字。")
            st.markdown("---")

# ==========================================
# 标签页 4：图片合成 PDF (带 OCR)
# ==========================================
with tab_img2pdf:
    st.markdown("> **💡 提示：** 将多张图片合成一个 PDF 文件，可选开启 OCR 使 PDF 中的文字可搜索。")
    uploaded_imgs = st.file_uploader(" ", type=["png", "jpg", "jpeg", "bmp", "webp"], accept_multiple_files=True, key="img2pdf_uploader")
    
    col1, col2 = st.columns(2)
    with col1:
        use_ocr = st.checkbox("🔍 开启 OCR (耗时更长，但 PDF 可搜索文字)", value=False, key="img2pdf_ocr")
    with col2:
        output_name = st.text_input("💾 输出文件名", value="images_merged.pdf", key="img2pdf_name")
        
    if uploaded_imgs:
        m1, m2, m3 = st.columns(3)
        m1.metric("图片数量", len(uploaded_imgs))
        m2.metric("总大小", file_size_label(sum(img.size for img in uploaded_imgs)))
        m3.metric("OCR", "开启" if use_ocr else "关闭")
        if st.button("🚀 开始合成 PDF", type="primary", use_container_width=True, key="img2pdf_btn"):
            if not output_name.lower().endswith('.pdf'):
                output_name += ".pdf"
            output_path = os.path.join(WORK_DIR, output_name)
            started_at = time.time()
            
            with st.spinner("正在处理图片..."):
                try:
                    if use_ocr:
                        from PyPDF2 import PdfMerger
                        merger = PdfMerger()
                        temp_files = []
                        progress_bar = st.progress(0)
                        for i, img_file in enumerate(uploaded_imgs):
                            img = Image.open(img_file)
                            pdf_bytes = pytesseract.image_to_pdf_or_hocr(img, extension='pdf', lang='chi_sim+eng')
                            tmp_path = os.path.join(WORK_DIR, f"tmp_ocr_{i}.pdf")
                            with open(tmp_path, "wb") as f:
                                f.write(pdf_bytes)
                            merger.append(tmp_path)
                            temp_files.append(tmp_path)
                            progress_bar.progress((i + 1) / len(uploaded_imgs))
                        merger.write(output_path)
                        merger.close()
                        for f in temp_files:
                            os.remove(f)
                    else:
                        img_list = []
                        first_img = None
                        progress_bar = st.progress(0)
                        for i, img_file in enumerate(uploaded_imgs):
                            img = Image.open(img_file)
                            if img.mode != 'RGB':
                                img = img.convert('RGB')
                            if i == 0:
                                first_img = img
                            else:
                                img_list.append(img)
                            progress_bar.progress((i + 1) / len(uploaded_imgs))
                        if first_img:
                            first_img.save(output_path, "PDF", resolution=100.0, save_all=True, append_images=img_list)
                            
                    st.success("✅ 图片合成 PDF 成功！")
                    mark_job("图片合成 PDF 完成", len(uploaded_imgs), len(uploaded_imgs), 0, time.time() - started_at)
                    with open(output_path, "rb") as f:
                        st.download_button("⬇️ 下载生成的 PDF", f.read(), output_name, "application/pdf", type="primary", use_container_width=True, key="img2pdf_dl")
                except Exception as e:
                    mark_job("图片合成 PDF 失败", len(uploaded_imgs), 0, len(uploaded_imgs), time.time() - started_at)
                    st.error(f"❌ 处理出错: {e}")

# ==========================================
# 标签页 5：文档合并 (PDF/PPT)
# ==========================================
with tab_merge:
    st.markdown("> **💡 提示：** 将多个 PDF 或 PPT 文件合并为一个 PDF 文件。(注: PPT 转换仅在 Windows 本地运行并安装 Office 时生效)")
    uploaded_docs = st.file_uploader(" ", type=["pdf", "ppt", "pptx"], accept_multiple_files=True, key="merge_uploader")
    
    col1, col2 = st.columns(2)
    with col1:
        doc_use_ocr = st.checkbox("🔍 对合并后的文件进行全面 OCR 改造", value=False, key="merge_ocr")
    with col2:
        merge_output_name = st.text_input("💾 合并后文件名", value="merged_document.pdf", key="merge_name")
        
    if uploaded_docs:
        pdf_count = sum(f.name.lower().endswith(".pdf") for f in uploaded_docs)
        ppt_count = sum(f.name.lower().endswith((".ppt", ".pptx")) for f in uploaded_docs)
        m1, m2, m3 = st.columns(3)
        m1.metric("PDF", pdf_count)
        m2.metric("PPT/PPTX", ppt_count)
        m3.metric("OCR", "开启" if doc_use_ocr else "关闭")
        if st.button("🚀 开始合并文档", type="primary", use_container_width=True, key="merge_btn"):
            if not merge_output_name.lower().endswith('.pdf'):
                merge_output_name += ".pdf"
            output_path = os.path.join(WORK_DIR, merge_output_name)
            started_at = time.time()
            
            with st.spinner("正在合并文档..."):
                try:
                    from PyPDF2 import PdfMerger
                    merger = PdfMerger()
                    temp_files = []
                    ppt_app = None
                    appended_count = 0
                    skipped_count = 0
                    progress_bar = st.progress(0)
                    
                    # 检查是否包含 PPT
                    has_ppt = any(f.name.lower().endswith(('.ppt', '.pptx')) for f in uploaded_docs)
                    if has_ppt:
                        if sys.platform == 'win32':
                            try:
                                import comtypes.client
                                import pythoncom
                                pythoncom.CoInitialize()
                                ppt_app = comtypes.client.CreateObject("PowerPoint.Application")
                                ppt_app.Visible = 1
                            except Exception as e:
                                st.error(f"无法启动 PowerPoint，请确保是在 Windows 环境并安装了 Office。\n错误: {e}")
                                st.stop()
                        else:
                            st.warning("⚠️ 检测到当前可能为 Docker/Linux 环境。PPT 转换需要 Windows COM 支持。将尝试跳过 PPT 文件。")
                            
                    for i, doc_file in enumerate(uploaded_docs):
                        ext = os.path.splitext(doc_file.name)[1].lower()
                        current_path = os.path.join(WORK_DIR, f"upload_{i}{ext}")
                        with open(current_path, "wb") as f:
                            f.write(doc_file.getbuffer())
                        temp_files.append(current_path)
                        
                        if ext in ('.ppt', '.pptx'):
                            if ppt_app:
                                tmp_pdf = os.path.join(WORK_DIR, f"conv_{i}.pdf")
                                temp_files.append(tmp_pdf)
                                abs_input = os.path.abspath(current_path)
                                abs_output = os.path.abspath(tmp_pdf)
                                deck = ppt_app.Presentations.Open(abs_input, True, False, False)
                                try:
                                    deck.SaveAs(abs_output, 32)
                                finally:
                                    deck.Close()
                                merger.append(tmp_pdf)
                                appended_count += 1
                            else:
                                skipped_count += 1
                                st.error(f"跳过文件 {doc_file.name}: 不支持的 PPT 转换环境")
                        else:
                            merger.append(current_path)
                            appended_count += 1
                            
                        progress_bar.progress((i + 1) / len(uploaded_docs))

                    if appended_count == 0:
                        merger.close()
                        st.error("没有可合并的 PDF 文件。Docker/Linux 环境暂不支持 PPT 转 PDF，请上传 PDF 或在 Windows 本地环境运行。")
                        mark_job("文档合并失败", len(uploaded_docs), 0, len(uploaded_docs), time.time() - started_at)
                        st.stop()
                        
                    # 写入合并结果
                    pre_ocr_output = os.path.join(WORK_DIR, "pre_ocr_merged.pdf")
                    temp_files.append(pre_ocr_output)
                    merger.write(pre_ocr_output)
                    merger.close()
                    
                    if ppt_app:
                        try:
                            ppt_app.Quit()
                            import pythoncom
                            pythoncom.CoUninitialize()
                        except:
                            pass
                        
                    # 决定最终文件
                    final_pdf_path = pre_ocr_output
                    if doc_use_ocr:
                        st.info("🔄 正在对合并后的 PDF 进行 OCR 改造 (基于 ocrmypdf)...")
                        final_pdf_path = output_path
                        cmd = ["ocrmypdf", "-l", "chi_sim+eng", "--force-ocr", pre_ocr_output, final_pdf_path]
                        run_command(cmd)
                    else:
                        shutil.copy(pre_ocr_output, output_path)
                        final_pdf_path = output_path
                        
                    # 清理临时文件
                    for f in temp_files:
                        try:
                            if os.path.exists(f): os.remove(f)
                        except: pass
                        
                    st.success("✅ 文档合并完成！")
                    mark_job("文档合并完成", len(uploaded_docs), appended_count, skipped_count, time.time() - started_at)
                    with open(final_pdf_path, "rb") as f:
                        st.download_button("⬇️ 下载合并后的 PDF", f.read(), merge_output_name, "application/pdf", type="primary", use_container_width=True, key="merge_dl")
                except Exception as e:
                    mark_job("文档合并失败", len(uploaded_docs), 0, len(uploaded_docs), time.time() - started_at)
                    st.error(f"❌ 处理出错: {e}")
