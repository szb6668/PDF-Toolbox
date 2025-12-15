🛠️ 全能 PDF 工具箱 (All-in-One PDF Converter)
这是一个基于 Python 的桌面端 GUI 工具，旨在提高办公效率。它集成了图片转 PDF、文档合并、PPT 转 PDF 以及 OCR 文字识别功能。
✨ 主要功能
1. 图片转 PDF (带 OCR)
   * 支持 JPG, PNG, BMP 等格式拖拽上传。
   * 支持调整图片顺序、预览图片。
   * OCR 支持：可将图片识别为双层 PDF（可搜索、可复制文字）。
2. 文档合并
   * 支持 PDF, PPT, PPTX 混合拖拽。
   * PPT 自动转换：自动调用本地 Office 将 PPT 转为 PDF 并合并。
   * 合并 OCR：在合并文档时，可选择强制进行 OCR 识别。
3. PDF 双层转换
   * 将扫描版 PDF (图片型) 转换为双层可搜索 PDF。
4. 贴心功能
   * 支持“处理后移入回收站”，防止桌面文件堆积。
   * 多线程处理，带进度条，界面不卡顿。
   * 支持直接保存到原路径或自定义文件名。
⚙️ 环境依赖 (Prerequisites)
在运行本工具前，请确保您的电脑已安装以下软件：
1. Python 3.8+
2. Tesseract-OCR (用于文字识别)
   * 下载地址: UB-Mannheim/tesseract/wiki
   * 注意: 安装时请勾选 Chinese (Simplified) 语言包。
   * 默认支持路径: C:\Program Files\Tesseract-OCR\tesseract.exe (如不同请修改源码)。
3. Microsoft PowerPoint (用于 PPT 转 PDF 功能)
   * 需要安装本地 Office 套件。
🚀 如何运行 (How to Run)
1. 克隆仓库或下载源码：
git clone [https://github.com/你的用户名/PDF-Toolbox.git](https://github.com/你的用户名/PDF-Toolbox.git)
cd PDF-Toolbox


2. 安装 Python 依赖库：
pip install -r requirements.txt


3. 运行工具：
python images_and_docs_to_pdf.py


📦 使用库 (Libraries Used)
   * tkinter / tkinterdnd2: 图形界面与拖拽支持
   * Pillow: 图片处理
   * pytesseract: OCR 引擎接口
   * PyPDF2 / pymupdf (fitz): PDF 处理
   * comtypes: 调用 Windows COM 接口 (PPT转换)
   * send2trash: 安全删除文件
📝 License
MIT License