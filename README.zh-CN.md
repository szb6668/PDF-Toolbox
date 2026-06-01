# LocalOCR Studio

<p align="center">
  <strong>低成本、本地优先的 OCR 文档工作台：让扫描 PDF 可搜索，让日常文档处理更轻松。</strong>
</p>

<p align="center">
  <a href="README.md">English</a> |
  <a href="README.zh-CN.md">简体中文</a>
</p>

<p align="center">
  <img alt="License" src="https://img.shields.io/badge/license-MIT-0d806b">
  <img alt="Docker" src="https://img.shields.io/badge/deploy-Docker-2496ED?logo=docker&logoColor=white">
  <img alt="OCR languages" src="https://img.shields.io/badge/OCR-中文%20%2B%20English-0d806b">
  <img alt="Local first" src="https://img.shields.io/badge/privacy-local--first-162123">
</p>

LocalOCR Studio 可以把一台普通电脑变成本地 OCR 文档工作站。它提供简洁的浏览器界面，可以为扫描 PDF 添加可搜索文字层、从图片提取文字、把图片转换为 PDF，并完成常见的文档合并任务。

默认 Docker 镜像已经包含 OCRmyPDF、Tesseract、简体中文语言包 `chi_sim` 和英文语言包 `eng`。无需租用云服务器，无需购买 API，也无需把文档上传给第三方 OCR 服务。

## 为什么选择 LocalOCR Studio？

| 优势 | 说明 |
| --- | --- |
| 低成本本地部署 | 利用现有 Windows 电脑和 Docker Desktop 即可运行，不需要额外购买服务器或订阅服务。 |
| 文档留在本机 | 文件在自己的电脑上处理，不需要上传给第三方 OCR 平台。 |
| 实用 OCR 模式 | 可以跳过已有文字层、覆盖错误文字层，或为疑难扫描件强制重做 OCR。 |
| 中英混合识别 | 内置 Tesseract 简体中文与英文语言包，适合中文、英文和中英混排文档。 |
| 大文件队列 | 把较大的 PDF 放入 `input/`，网页发起处理后，从 `output/` 直接提取结果。 |

## 功能

- 为一个或多个 PDF 添加可搜索 OCR 文字层
- 支持网页上传和本地目录批量队列
- 从 PNG、JPG、JPEG 和 WEBP 图片中提取文字
- 将多张图片合并为 PDF，可选 OCR
- 合并多个 PDF
- 在 Windows 本地运行时，尝试通过 PowerPoint COM 转换 PPT/PPTX
- 通过 Tailscale 从自己的其他设备访问本机服务

## 快速开始

### Windows 一键启动

1. 安装并启动 [Docker Desktop](https://www.docker.com/products/docker-desktop/)。
2. 双击运行 `run_ocr.bat`。
3. 打开 [http://localhost:8502](http://localhost:8502)。

启动脚本会自动构建镜像、创建 `input/` 与 `output/`、启动容器，并打开浏览器。

### Docker Compose

```bash
docker compose up --build -d
```

然后打开 [http://localhost:8502](http://localhost:8502)。

### Docker Run

```bash
docker build -t localocr-studio .
docker run --rm -p 8502:8501 \
  -v "$(pwd)/input:/app/input" \
  -v "$(pwd)/output:/app/output" \
  localocr-studio
```

## OCR 模式

| 模式 | 适用场景 |
| --- | --- |
| 跳过已有文字层 | 推荐默认使用。保留已有文字，只处理扫描页。 |
| 覆盖已有文字层 | 原文字层错误或搜索效果不佳时使用。 |
| 强制重做 OCR | 将全部页面重新识别。耗时更长，但适合疑难文件。 |

压缩等级越高，生成文件通常越小，但处理时间也会增加。日常使用建议从等级 `1` 开始。

## 识别能力

默认镜像支持：

- 简体中文：`chi_sim`
- 英文：`eng`
- 中英混排：`chi_sim+eng`

识别效果会受到扫描分辨率、对比度、页面旋转、字体和原始图片质量影响。LocalOCR Studio 使用 OCRmyPDF 和 Tesseract，不依赖托管式 AI API，因此部署成本低，文件也可以留在本机。

## 大文件处理

较大的 PDF 建议使用本地队列：

1. 将 PDF 放入 `input/`。
2. 打开网页中的“本地批量”标签。
3. 开始处理。
4. 从 `output/` 提取可搜索 PDF。

这两个目录会映射到 Docker 容器，同时已经加入 Git 忽略规则。

## 远程访问

LocalOCR Studio 可以继续运行在家中或办公室电脑上，再通过同一 Tailscale 网络从自己的笔记本、手机或平板访问。详细步骤见 [TAILSCALE_SETUP.md](TAILSCALE_SETUP.md)。

## 项目结构

```text
.
├── web_app.py                       # Flask 后端与 API
├── templates/index.html             # 浏览器页面
├── static/                          # 样式、交互脚本与本地 GSAP
├── Dockerfile                       # OCR 运行环境
├── docker-compose.yml               # 低成本本地部署入口
├── requirements.txt                 # Web 版本 Python 依赖
├── run_ocr.bat                      # Windows 一键启动脚本
├── TAILSCALE_SETUP.md               # 私有远程访问说明
├── app.py                           # 早期 Streamlit 版本，保留作参考
├── images_and_docs_to_pdf.py        # 早期 Windows 桌面版
└── requirements.desktop-legacy.txt  # 早期桌面版依赖
```

## 技术栈

- Flask 与 Gunicorn
- OCRmyPDF
- Tesseract OCR
- Pillow、pytesseract 与 PyPDF2
- Docker

## 早期桌面版

仓库保留了原有的 `images_and_docs_to_pdf.py` 桌面工具。需要在 Windows 本机运行该版本时，请安装 `requirements.desktop-legacy.txt` 中的依赖，并准备 Tesseract OCR 与 Microsoft PowerPoint。

## 限制

- 单次网页上传限制为 `500 MB`。
- Docker 容器运行在 Linux 环境中，无法调用 Windows PowerPoint COM。PDF 合并不受影响；容器内会跳过 PPT/PPTX。
- 当前镜像默认包含简体中文和英文。如需其他语言，可以在 Docker 镜像中增加对应 Tesseract 语言包。

## 开源协议

[MIT](LICENSE)
