"""Streamlit Web：提问、追问、结果表、可展开 SQL、warnings。"""

from __future__ import annotations

import uuid
from pathlib import Path

import pandas as pd
import streamlit as st

from chatbi.config import DB_CONFIG, FEATURE_FLAGS
from chatbi.pipeline import get_engine
from chatbi.scripts.seed_sqlite import seed_sqlite

st.set_page_config(page_title="ChatBI 智能问数", page_icon="📊", layout="wide")

if DB_CONFIG.get("dialect") == "sqlite":
    db_path = Path(DB_CONFIG["sqlite_path"])
    if not db_path.exists():
        seed_sqlite(str(db_path))

if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())
if "messages" not in st.session_state:
    st.session_state.messages = []
if "engine" not in st.session_state:
    st.session_state.engine = get_engine()


def try_chart(question: str, rows: list[dict]):
    if not FEATURE_FLAGS["chart"] or not rows or len(rows) < 2:
        return None
    try:
        import plotly.express as px

        df = pd.DataFrame(rows)
        numeric = df.select_dtypes(include="number").columns.tolist()
        text = [c for c in df.columns if c not in numeric]
        if not numeric or not text:
            return None
        return px.bar(df, x=text[0], y=numeric[0], title=question[:40])
    except Exception:
        return None


with st.sidebar:
    st.markdown("## 📊 ChatBI 增强版")
    st.caption("检索 → 压缩血缘 → Planner → Coder → 只读沙盒")
    if st.button("🔄 新对话"):
        st.session_state.session_id = str(uuid.uuid4())
        st.session_state.messages = []
        st.rerun()
    st.markdown("### 试试这些问题")
    samples = [
        "上周华东手机类 GMV 是多少？",
        "那华南呢？",
        "华为品牌在售商品有多少个？",
        "昨天成交订单有多少笔？",
        "各商品分类的销售额是多少？",
    ]
    for q in samples:
        if st.button(q, key=q):
            st.session_state.pending = q
            st.rerun()

st.markdown("### 企业级智能问数")
st.caption("对外给数和 SQL；对内留 trace。图是加分项，不是正确性证明。")

for msg in st.session_state.messages:
    if msg["role"] == "user":
        st.markdown(f"**🧑 用户**：{msg['content']}")
    else:
        st.markdown(f"**🤖 助手**")
        data = msg.get("data") or []
        if data:
            st.dataframe(pd.DataFrame(data), use_container_width=True)
        else:
            st.info("无数据" if msg.get("success") else f"失败：{msg.get('error')}")
        with st.expander("查看 SQL", expanded=False):
            st.code(msg.get("sql") or "", language="sql")
        if msg.get("warnings"):
            st.warning("；".join(msg["warnings"]))
        with st.expander("trace", expanded=False):
            st.json(msg.get("trace") or {})
        fig = try_chart(msg.get("question", ""), data)
        if fig is not None:
            st.plotly_chart(fig, use_container_width=True)

pending = st.session_state.pop("pending", None)
user_input = st.chat_input("输入你的分析问题…")
if pending:
    user_input = pending

if user_input:
    with st.spinner("正在检索 / 规划 / 写 SQL / 沙盒执行…"):
        result = st.session_state.engine.query(user_input, st.session_state.session_id)
    st.session_state.messages.append({"role": "user", "content": user_input})
    st.session_state.messages.append(
        {
            "role": "assistant",
            "question": user_input,
            "data": result.data,
            "sql": result.sql,
            "warnings": result.warnings,
            "trace": result.trace,
            "success": result.success,
            "error": result.error,
        }
    )
    st.rerun()
