# 本文件是 agent_repro 包的一个模块，对应架构讲义的某一层。
# 所有模块只定义、不执行；运行演示请看 demo.py。

import json

MCP_SERVER = r'''
import sys, json

def handle(req):
    method = req.get("method")
    if method == "initialize":
        return {"protocolVersion": "2024-11-05", "capabilities": {},
                "serverInfo": {"name": "demo-mcp", "version": "0.1"}}
    if method == "tools/list":
        return {"tools": [{
            "name": "word_count",
            "description": "统计一段文本的词数",
            "inputSchema": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        }]}
    if method == "tools/call":
        text = req["params"]["arguments"].get("text", "")
        return {"content": [{"type": "text", "text": str(len(text.split()))}]}
    return {}

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    req = json.loads(line)
    resp = {"jsonrpc": "2.0", "id": req.get("id"), "result": handle(req)}
    print(json.dumps(resp), flush=True)
'''

import subprocess
import sys


class MCPClient:
    """最小的 MCP stdio 客户端。"""

    def __init__(self, script_path):
        self.proc = subprocess.Popen(
            [sys.executable, str(script_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        self._id = 0

    def request(self, method, params=None):
        """发一个请求，阻塞等一行响应。"""
        self._id += 1
        req = {"jsonrpc": "2.0", "id": self._id, "method": method}
        if params:
            req["params"] = params
        self.proc.stdin.write(json.dumps(req) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        return json.loads(line)["result"]

    def initialize(self):
        return self.request("initialize", {"protocolVersion": "2024-11-05"})

    def list_tools(self):
        return self.request("tools/list").get("tools", [])

    def call_tool(self, name, arguments):
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        parts = result.get("content", [])
        return "\n".join(p.get("text", "") for p in parts)

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=5)
