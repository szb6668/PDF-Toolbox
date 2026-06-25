# LocalOCR Studio：Mac Codex 迁移执行指引

## 任务目标

请在这台 Mac 上部署并验证 LocalOCR Studio，使其具备以下功能：

- 通过 Docker Desktop 运行 LocalOCR Studio Web 服务。
- 支持 Tesseract / OCRmyPDF。
- 支持普通 PaddleOCR。
- 支持图片 OCR、图片转 PDF、PDF OCR、PDF 合并和本地目录批处理。
- 支持仓库内的超星/学习通 Tampermonkey 油猴脚本调用本机 OCR 服务。
- 服务固定从 `http://127.0.0.1:8502` 访问。

Mac 版本明确放弃 PaddleOCR-VL，不需要安装、启动、修复或模拟
PaddleOCR-VL 服务。

## 重要约束

1. 使用仓库中的 `docker-compose.mac.yml`，不要使用 Windows 的
   `docker-compose.yml` 启动 Mac 服务。
2. 不要启动名为 `paddleocr-vl` 的容器。
3. 不要为了 PaddleOCR-VL 安装 NVIDIA、CUDA 或修改 Docker GPU 配置。
4. 不要删除 Windows 部署文件；Mac 与 Windows 配置需要同时保留。
5. 不要修改现有 API 路径和端口。
6. 不要把用户的 PDF、图片、OCR 输出或虚拟环境提交到 Git。
7. 如果用户在页面或油猴脚本里误选 PaddleOCR-VL，服务端应自动降级为普通
   PaddleOCR。
8. 优先完成可运行、可验证的部署，不要重新设计现有界面或改写业务功能。

## 仓库信息

仓库：

```text
https://github.com/szb6668/LocalOCR_Studio.git
```

目标分支：

```text
codex/mac-port
```

如果本机还没有仓库：

```bash
cd ~/Documents
git clone -b codex/mac-port https://github.com/szb6668/LocalOCR_Studio.git
cd LocalOCR_Studio
```

如果仓库已经存在：

```bash
cd /path/to/LocalOCR_Studio
git fetch origin
git switch codex/mac-port
git pull --ff-only
```

开始修改前，先执行：

```bash
git status --short
uname -m
docker version
docker compose version
```

如果工作区已有用户修改，不要覆盖、重置或删除这些修改。

## 环境要求

- macOS
- Docker Desktop for Mac
- Git
- Chrome、Edge 或 Firefox
- Tampermonkey 浏览器扩展

如果 `docker info` 失败，请提示用户启动 Docker Desktop，然后继续。

Apple 芯片 Mac 的 `uname -m` 通常为 `arm64`。当前 Mac Compose 使用
`linux/amd64` 运行普通 PaddleOCR，以兼容现有 PaddlePaddle 依赖。必要时检查
Docker Desktop 是否已启用 Rosetta/x86_64 模拟支持。

不要因为宿主机是 ARM 就移除 `platform: linux/amd64`，除非已经实际证明全部
Python 和 PaddlePaddle 依赖存在稳定的 ARM64 构建，并完成相同功能的验证。

## 部署步骤

### 1. 检查 Mac Compose

```bash
docker compose -f docker-compose.mac.yml config
```

确认配置只包含一个应用服务，不包含 `paddleocr-vl`。

应当使用以下本地目录：

```text
~/Documents/LocalOCRStudio/input
~/Documents/LocalOCRStudio/output
```

应当映射以下端口：

```text
127.0.0.1:8502 -> container:8501
```

### 2. 创建数据目录

```bash
mkdir -p ~/Documents/LocalOCRStudio/input
mkdir -p ~/Documents/LocalOCRStudio/output
```

### 3. 启动服务

优先使用仓库内的一键启动脚本：

```bash
chmod +x run_ocr_mac.command
./run_ocr_mac.command
```

如果需要手动启动：

```bash
docker compose -f docker-compose.mac.yml up -d --build
```

首次构建需要下载基础镜像和 Python/OCR 依赖，耗时较长属于正常情况。不要因为
构建暂时没有新输出就立即中止。

### 4. 检查容器

```bash
docker compose -f docker-compose.mac.yml ps
docker compose -f docker-compose.mac.yml logs --tail=200
```

只应看到 Mac 应用容器：

```text
localocr-studio-mac
```

不应看到：

```text
paddleocr-vl
```

## API 验收

运行：

```bash
curl -fsS http://127.0.0.1:8502/api/health
```

验收要求：

- HTTP 请求成功。
- JSON 中 `ok` 为 `true`。
- `paddleocr.installed` 为 `true`。
- `paddleocrVl.available` 为 `false`。
- `paddleocrVl.disabled` 为 `true`。

然后在浏览器打开：

```text
http://127.0.0.1:8502
```

## 功能验收

请实际完成以下测试，不要只检查容器是否启动。

### Tesseract / OCRmyPDF

1. 上传一个扫描 PDF 或测试图片。
2. 选择 `Tesseract / OCRmyPDF`。
3. 执行 OCR。
4. 确认结果可以下载。
5. 确认生成的 PDF 可以搜索或复制识别文字。

### 普通 PaddleOCR

1. 上传一张含中文或中英文混排文字的图片。
2. 选择 `PaddleOCR High Accuracy`。
3. 执行 OCR。
4. 确认接口没有 500 错误。
5. 确认识别文本或可搜索 PDF 成功生成。

第一次执行 PaddleOCR 时可能需要下载模型。请观察日志并等待下载完成，不要误判
为程序卡死。

### PaddleOCR-VL 降级

1. 在页面中选择 `PaddleOCR-VL 1.6 Hybrid`。
2. 提交一个小型测试任务。
3. 确认服务不会尝试访问或启动 VL 容器。
4. 确认任务自动使用普通 PaddleOCR 完成。
5. 确认返回结果中的实际引擎为 `paddle`，而不是 `paddle_vl`。

### 本地目录

1. 将一个测试 PDF 放入：

   ```text
   ~/Documents/LocalOCRStudio/input
   ```

2. 在网页中执行本地批处理。
3. 确认输出出现在：

   ```text
   ~/Documents/LocalOCRStudio/output
   ```

## 油猴脚本安装与验收

脚本位置：

```text
chaoxing_pdf/超星-学习通 PPT 下载器 (独苗纯净版)-7.0.user.js
```

请协助用户完成：

1. 在浏览器中安装 Tampermonkey。
2. 打开 Tampermonkey 管理面板。
3. 新建脚本并粘贴上述文件的完整内容，或者使用 Tampermonkey 的导入功能。
4. 保存并启用脚本。
5. 确认脚本的 OCR 服务地址为：

   ```text
   http://127.0.0.1:8502
   ```

6. 打开一个有权限访问的超星/学习通课件页面。
7. 确认下载器面板出现。
8. 测试普通 PDF 下载。
9. 测试联动本地 OCR。
10. OCR 引擎优先选择 `Tesseract` 或 `PaddleOCR High Accuracy`。

如果油猴脚本无法访问本地服务，依次检查：

- LocalOCR Studio 网页是否能从浏览器打开。
- `/api/health` 是否可访问。
- Tampermonkey 是否启用了脚本。
- 脚本地址是否仍为 `http://127.0.0.1:8502`。
- Tampermonkey 是否允许脚本访问 `localhost` 和 `127.0.0.1`。
- 浏览器或安全软件是否拦截了本地 HTTP 请求。

## 常见故障处理

### Docker Desktop 未运行

症状：

```text
Cannot connect to the Docker daemon
```

处理：

1. 启动 Docker Desktop。
2. 等待 Docker Engine 就绪。
3. 重新运行 `./run_ocr_mac.command`。

### Apple 芯片架构错误

症状可能包含：

```text
exec format error
no matching manifest
platform mismatch
```

处理：

1. 确认 `docker-compose.mac.yml` 包含：

   ```yaml
   platform: linux/amd64
   ```

2. 检查 Docker Desktop 的 Rosetta/x86_64 模拟设置。
3. 重启 Docker Desktop。
4. 重新构建：

   ```bash
   docker compose -f docker-compose.mac.yml build --no-cache
   docker compose -f docker-compose.mac.yml up -d
   ```

### PaddleOCR 首次运行较慢

查看日志：

```bash
docker compose -f docker-compose.mac.yml logs -f
```

如果日志显示正在下载模型，请等待。模型下载完成后再次测试。

### 端口 8502 被占用

检查：

```bash
lsof -nP -iTCP:8502 -sTCP:LISTEN
```

优先停止占用该端口的旧 LocalOCR 容器或进程，不要随意修改油猴脚本和 API 端口。

检查 Docker 中的旧容器：

```bash
docker ps -a
```

### 查看完整日志

```bash
docker compose -f docker-compose.mac.yml logs --tail=300
```

### 停止服务

```bash
docker compose -f docker-compose.mac.yml down
```

### 重建服务

```bash
docker compose -f docker-compose.mac.yml down
docker compose -f docker-compose.mac.yml up -d --build
```

## Codex 的完成标准

只有满足以下全部条件，任务才算完成：

- `docker-compose.mac.yml` 解析成功。
- Mac 应用容器健康运行。
- `http://127.0.0.1:8502` 可以打开。
- `/api/health` 返回正常。
- 没有运行 PaddleOCR-VL 容器。
- Tesseract/OCRmyPDF 实际处理测试成功。
- 普通 PaddleOCR 实际处理测试成功。
- 误选 PaddleOCR-VL 时能自动降级。
- 本地 `input` 和 `output` 目录映射正常。
- Tampermonkey 脚本已安装或已给出明确的用户操作步骤。
- 油猴脚本能够连接本地 OCR 服务。
- 没有覆盖用户原有修改。

完成后请向用户报告：

1. Mac 型号架构：`arm64` 或 `x86_64`。
2. Docker 和 Compose 版本。
3. 服务访问地址。
4. 已通过的测试项目。
5. 尚未完成或需要用户在浏览器中手动完成的项目。
6. 如果修改了仓库，列出修改文件和验证命令。

