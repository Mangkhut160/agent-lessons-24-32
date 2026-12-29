# 本文件是 agent_repro 包的一个模块，对应架构讲义的某一层。
# 所有模块只定义、不执行；运行演示请看 demo.py。

import json
import uuid
from pathlib import Path


class SessionStore:
    """只追加的会话存储。

    目录结构：
      root/<session_id>.jsonl
    """

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _file(self, session_id):
        return self.root / f"{session_id}.jsonl"

    def append(self, session_id, event):
        """追加一条事件，返回事件 id。"""
        event.setdefault("id", uuid.uuid4().hex[:12])
        with open(self._file(session_id), "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event["id"]

    def raw_events(self, session_id):
        """读出所有事件，不排序。"""
        path = self._file(session_id)
        if not path.exists():
            return []
        events = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                events.append(json.loads(line))
        return events

    def load(self, session_id):
        """按 parent_id 链还原顺序。

        先建立 id -> 事件的映射，再从最后一个事件往回走。
        遇到 parent_id 为空就停，最后反转得到从头到尾的顺序。
        """
        events = self.raw_events(session_id)
        if not events:
            return []

        by_id = {e["id"]: e for e in events}
        # 找没有被任何事件当作 parent 的那条，作为链尾
        parents = {e.get("parent_id") for e in events}
        heads = [e for e in events if e["id"] not in parents]
        head = heads[-1] if heads else events[-1]

        chain = []
        cur = head
        seen = set()
        while cur and cur["id"] not in seen:
            chain.append(cur)
            seen.add(cur["id"])
            cur = by_id.get(cur.get("parent_id"))
        chain.reverse()
        return chain

    def branch(self, session_id, from_id, new_session_id):
        """从 from_id 分叉：把它和它的祖先复制到新会话。"""
        chain = self.load(session_id)
        keep = []
        for e in chain:
            keep.append(e)
            if e["id"] == from_id:
                break

        last = None
        for e in keep:
            copied = dict(e)
            copied["id"] = uuid.uuid4().hex[:12]
            copied["parent_id"] = last
            self.append(new_session_id, copied)
            last = copied["id"]
        return len(keep)

def find_interrupted(events):
    """返回没有结果的工具调用 id 列表。"""
    called, completed = set(), set()
    for e in events:
        for c in e.get("tool_calls") or []:
            called.add(c["id"])
        if e["type"] == "tool" and e.get("tool_call_id"):
            completed.add(e["tool_call_id"])
    return sorted(called - completed)
