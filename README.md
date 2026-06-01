# PDF OCR Tool

一个面向中文和英文文档的本地 OCR 工作台。项目基于 Flask、OCRmyPDF 和 Tesseract，默认通过 Docker 运行，适合在自己的电脑上处理扫描件、课件和图片，不需要把文件上传到第三方服务。

## 功能

- 为 PDF 批量添加可搜索的中英文文字层
- 处理网页上传的 PDF，也支持 `input/` 目录中的大文件批量队列
- 从 PNG、JPG、JPEG 和 WEBP 图片中提取文字
- 将多张图片合并为 PDF，可选 OCR
- 合并多个 PDF
- 在 Windows 本地环境中尝试将 PPT/PPTX 转换为 PDF 后合并
- 通过 Tailscale 从自己的其他设备远程访问本机服务

## 快速开始

### Windows 一键启动

1. 安装并启动 [Docker Desktop](https://www.docker.com/products/docker-desktop/)。
2. 双击运行 `run_ocr.bat`。
3. 浏览器会自动打开 [http://localhost:8502](http://localhost:8502)。

启动脚本会自动创建 `input/` 和 `output/` 目录、构建镜像并启动容器。之后可以把较大的 PDF 放入 `input/`，在网页的“本地批量”页面中处理，结果会保存到 `output/`。

### Docker 命令启动

```bash
docker build -t pdf-ocr-tool .
docker run --rm -p 8502:8501 \
  -v "$(pwd)/input:/app/input" \
  -v "$(pwd)/output:/app/output" \
  pdf-ocr-tool
```

打开 [http://localhost:8502](http://localhost:8502) 即可使用。

## OCR 模式

| 模式 | 适用场景 |
| --- | --- |
| 跳过已有文字层 | 推荐默认使用。保留已有文字，只处理扫描页。 |
| 覆盖已有文字层 | 原文字层错乱或搜索结果不准确时使用。 |
| 强制重做 OCR | 将所有页面重新识别，耗时更长。 |

压缩优化等级越高，生成文件通常越小，但处理时间也会增加。日常使用建议从等级 `1` 开始。

## 远程访问

项目可以配合 Tailscale 使用，让服务继续运行在自己的电脑上，同时从同一 tailnet 中的笔记本、手机或平板访问。详细步骤见 [TAILSCALE_SETUP.md](TAILSCALE_SETUP.md)。

## 项目结构

```text
.
├── web_app.py                       # Flask 后端与 API
├── templates/index.html             # Web 页面
├── static/                          # 样式、交互脚本与本地 GSAP 依赖
├── Dockerfile                       # OCR 运行环境
├── requirements.txt                 # Web 版本 Python 依赖
├── run_ocr.bat                      # Windows 一键启动脚本
├── TAILSCALE_SETUP.md               # 远程访问说明
├── app.py                           # 早期 Streamlit 版本，保留作参考
├── images_and_docs_to_pdf.py        # 早期 Windows 桌面版，保留兼容
└── requirements.desktop-legacy.txt  # 早期桌面版依赖
```

## 技术栈

- Flask + Gunicorn
- OCRmyPDF
- Tesseract OCR，包含 `chi_sim` 与 `eng` 语言包
- Pillow、pytesseract、PyPDF2
- Docker

## 早期桌面版

仓库保留了发布前已有的 `images_and_docs_to_pdf.py` 桌面脚本。需要在 Windows 本机运行该版本时，请安装 `requirements.desktop-legacy.txt` 中的依赖，并准备 Tesseract OCR 与 Microsoft PowerPoint。

## 注意事项

- OCR 默认使用简体中文和英文语言包：`chi_sim+eng`。
- 单次网页上传限制为 `500 MB`。
- Docker 容器运行在 Linux 环境中，无法调用 Windows PowerPoint COM，因此容器内会跳过 PPT/PPTX。PDF 合并不受影响。
- 输入文件、输出文件、缓存目录和虚拟环境已加入 `.gitignore`，不会提交到 Git 仓库。
