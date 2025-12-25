import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinterdnd2 import DND_FILES, TkinterDnD
from PIL import Image, ImageTk
import os
import ctypes
from send2trash import send2trash
import threading 
import pytesseract 
from PyPDF2 import PdfMerger, PdfReader, PdfWriter
import tempfile

try:
    import comtypes.client as comtypes_client
    import pythoncom
except ImportError:
    comtypes_client = None
    pythoncom = None

# 尝试导入 PyMuPDF，用于 PDF 转图片
try:
    import fitz 
except ImportError:
    fitz = None

# ================= 配置区域 =================
TESSERACT_CMD = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
OCR_BASE_ZOOM = 2.0
# 超过该像素数会自动降采样以减少卡顿与内存占用（None 表示不限制）
OCR_MAX_PIXELS = 8_000_000
# ===========================================

class PDFConverterApp(TkinterDnD.Tk):
    def __init__(self):
        super().__init__()

        self.title("全能 PDF 工具箱 (OCR | 文档合并 | 双层PDF转换)")
        self.geometry("1000x800")

        self.img_output_dir = None
        self.doc_output_dir = None
        
        # Tesseract 设置
        if os.path.exists(TESSERACT_CMD):
            pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD

        # 检查依赖
        if fitz is None:
            messagebox.showwarning("缺少依赖", "检测到未安装 'pymupdf' 库。\n部分 OCR 功能（PDF转双层PDF）将无法使用。\n\n请运行: pip install pymupdf")

        # --- 使用 Notebook 实现多标签页 ---
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Tab 1: 图片转 PDF
        self.tab_img = tk.Frame(self.notebook)
        self.notebook.add(self.tab_img, text="  图片 -> PDF (OCR)  ")
        self.init_image_tab()

        # Tab 2: 文档合并
        self.tab_doc = tk.Frame(self.notebook)
        self.notebook.add(self.tab_doc, text="  文档合并 (PDF/PPT)  ")
        self.init_doc_tab()

        # Tab 3: PDF OCR (新功能)
        self.tab_ocr = tk.Frame(self.notebook)
        self.notebook.add(self.tab_ocr, text="  PDF 双层转换 (OCR)  ")
        self.init_ocr_tab()

    # =========================================================================
    #                               通用辅助函数
    # =========================================================================
    def pdf_to_searchable_pdf(self, input_path, progress_callback=None):
        """
        核心功能：将 PDF 转换为双层 PDF (Image + Text)
        依赖: fitz (PyMuPDF), pytesseract
        """
        if fitz is None:
            raise ImportError("请安装 pymupdf 库以使用此功能")

        doc = fitz.open(input_path)
        total_pages = len(doc)
        
        merger = PdfMerger()
        temp_files = []

        try:
            for i in range(total_pages):
                page = doc.load_page(i)
                # 渲染为高分辨率图片，超出上限则动态降采样以减少卡顿与内存占用
                zoom = OCR_BASE_ZOOM
                if OCR_MAX_PIXELS:
                    rect = page.rect
                    base_pixels = rect.width * rect.height
                    if base_pixels > 0:
                        target_zoom = (OCR_MAX_PIXELS / base_pixels) ** 0.5
                        if zoom * zoom * base_pixels > OCR_MAX_PIXELS:
                            zoom = min(zoom, target_zoom)
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
                
                # 将 fitz 的 pixmap 转换为 PIL Image
                mode = "RGBA" if pix.alpha else "RGB"
                img = Image.frombytes(mode, [pix.width, pix.height], pix.samples)
                if mode == "RGBA":
                    img = img.convert("RGB")
                img = self._downscale_image_for_ocr(img)

                # 调用 Tesseract 生成单页 PDF
                pdf_bytes = pytesseract.image_to_pdf_or_hocr(img, extension='pdf', lang='chi_sim+eng')
                
                # 保存临时文件
                with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_file:
                    tmp_name = tmp_file.name
                    tmp_file.write(pdf_bytes)
                temp_files.append(tmp_name)
                
                merger.append(tmp_name)

                if progress_callback:
                    progress_callback((i + 1) / total_pages * 100)
            
            # 返回合并器和临时文件列表（以便外部决定何时写入和删除）
            return merger, temp_files

        except Exception as e:
            # 出错清理
            for f in temp_files:
                if os.path.exists(f): os.remove(f)
            raise e
        finally:
            doc.close()

    # =========================================================================
    #                               TAB 1: 图片转 PDF 逻辑
    # =========================================================================
    def init_image_tab(self):
        self.img_paths = []
        self.current_preview_image = None
        self.img_drag_start = None

        frame_top = tk.Frame(self.tab_img)
        frame_top.pack(fill=tk.X, padx=10, pady=5)
        tk.Label(frame_top, text="将图片合并为 PDF，可选 OCR 使其可搜索", font=("Arial", 10)).pack(side=tk.LEFT)

        paned = tk.PanedWindow(self.tab_img, orient=tk.HORIZONTAL, sashrelief=tk.RAISED, sashwidth=4)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        frame_left = tk.Frame(paned)
        paned.add(frame_left, minsize=350)

        scrollbar = tk.Scrollbar(frame_left)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.listbox_img = tk.Listbox(frame_left, selectmode=tk.SINGLE, yscrollcommand=scrollbar.set, bg="#f0f0f0", font=("Consolas", 9))
        self.listbox_img.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.listbox_img.yview)

        self.listbox_img.bind('<<ListboxSelect>>', self.show_img_preview)
        self.listbox_img.drop_target_register(DND_FILES)
        self.listbox_img.dnd_bind('<<Drop>>', self.drop_img_files)
        self.listbox_img.bind('<Button-1>', self.on_img_drag_start)
        self.listbox_img.bind('<B1-Motion>', self.on_img_drag_motion)

        frame_tools = tk.Frame(frame_left)
        frame_tools.pack(fill=tk.X, pady=5)
        tk.Button(frame_tools, text="按名称排序", command=lambda: self.sort_imgs('name')).pack(side=tk.LEFT, padx=2, fill=tk.X, expand=True)
        tk.Button(frame_tools, text="按修改时间", command=lambda: self.sort_imgs('mtime')).pack(side=tk.LEFT, padx=2, fill=tk.X, expand=True)

        self.frame_img_right = tk.Frame(paned, bg="#dddddd", relief=tk.SUNKEN, bd=1)
        paned.add(self.frame_img_right, minsize=200)
        tk.Label(self.frame_img_right, text="[ 图片预览 ]", bg="#dddddd").pack(pady=5)
        self.lbl_img_preview = tk.Label(self.frame_img_right, bg="#dddddd", text="请选择左侧图片")
        self.lbl_img_preview.pack(fill=tk.BOTH, expand=True)
        self.frame_img_right.bind('<Configure>', self.on_img_preview_resize)

        frame_ctrl = tk.Frame(self.tab_img)
        frame_ctrl.pack(fill=tk.X, padx=20, pady=10)

        self.progress_var_img = tk.DoubleVar()
        ttk.Progressbar(frame_ctrl, variable=self.progress_var_img, maximum=100).pack(fill=tk.X, pady=(0, 10))

        frame_btns = tk.Frame(frame_ctrl)
        frame_btns.pack(fill=tk.X)

        tk.Button(frame_btns, text="添加图片", command=self.add_imgs).pack(side=tk.LEFT, padx=5)
        tk.Button(frame_btns, text="清空", command=lambda: [self.img_paths.clear(), self.refresh_img_listbox()]).pack(side=tk.LEFT, padx=5)

        frame_opts = tk.Frame(frame_btns)
        frame_opts.pack(side=tk.RIGHT)

        self.use_ocr = tk.BooleanVar()
        tk.Checkbutton(frame_opts, text="开启 OCR", variable=self.use_ocr, fg="blue").pack(anchor=tk.E)

        frame_name = tk.Frame(frame_opts)
        frame_name.pack(anchor=tk.E)
        tk.Label(frame_name, text="文件名:").pack(side=tk.LEFT)
        self.entry_name_img = tk.Entry(frame_name, width=15)
        self.entry_name_img.insert(0, "ocr_output")
        self.entry_name_img.pack(side=tk.LEFT)
        tk.Label(frame_name, text=".pdf").pack(side=tk.LEFT)

        self.save_orig_img = tk.BooleanVar()
        tk.Checkbutton(frame_opts, text="存至原路径", variable=self.save_orig_img).pack(anchor=tk.E)
        
        self.del_orig_img = tk.BooleanVar()
        tk.Checkbutton(frame_opts, text="移入回收站", variable=self.del_orig_img, fg="orange").pack(anchor=tk.E)

        self.btn_convert_img = tk.Button(frame_opts, text="开始转换", command=self.start_img_thread, bg="#4CAF50", fg="white")
        self.btn_convert_img.pack(fill=tk.X, pady=5)

        self.lbl_status_img = tk.Label(self.tab_img, text="就绪", fg="gray")
        self.lbl_status_img.pack(side=tk.BOTTOM, pady=5)

    # =========================================================================
    #                               TAB 2: 文档合并逻辑
    # =========================================================================
    def init_doc_tab(self):
        self.doc_paths = []
        self.doc_drag_start = None

        frame_top = tk.Frame(self.tab_doc)
        frame_top.pack(fill=tk.X, padx=10, pady=5)
        tk.Label(frame_top, text="合并 PDF/PPT/PPTX -> PDF", font=("Arial", 10, "bold")).pack(side=tk.LEFT)

        frame_list = tk.Frame(self.tab_doc)
        frame_list.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        scrollbar = tk.Scrollbar(frame_list)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.listbox_doc = tk.Listbox(frame_list, selectmode=tk.SINGLE, yscrollcommand=scrollbar.set, bg="#f0f0f0", font=("Consolas", 9))
        self.listbox_doc.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.listbox_doc.yview)

        self.listbox_doc.drop_target_register(DND_FILES)
        self.listbox_doc.dnd_bind('<<Drop>>', self.drop_doc_files)
        self.listbox_doc.bind('<Button-1>', self.on_doc_drag_start)
        self.listbox_doc.bind('<B1-Motion>', self.on_doc_drag_motion)

        frame_tools = tk.Frame(self.tab_doc)
        frame_tools.pack(fill=tk.X, padx=10, pady=5)
        tk.Button(frame_tools, text="▲ 上移", command=lambda: self.move_doc(-1)).pack(side=tk.LEFT, padx=2)
        tk.Button(frame_tools, text="▼ 下移", command=lambda: self.move_doc(1)).pack(side=tk.LEFT, padx=2)
        tk.Button(frame_tools, text="按名称排序", command=lambda: self.sort_docs('name')).pack(side=tk.LEFT, padx=10)

        frame_ctrl = tk.Frame(self.tab_doc)
        frame_ctrl.pack(fill=tk.X, padx=20, pady=10)

        self.progress_var_doc = tk.DoubleVar()
        ttk.Progressbar(frame_ctrl, variable=self.progress_var_doc, maximum=100).pack(fill=tk.X, pady=(0, 10))

        frame_btns = tk.Frame(frame_ctrl)
        frame_btns.pack(fill=tk.X)

        tk.Button(frame_btns, text="添加文件", command=self.add_docs, width=10).pack(side=tk.LEFT, padx=5)
        tk.Button(frame_btns, text="清空列表", command=lambda: [self.doc_paths.clear(), self.refresh_doc_listbox()], width=10).pack(side=tk.LEFT, padx=5)

        frame_opts = tk.Frame(frame_btns)
        frame_opts.pack(side=tk.RIGHT)

        # OCR 选项 (新功能)
        self.doc_ocr_enabled = tk.BooleanVar()
        tk.Checkbutton(frame_opts, text="合并同时进行 OCR (转双层PDF)", variable=self.doc_ocr_enabled, fg="blue").pack(anchor=tk.E)

        self.doc_mode = tk.StringVar(value="merge")
        frame_mode = tk.Frame(frame_opts)
        frame_mode.pack(anchor=tk.E)
        tk.Radiobutton(frame_mode, text="合并为一", variable=self.doc_mode, value="merge").pack(side=tk.LEFT)
        tk.Radiobutton(frame_mode, text="分别转换", variable=self.doc_mode, value="separate").pack(side=tk.LEFT)

        frame_name = tk.Frame(frame_opts)
        frame_name.pack(anchor=tk.E, pady=5)
        tk.Label(frame_name, text="文件名:").pack(side=tk.LEFT)
        self.entry_name_doc = tk.Entry(frame_name, width=15)
        self.entry_name_doc.insert(0, "merged_doc")
        self.entry_name_doc.pack(side=tk.LEFT)
        tk.Label(frame_name, text=".pdf").pack(side=tk.LEFT)

        self.save_orig_doc = tk.BooleanVar()
        tk.Checkbutton(frame_opts, text="存至原路径", variable=self.save_orig_doc).pack(anchor=tk.E)
        
        self.del_orig_doc = tk.BooleanVar()
        tk.Checkbutton(frame_opts, text="移入回收站", variable=self.del_orig_doc, fg="orange").pack(anchor=tk.E)

        self.btn_convert_doc = tk.Button(frame_opts, text="开始处理", command=self.start_doc_thread, bg="#4CAF50", fg="white", font=("Arial", 10, "bold"))
        self.btn_convert_doc.pack(fill=tk.X, pady=5)

        self.lbl_status_doc = tk.Label(self.tab_doc, text="就绪", fg="gray")
        self.lbl_status_doc.pack(side=tk.BOTTOM, pady=5)

    # =========================================================================
    #                               TAB 3: PDF 双层转换 (新功能)
    # =========================================================================
    def init_ocr_tab(self):
        self.ocr_paths = []
        
        frame_top = tk.Frame(self.tab_ocr)
        frame_top.pack(fill=tk.X, padx=10, pady=5)
        tk.Label(frame_top, text="PDF (扫描件) -> 双层 PDF (可搜索)", font=("Arial", 10, "bold")).pack(side=tk.LEFT)
        tk.Label(frame_top, text="原理: PDF->图片->OCR->PDF", fg="gray").pack(side=tk.LEFT, padx=10)

        frame_list = tk.Frame(self.tab_ocr)
        frame_list.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        scrollbar = tk.Scrollbar(frame_list)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.listbox_ocr = tk.Listbox(frame_list, selectmode=tk.SINGLE, yscrollcommand=scrollbar.set, bg="#f0f0f0", font=("Consolas", 9))
        self.listbox_ocr.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.listbox_ocr.yview)

        self.listbox_ocr.drop_target_register(DND_FILES)
        self.listbox_ocr.dnd_bind('<<Drop>>', self.drop_ocr_files)

        # 底部
        frame_ctrl = tk.Frame(self.tab_ocr)
        frame_ctrl.pack(fill=tk.X, padx=20, pady=10)

        self.progress_var_ocr = tk.DoubleVar()
        ttk.Progressbar(frame_ctrl, variable=self.progress_var_ocr, maximum=100).pack(fill=tk.X, pady=(0, 10))

        frame_btns = tk.Frame(frame_ctrl)
        frame_btns.pack(fill=tk.X)

        tk.Button(frame_btns, text="添加 PDF", command=self.add_ocr_files).pack(side=tk.LEFT, padx=5)
        tk.Button(frame_btns, text="清空列表", command=lambda: [self.ocr_paths.clear(), self.refresh_ocr_listbox()]).pack(side=tk.LEFT, padx=5)

        frame_opts = tk.Frame(frame_btns)
        frame_opts.pack(side=tk.RIGHT)
        
        self.ocr_del_orig = tk.BooleanVar()
        tk.Checkbutton(frame_opts, text="转换后移入回收站", variable=self.ocr_del_orig, fg="orange").pack(anchor=tk.E)

        self.btn_convert_ocr = tk.Button(frame_opts, text="开始双层转换", command=self.start_ocr_thread, bg="#2196F3", fg="white", font=("Arial", 10, "bold"))
        self.btn_convert_ocr.pack(fill=tk.X, pady=5)

        self.lbl_status_ocr = tk.Label(self.tab_ocr, text="就绪", fg="gray")
        self.lbl_status_ocr.pack(side=tk.BOTTOM, pady=5)

    # =========================================================================
    #                            TAB 3 逻辑
    # =========================================================================
    def drop_ocr_files(self, e):
        files = self.tk.splitlist(e.data)
        for f in files:
            if f.lower().endswith('.pdf'): self.ocr_paths.append(f)
        self.refresh_ocr_listbox()

    def add_ocr_files(self):
        fs = filedialog.askopenfilenames(filetypes=[("PDF", "*.pdf")])
        if fs: self.ocr_paths.extend(fs); self.refresh_ocr_listbox()

    def refresh_ocr_listbox(self):
        self.listbox_ocr.delete(0, tk.END)
        for p in self.ocr_paths: self.listbox_ocr.insert(tk.END, p)

    def start_ocr_thread(self):
        if not self.ocr_paths: return messagebox.showwarning("提示", "请添加 PDF 文件")
        if fitz is None: return messagebox.showerror("错误", "请先安装 pymupdf 库")
        self.btn_convert_ocr.config(state=tk.DISABLED)
        self.progress_var_ocr.set(0)
        threading.Thread(target=self.run_ocr_conversion, daemon=True).start()

    def run_ocr_conversion(self):
        try:
            total_files = len(self.ocr_paths)

            for idx, path in enumerate(self.ocr_paths):
                self.after(0, lambda: self.lbl_status_ocr.config(text=f"正在处理 ({idx+1}/{total_files}): {os.path.basename(path)}"))
                
                # 定义输出路径 (文件名_ocr.pdf)
                dir_path = os.path.dirname(path)
                name, ext = os.path.splitext(os.path.basename(path))
                output_path = os.path.join(dir_path, f"{name}_ocr.pdf")
                if os.path.exists(output_path) and not self._confirm_overwrite(output_path):
                    self.after(0, lambda: self.lbl_status_ocr.config(text=f"已跳过（已存在）: {os.path.basename(output_path)}"))
                    continue

                # 定义单文件进度回调
                def on_page_progress(percent):
                    # 综合进度：前置文件进度 + 当前文件进度 * 权重
                    base = idx / total_files * 100
                    current = percent * (1 / total_files)
                    self.after(0, lambda: self.progress_var_ocr.set(base + current))

                # 调用核心转换
                merger, temps = self.pdf_to_searchable_pdf(path, on_page_progress)
                merger.write(output_path)
                merger.close()

                # 清理
                for t in temps:
                    try: os.remove(t)
                    except: pass
                
                # 回收站
                if self.ocr_del_orig.get():
                    send2trash(path)

            self.after(0, lambda: messagebox.showinfo("成功", "所有文件已完成双层 PDF 转换！"))
            if self.ocr_del_orig.get():
                self.after(0, lambda: [self.ocr_paths.clear(), self.refresh_ocr_listbox()])

        except Exception as e:
            self.after(0, lambda: messagebox.showerror("错误", str(e)))
        finally:
            self.after(0, lambda: self.btn_convert_ocr.config(state=tk.NORMAL))
            self.after(0, lambda: self.lbl_status_ocr.config(text="就绪"))


    # =========================================================================
    #                            TAB 1 逻辑 (Image to PDF)
    # =========================================================================
    def start_img_thread(self):
        if not self.img_paths: return messagebox.showwarning("提示", "请添加图片")
        if self.del_orig_img.get() and not messagebox.askyesno("警告", "确认移入回收站？"): return
        if self.save_orig_img.get():
            self.img_output_dir = os.path.dirname(self.img_paths[0])
        else:
            output_dir = filedialog.askdirectory(initialdir=os.path.dirname(self.img_paths[0]))
            if not output_dir:
                return
            self.img_output_dir = output_dir

        self.btn_convert_img.config(state=tk.DISABLED)
        self.progress_var_img.set(0)
        threading.Thread(target=self.run_img_conversion, daemon=True).start()

    def run_img_conversion(self):
        opened_images = []
        try:
            fname = self.entry_name_img.get().strip() or "ocr_output"
            if not fname.lower().endswith(".pdf"): fname += ".pdf"
            save_path = os.path.join(self.img_output_dir, fname)

            if os.path.exists(save_path) and not self._confirm_overwrite(save_path):
                self.update_img_status("已取消：输出文件已存在")
                return
            
            total = len(self.img_paths)
            if self.use_ocr.get():
                merger = PdfMerger()
                temp_pdfs = []
                for i, p in enumerate(self.img_paths):
                    self.update_img_status(f"OCR 识别中 {i+1}/{total}...")
                    with Image.open(p) as img:
                        img = img.convert("RGB") if img.mode != "RGB" else img.copy()
                    img = self._downscale_image_for_ocr(img)
                    pdf_bytes = pytesseract.image_to_pdf_or_hocr(img, extension='pdf', lang='chi_sim+eng')
                    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp_file:
                        tmp = tmp_file.name
                        tmp_file.write(pdf_bytes)
                    temp_pdfs.append(tmp)
                    merger.append(tmp)
                    self.update_img_progress((i+1)/total*100)
                merger.write(save_path)
                merger.close()
                for t in temp_pdfs: 
                    try: os.remove(t)
                    except: pass
            else:
                img_list = []
                first = None
                for i, p in enumerate(self.img_paths):
                    self.update_img_status(f"处理图片 {i+1}/{total}...")
                    img = Image.open(p)
                    opened_images.append(img)
                    if img.mode != 'RGB': img = img.convert('RGB')
                    if i == 0: first = img
                    else: img_list.append(img)
                    self.update_img_progress((i+1)/total*100)
                if first: first.save(save_path, "PDF", resolution=100.0, save_all=True, append_images=img_list)
                for img in opened_images: img.close()
            
            if self.del_orig_img.get():
                for p in self.img_paths: send2trash(p)
                self.after(0, lambda: [self.img_paths.clear(), self.refresh_img_listbox()])

            self.update_img_status(f"完成: {save_path}")
            self.after(0, lambda: messagebox.showinfo("成功", f"文件已保存至:\n{save_path}"))

        except Exception as e:
            for img in opened_images: 
                try: img.close() 
                except: pass
            self.after(0, lambda: messagebox.showerror("错误", str(e)))
        finally:
            self.after(0, lambda: self.btn_convert_img.config(state=tk.NORMAL))

    # =========================================================================
    #                            TAB 2 逻辑 (Docs to PDF)
    # =========================================================================
    def start_doc_thread(self):
        if not self.doc_paths: return messagebox.showwarning("提示", "请先添加文件")
        if self.doc_ocr_enabled.get() and fitz is None:
            return messagebox.showerror("错误", "开启文档 OCR 需要安装 pymupdf")
        if self._contains_ppt() and not self._ppt_supported():
            return messagebox.showerror("错误", "检测到 PPT 文件，但当前环境不支持 PowerPoint 转换")
        if self.del_orig_doc.get() and not messagebox.askyesno("警告", "确认移入回收站？"): return

        if self.save_orig_doc.get():
            self.doc_output_dir = os.path.dirname(self.doc_paths[0])
        else:
            output_dir = filedialog.askdirectory(initialdir=os.path.dirname(self.doc_paths[0]))
            if not output_dir:
                return
            self.doc_output_dir = output_dir

        self.btn_convert_doc.config(state=tk.DISABLED)
        self.progress_var_doc.set(0)
        threading.Thread(target=self.run_doc_process, daemon=True).start()

    def ppt_to_pdf(self, input_path, output_path):
        if not self._ppt_supported():
            raise RuntimeError("当前环境不支持 PPT 转换")
        powerpoint = comtypes_client.CreateObject("PowerPoint.Application")
        powerpoint.Visible = 1
        deck = powerpoint.Presentations.Open(input_path, WithWindow=False)
        try:
            deck.SaveAs(output_path, 32)
        finally:
            deck.Close()
            powerpoint.Quit()

    def run_doc_process(self):
        if self._ppt_supported():
            pythoncom.CoInitialize()
        temp_files_to_delete = []
        try:
            mode = self.doc_mode.get()
            ocr_enabled = self.doc_ocr_enabled.get()
            total = len(self.doc_paths)
            
            user_fname = self.entry_name_doc.get().strip() or "merged_doc"
            if not user_fname.lower().endswith(".pdf"): user_fname += ".pdf"
            
            merge_output_path = os.path.join(self.doc_output_dir, user_fname)

            if mode == 'merge' and os.path.exists(merge_output_path):
                if not self._confirm_overwrite(merge_output_path):
                    self.update_doc_status("已取消：输出文件已存在")
                    return

            merger = PdfMerger()
            
            for idx, path in enumerate(self.doc_paths):
                ext = os.path.splitext(path)[1].lower()
                self.update_doc_status(f"处理中 ({idx+1}/{total}): {os.path.basename(path)}")
                
                current_pdf_path = path 
                
                # 1. PPT -> PDF
                if ext in ('.ppt', '.pptx'):
                    temp_pdf_name = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf").name
                    temp_files_to_delete.append(temp_pdf_name)
                    self.ppt_to_pdf(path, temp_pdf_name)
                    current_pdf_path = temp_pdf_name

                # 2. 如果开启了 OCR，将当前的 PDF (不管是原有的还是PPT转来的) 转为双层 PDF
                if ocr_enabled:
                    self.update_doc_status(f"正在 OCR ({idx+1}/{total})...")
                    # 使用辅助函数转换，不传入进度条以免冲突，或可以传个假的
                    ocr_merger, ocr_temps = self.pdf_to_searchable_pdf(current_pdf_path)
                    temp_files_to_delete.extend(ocr_temps)
                    
                    # 保存这个临时的双层 PDF
                    temp_ocr_pdf = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf").name
                    temp_files_to_delete.append(temp_ocr_pdf)
                    ocr_merger.write(temp_ocr_pdf)
                    ocr_merger.close()
                    
                    current_pdf_path = temp_ocr_pdf

                # 3. 处理模式：合并或独立
                if mode == 'separate':
                    # 计算最终文件名
                    original_name = os.path.splitext(os.path.basename(path))[0]
                    final_name = os.path.join(self.doc_output_dir, original_name + ("_ocr.pdf" if ocr_enabled else ".pdf"))
                    
                    # 复制 current_pdf_path 到 final_name
                    # 简单点：读取写入
                    if os.path.abspath(current_pdf_path) == os.path.abspath(final_name):
                        self.update_doc_status("跳过复制：目标路径与源文件相同")
                    else:
                        if os.path.exists(final_name) and not self._confirm_overwrite(final_name):
                            self.update_doc_status(f"已跳过（已存在）: {os.path.basename(final_name)}")
                            continue
                        with open(current_pdf_path, 'rb') as fr:
                            with open(final_name, 'wb') as fw:
                                fw.write(fr.read())
                else:
                    merger.append(current_pdf_path)

                self.update_doc_progress((idx+1)/total * 100)

            success_msg = ""
            if mode == 'merge':
                self.update_doc_status("正在写入...")
                merger.write(merge_output_path)
                merger.close()
                success_msg = f"合并完成: {merge_output_path}"
            else:
                success_msg = "所有文件转换完成"

            if self.del_orig_doc.get():
                for p in self.doc_paths: send2trash(p)
                self.after(0, lambda: [self.doc_paths.clear(), self.refresh_doc_listbox()])

            self.update_doc_status("完成")
            self.after(0, lambda: messagebox.showinfo("成功", success_msg))

        except Exception as e:
            self.after(0, lambda: messagebox.showerror("错误", str(e)))
        finally:
            for f in temp_files_to_delete:
                if os.path.exists(f): 
                    try: os.remove(f)
                    except: pass
            try: merger.close()
            except: pass
            if self._ppt_supported():
                pythoncom.CoUninitialize()
            self.after(0, lambda: self.btn_convert_doc.config(state=tk.NORMAL))

    def _downscale_image_for_ocr(self, img):
        if not OCR_MAX_PIXELS:
            return img
        pixels = img.width * img.height
        if pixels <= OCR_MAX_PIXELS:
            return img
        scale = (OCR_MAX_PIXELS / pixels) ** 0.5
        new_size = (max(1, int(img.width * scale)), max(1, int(img.height * scale)))
        return img.resize(new_size, Image.Resampling.LANCZOS)

    def _confirm_overwrite(self, path):
        result = {"value": False}
        event = threading.Event()

        def _ask():
            result["value"] = messagebox.askyesno("文件已存在", f"文件已存在，是否覆盖？\n{path}")
            event.set()

        self.after(0, _ask)
        event.wait()
        return result["value"]

    def _ppt_supported(self):
        return comtypes_client is not None and pythoncom is not None

    def _contains_ppt(self):
        return any(os.path.splitext(p)[1].lower() in ('.ppt', '.pptx') for p in self.doc_paths)

    # ================= UI 辅助函数 (简化) =================
    def update_img_status(self, t): self.after(0, lambda: self.lbl_status_img.config(text=t))
    def update_img_progress(self, v): self.after(0, lambda: self.progress_var_img.set(v))
    def update_doc_status(self, t): self.after(0, lambda: self.lbl_status_doc.config(text=t))
    def update_doc_progress(self, v): self.after(0, lambda: self.progress_var_doc.set(v))

    def show_img_preview(self, e):
        sel = self.listbox_img.curselection()
        if not sel: return
        p = self.img_paths[sel[0]]
        if not os.path.exists(p): return
        self.after(10, lambda: self._load_preview(p))
    
    def _load_preview(self, path):
        try:
            w = self.frame_img_right.winfo_width() - 20
            h = self.frame_img_right.winfo_height() - 40
            if w < 10: w=300
            if h < 10: h=400
            with Image.open(path) as img:
                img.load()
                cp = img.copy()
            cp.thumbnail((w, h), Image.Resampling.LANCZOS)
            ph = ImageTk.PhotoImage(cp)
            self.lbl_img_preview.config(image=ph, text="")
            self.current_preview_image = ph
        except: pass

    def on_img_preview_resize(self, e):
        if hasattr(self, '_rz_job'): self.after_cancel(self._rz_job)
        self._rz_job = self.after(100, lambda: self.show_img_preview(None))

    def drop_img_files(self, e):
        files = self.tk.splitlist(e.data)
        for f in files:
            if f.lower().endswith(('.png','.jpg','.jpeg','.bmp')): self.img_paths.append(f)
        self.refresh_img_listbox()
    
    def add_imgs(self):
        fs = filedialog.askopenfilenames(filetypes=[("Images","*.jpg;*.png;*.bmp")])
        if fs: self.img_paths.extend(fs); self.refresh_img_listbox()

    def refresh_img_listbox(self):
        self.listbox_img.delete(0, tk.END)
        for p in self.img_paths: self.listbox_img.insert(tk.END, p)

    def sort_imgs(self, by):
        if by=='name': self.img_paths.sort(key=lambda x: os.path.basename(x).lower())
        else: self.img_paths.sort(key=lambda x: os.path.getmtime(x))
        self.refresh_img_listbox()

    def on_img_drag_start(self, e): self.img_drag_start = self.listbox_img.nearest(e.y)
    def on_img_drag_motion(self, e):
        if self.img_drag_start is None: return
        new = self.listbox_img.nearest(e.y)
        if new != self.img_drag_start:
            self.img_paths.insert(new, self.img_paths.pop(self.img_drag_start))
            self.refresh_img_listbox()
            self.listbox_img.selection_set(new)
            self.img_drag_start = new

    def on_doc_drag_start(self, e): self.doc_drag_start = self.listbox_doc.nearest(e.y)
    def on_doc_drag_motion(self, e):
        if self.doc_drag_start is None: return
        new = self.listbox_doc.nearest(e.y)
        if new != self.doc_drag_start:
            self.doc_paths.insert(new, self.doc_paths.pop(self.doc_drag_start))
            self.refresh_doc_listbox()
            self.listbox_doc.selection_set(new)
            self.doc_drag_start = new

    def move_doc(self, offset):
        sel = self.listbox_doc.curselection()
        if not sel: return
        idx = sel[0]
        new_idx = idx + offset
        if 0 <= new_idx < len(self.doc_paths):
            self.doc_paths[idx], self.doc_paths[new_idx] = self.doc_paths[new_idx], self.doc_paths[idx]
            self.refresh_doc_listbox()
            self.listbox_doc.selection_set(new_idx)
    
    def sort_docs(self, by):
        self.doc_paths.sort(key=lambda x: os.path.basename(x).lower())
        self.refresh_doc_listbox()
    
    def drop_doc_files(self, e):
        files = self.tk.splitlist(e.data)
        for f in files:
            if f.lower().endswith(('.pdf','.ppt','.pptx')): self.doc_paths.append(f)
        self.refresh_doc_listbox()

    def add_docs(self):
        fs = filedialog.askopenfilenames(filetypes=[("Docs", "*.pdf;*.ppt;*.pptx")])
        if fs: self.doc_paths.extend(fs); self.refresh_doc_listbox()

    def refresh_doc_listbox(self):
        self.listbox_doc.delete(0, tk.END)
        for p in self.doc_paths: self.listbox_doc.insert(tk.END, p)

if __name__ == "__main__":
    try: ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except: pass
    app = PDFConverterApp()
    app.mainloop()
