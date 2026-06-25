# LocalOCR Studio on macOS

macOS 版本保留以下功能：

- Tesseract / OCRmyPDF
- 普通 PaddleOCR
- 图片转 PDF、PDF 合并和本地批处理
- 超星/学习通油猴脚本联动

macOS 版本不启动 PaddleOCR-VL。页面和油猴脚本中如果误选
`PaddleOCR-VL 1.6 Hybrid`，服务端会自动降级为普通 PaddleOCR。

## 前置条件

1. 安装并启动 Docker Desktop for Mac。
2. 在 Docker Desktop 设置中启用 Rosetta x86/amd64 模拟（Apple 芯片 Mac）。
3. 克隆或拉取包含 `docker-compose.mac.yml` 的同一个 Git 版本。

## 一键启动

首次运行：

```bash
chmod +x run_ocr_mac.command
./run_ocr_mac.command
```

也可以在 Finder 中双击 `run_ocr_mac.command`。

服务地址：

```text
http://127.0.0.1:8502
```

本地数据目录：

```text
~/Documents/LocalOCRStudio/input
~/Documents/LocalOCRStudio/output
```

## 手动启动

```bash
mkdir -p ~/Documents/LocalOCRStudio/input
mkdir -p ~/Documents/LocalOCRStudio/output
docker compose -f docker-compose.mac.yml up -d --build
```

查看状态和日志：

```bash
docker compose -f docker-compose.mac.yml ps
docker compose -f docker-compose.mac.yml logs -f
curl http://127.0.0.1:8502/api/health
```

停止服务：

```bash
docker compose -f docker-compose.mac.yml down
```

## 安装油猴脚本

在 Mac 浏览器安装 Tampermonkey，然后导入：

```text
chaoxing_pdf/超星-学习通 PPT 下载器 (独苗纯净版)-7.0.user.js
```

OCR 服务地址保持为：

```text
http://127.0.0.1:8502
```

OCR 引擎选择 `Tesseract` 或 `PaddleOCR High Accuracy`，不要选择
`PaddleOCR-VL`。
