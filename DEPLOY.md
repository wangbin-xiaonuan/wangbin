# 手抄报生成器永久分享部署

本地 `127.0.0.1` 只能自己使用，局域网 IP 只适合同一 Wi-Fi。要永久分享给别人，需要部署到云平台。

## 推荐方式：Render

1. 把 `D:\writer` 里的以下文件上传到 GitHub 仓库：
   - `index.html`
   - `app_server.py`
   - `requirements.txt`
   - `Procfile`
   - `render.yaml`

2. 打开 Render，新建 Web Service，连接这个 GitHub 仓库。

3. 设置启动命令：

```bash
python app_server.py
```

4. 在 Render 的 Environment Variables 里添加：

```text
HOST=0.0.0.0
PORT=10000
ARK_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
ARK_API_KEY=你的火山方舟 API Key
ARK_IMAGE_MODEL=你的 Seedream 图片生成模型 ID 或图片生成 Endpoint ID
```

5. 部署成功后，Render 会给你一个永久链接，例如：

```text
https://handcopy-poster-generator.onrender.com
```

别人打开这个链接就能使用，不需要填写你的 API Key。

## 安全提醒

不要把 `ARK_API_KEY` 写进 `index.html`，也不要发给别人。公开分享时必须放在服务器环境变量里。

## 本地分享

本地同 Wi-Fi 分享可以运行：

```powershell
D:\writer\start_share.ps1
```

然后打开页面里显示的局域网链接。
