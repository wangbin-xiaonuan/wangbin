from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
import urllib.error
import urllib.request


ARK_BASE_URL = os.environ.get("ARK_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3")
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "4173"))
SERVER_API_KEY = os.environ.get("ARK_API_KEY", "").strip()
SERVER_IMAGE_MODEL = (
    os.environ.get("ARK_IMAGE_MODEL", "").strip()
    or os.environ.get("ARK_ENDPOINT_ID", "").strip()
)


class AppHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_POST(self):
        if self.path == "/api/doubao/background":
            self.handle_doubao_background()
            return
        if self.path == "/api/doubao/check":
            self.handle_doubao_check()
            return
        self.send_error(404, "Not found")

    def do_GET(self):
        if self.path == "/api/doubao/status":
            self.write_json(200, {
                "proxy": "ok",
                "baseUrl": ARK_BASE_URL,
                "serverConfigured": bool(SERVER_API_KEY and SERVER_IMAGE_MODEL),
                "serverModel": SERVER_IMAGE_MODEL if SERVER_IMAGE_MODEL else "",
            })
            return
        if self.path == "/api/share-info":
            self.write_json(200, get_share_info())
            return
        super().do_GET()

    def handle_doubao_background(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            api_key, endpoint_id = resolve_doubao_config(payload)
            prompt = str(payload.get("prompt", "")).strip()
            size = normalize_image_size(str(payload.get("size", "1920x1920")).strip())

            if not api_key:
                self.write_json(400, {"error": "缺少豆包 API Key", "hint": "公开部署时请在服务端环境变量 ARK_API_KEY 中配置。"})
                return
            if not endpoint_id:
                self.write_json(400, {"error": "缺少 Endpoint ID", "hint": "公开部署时请在服务端环境变量 ARK_IMAGE_MODEL 中配置 Seedream 图片生成模型 ID。"})
                return
            if not prompt:
                self.write_json(400, {"error": "缺少背景描述"})
                return

            result = call_seedream(api_key, endpoint_id, prompt, size)
            self.write_json(200, result)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            self.write_json(exc.code, normalize_ark_error(body))
        except Exception as exc:
            self.write_json(500, {"error": "本地代理处理失败", "detail": str(exc)})

    def handle_doubao_check(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            api_key, endpoint_id = resolve_doubao_config(payload)

            if not api_key:
                self.write_json(400, {"ok": False, "error": "缺少豆包 API Key", "hint": "公开部署时请在服务端环境变量 ARK_API_KEY 中配置。"})
                return
            if not endpoint_id:
                self.write_json(400, {"ok": False, "error": "缺少 Endpoint ID", "hint": "公开部署时请在服务端环境变量 ARK_IMAGE_MODEL 中配置 Seedream 图片生成模型 ID。"})
                return

            prompt = (
                "连接测试图，浅色干净背景，一个很小的绿色圆点，无文字，无水印。"
                "This is only for API connectivity check."
            )
            result = call_seedream(api_key, endpoint_id, prompt, "1920x1920", include_raw=False)
            self.write_json(200, {
                "ok": True,
                "provider": "doubao",
                "endpointId": endpoint_id,
                "hasImage": bool(result.get("image")),
            })
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            normalized = normalize_ark_error(body)
            normalized["ok"] = False
            self.write_json(exc.code, normalized)
        except Exception as exc:
            self.write_json(500, {"ok": False, "error": "豆包连接检测失败", "detail": str(exc)})

    def write_json(self, status, data):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def call_seedream(api_key, endpoint_id, prompt, size, include_raw=True):
    body = {
        "model": endpoint_id,
        "prompt": prompt,
        "size": size,
        "response_format": "b64_json",
        "watermark": False,
    }
    request = urllib.request.Request(
        f"{ARK_BASE_URL.rstrip('/')}/images/generations",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        data = json.loads(response.read().decode("utf-8"))

    image = extract_image(data)
    if not image:
        raise RuntimeError("豆包返回中没有找到图片 URL 或 b64_json")
    result = {"image": image}
    if include_raw:
        result["raw"] = data
    return result


def resolve_doubao_config(payload):
    api_key = str(payload.get("apiKey", "")).strip() or SERVER_API_KEY
    endpoint_id = str(payload.get("endpointId", "")).strip() or SERVER_IMAGE_MODEL
    return api_key, endpoint_id


def normalize_image_size(size):
    try:
        width_text, height_text = size.lower().split("x", 1)
        width = int(width_text)
        height = int(height_text)
    except Exception:
        return "1920x1920"

    if width * height < 3686400:
        return "1920x1920"
    return f"{width}x{height}"


def normalize_ark_error(body):
    message = body
    code = ""
    try:
        parsed = json.loads(body)
        error = parsed.get("error", parsed)
        if isinstance(error, dict):
            message = str(error.get("message") or error.get("detail") or body)
            code = str(error.get("code") or "")
    except Exception:
        pass

    hint = ""
    if "image generation is only supported by certain models" in message or "parameter `model`" in message:
        hint = (
            "当前填写的 Model ID / Endpoint ID 不是图片生成模型。请改用 Seedream 图片生成模型，"
            "例如 doubao-seedream-5-0-260128，或在火山方舟创建绑定 Seedream 图片生成模型的推理接入点。"
            "不要使用文本对话、视觉理解或图片理解模型的 Endpoint。"
        )
    elif "parameter `size`" in message or "image size must be at least 3686400 pixels" in message:
        hint = "图片生成尺寸太小。程序已改为默认使用 1920x1920，满足至少 3686400 像素的要求。"

    return {
        "error": "豆包接口调用失败",
        "code": code,
        "detail": message,
        "hint": hint,
    }


def extract_image(data):
    items = data.get("data")
    if isinstance(items, list) and items:
      first = items[0]
      if isinstance(first, dict):
          if first.get("b64_json"):
              return f"data:image/png;base64,{first['b64_json']}"
          if first.get("url"):
              return first["url"]

    for key in ("image", "image_url", "url", "b64_json"):
        value = data.get(key)
        if not value:
            continue
        if key == "b64_json":
            return f"data:image/png;base64,{value}"
        return value

    binary = data.get("binary_data_base64")
    if binary:
        return f"data:image/png;base64,{binary}"
    return None


def get_share_info():
    lan_urls = [f"http://{ip}:{PORT}/index.html" for ip in get_lan_ips()]
    return {
        "host": HOST,
        "port": PORT,
        "localUrl": f"http://127.0.0.1:{PORT}/index.html",
        "lanUrls": lan_urls,
        "publicNote": "局域网链接只适合同一 Wi-Fi/内网。互联网公开访问需要 Cloudflare Tunnel、ngrok 或服务器部署。",
    }


def get_lan_ips():
    ips = []
    preferred_ip = get_preferred_lan_ip()
    if preferred_ip:
        ips.append(preferred_ip)
    try:
        hostname = socket.gethostname()
        for item in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = item[4][0]
            if ip.startswith("127.") or ip in ips:
                continue
            ips.append(ip)
    except Exception:
        pass
    return ips


def get_preferred_lan_ip():
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if not ip.startswith("127."):
            return ip
    except Exception:
        return None
    finally:
        if sock:
            sock.close()
    return None


def main():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    server = ThreadingHTTPServer((HOST, PORT), AppHandler)
    print(f"Handwritten poster generator: http://127.0.0.1:{PORT}/index.html")
    if HOST == "0.0.0.0":
        for url in get_share_info()["lanUrls"]:
            print(f"LAN share URL: {url}")
    server.serve_forever()


if __name__ == "__main__":
    main()
