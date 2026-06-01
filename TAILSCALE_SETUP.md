# LocalOCR Studio：Tailscale 远程访问说明

这个方案可以让 LocalOCR Studio 继续跑在本地电脑上，但你在外面也能访问，不需要租云服务器。

## 1. 安装 Tailscale

在这台运行 OCR 工具的 Windows 电脑上安装 Tailscale：

https://tailscale.com/download/windows

安装后登录账号，并保持 Tailscale 在右下角托盘运行。

## 2. 在外面的设备也安装 Tailscale

比如你的笔记本、手机、平板，也安装 Tailscale，并登录同一个账号。

只要这些设备在同一个 tailnet 里，就能互相访问。

## 3. 启动 OCR 服务

双击运行：

```text
run_ocr.bat
```

启动成功后，窗口会显示类似：

```text
URL: http://localhost:8502
Tailscale URL: http://100.x.y.z:8502
```

在外面的设备上打开 `Tailscale URL` 即可访问本机 OCR 页面。

## 4. 如果外面访问不了

优先检查这几件事：

1. 本机和外面的设备都已经登录 Tailscale。
2. OCR 本机页面 `http://localhost:8502` 可以正常打开。
3. Windows 防火墙允许 `8502` 端口入站访问。
4. 在外面的电脑上测试：

```powershell
curl http://100.x.y.z:8502
```

其中 `100.x.y.z` 换成启动器里显示的 Tailscale IP。

## 5. 安全提醒

Tailscale 只允许你 tailnet 里的设备访问，比直接暴露公网安全得多。

不要邀请陌生设备进入你的 Tailscale 网络；如果以后要给别人临时用，建议单独给这个 OCR 工具加登录密码。
