# 本文件是 agent_repro 包的一个模块，对应架构讲义的某一层。
# 所有模块只定义、不执行；运行演示请看 demo.py。

from dataclasses import dataclass
from fnmatch import fnmatch


@dataclass
class PermissionRule:
    """一条权限规则。

    tool:    工具名，* 表示所有工具
    pattern: 参数模式，匹配 path 或 command，* 表示任意
    action:  allow / deny / ask
    """
    tool: str
    pattern: str
    action: str


@dataclass
class Decision:
    action: str
    reason: str


class PermissionGate:
    """权限门控。

    mode:    plan / default / acceptEdits / bypass
    rules:   显式规则，优先级高于模式默认值
    confirm: 需要询问时的回调，返回 True 表示同意
    """

    READ_TOOLS = {"read_file", "list_dir", "grep"}
    WRITE_TOOLS = {"write_file", "edit_file"}
    EXEC_TOOLS = {"bash"}

    MODE_DEFAULTS = {
        "plan":        {"read": "allow", "write": "deny",  "exec": "deny"},
        "default":     {"read": "allow", "write": "ask",   "exec": "ask"},
        "acceptEdits": {"read": "allow", "write": "allow", "exec": "ask"},
        "bypass":      {"read": "allow", "write": "allow", "exec": "allow"},
    }

    def __init__(self, mode="default", rules=None, confirm=None):
        self.mode = mode
        self.rules = rules or []
        self.confirm = confirm or (lambda call: True)

    def _kind(self, tool_name):
        if tool_name in self.READ_TOOLS:
            return "read"
        if tool_name in self.WRITE_TOOLS:
            return "write"
        if tool_name in self.EXEC_TOOLS:
            return "exec"
        return "write"

    def _target(self, call):
        """规则匹配的目标字符串：优先 path，其次 command。"""
        return str(call.args.get("path") or call.args.get("command") or "")

    def check(self, call):
        target = self._target(call)

        # 1. deny 规则优先
        for r in self.rules:
            if r.action == "deny" and fnmatch(call.name, r.tool) and fnmatch(target, r.pattern):
                return Decision("deny", f"命中拒绝规则 {r.tool}({r.pattern})")

        # 2. allow 规则
        for r in self.rules:
            if r.action == "allow" and fnmatch(call.name, r.tool) and fnmatch(target, r.pattern):
                return Decision("allow", f"命中允许规则 {r.tool}({r.pattern})")

        # 3. 模式默认值
        default = self.MODE_DEFAULTS[self.mode][self._kind(call.name)]

        # 4. ask 交给确认回调
        if default == "ask":
            ok = self.confirm(call)
            return Decision("allow" if ok else "deny", "用户确认" if ok else "用户拒绝")

        return Decision(default, f"{self.mode} 模式默认")
