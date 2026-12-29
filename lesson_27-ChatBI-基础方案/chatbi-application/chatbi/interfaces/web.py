"""
ChatBI Streamlit Web UI
提供可视化对话界面：对话流中内嵌 SQL 和图表展示
启动方式: streamlit run chatbi/interfaces/web.py
"""

import json
import uuid
import asyncio

import streamlit as st
import plotly.express as px
import pandas as pd

from chatbi.agent.factory import create_agent
from chatbi.config import MCP_SERVERS

# ==================== 页面配置 ====================

st.set_page_config(
    page_title="ChatBI 电商数据分析",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ==================== 自定义样式 ====================

st.markdown("""
<style>
    .main-header { font-size: 2rem; font-weight: bold; color: #1f77b4; margin-bottom: 0.5rem; }
    .sub-header { font-size: 1rem; color: #666; margin-bottom: 2rem; }
    .sql-block {
        background-color: #f8f9fa; border: 1px solid #dee2e6;
        border-radius: 8px; padding: 12px; font-family: monospace;
        font-size: 0.85rem; overflow-x: auto;
    }
    .tool-call { color: #e67e22; font-weight: bold; }
    .tool-result { color: #27ae60; }
    .chat-user { background-color: #e3f2fd; padding: 10px; border-radius: 8px; margin: 5px 0; }
    .chat-assistant { background-color: #f1f8e9; padding: 10px; border-radius: 8px; margin: 5px 0; }
</style>
""", unsafe_allow_html=True)


# ==================== Session State 初始化 ====================

if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())
if "messages" not in st.session_state:
    st.session_state.messages = []
if "sql_history" not in st.session_state:
    st.session_state.sql_history = []
if "agent" not in st.session_state:
    st.session_state.agent = None
if "agent_ready" not in st.session_state:
    st.session_state.agent_ready = False


# ==================== Agent 初始化 ====================

async def init_agent():
    """初始化 Agent（异步）"""
    agent, tools = await create_agent()
    return agent, tools


def ensure_agent():
    """确保 Agent 已初始化"""
    if not st.session_state.agent_ready:
        with st.spinner("🔄 正在连接 MCP 服务和初始化 Agent..."):
            loop = asyncio.new_event_loop()
            agent, tools = loop.run_until_complete(init_agent())
            loop.close()
            st.session_state.agent = agent
            st.session_state.tools = tools
            st.session_state.agent_ready = True


# 页面加载时立即初始化 Agent
ensure_agent()


# ==================== 对话处理 ====================

async def run_query(agent, question: str, thread_id: str):
    """执行查询，收集完整的对话过程"""
    config = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": 50,
    }
    result = {
        "answer": "",
        "sql_queries": [],
        "tool_calls": [],
        "tool_results": [],
        "raw_data": None,
    }

    async for chunk in agent.astream(
        {"messages": [{"role": "user", "content": question}]},
        stream_mode="updates",
        config=config,
    ):
        if "agent" in chunk:
            msg = chunk["agent"]["messages"][0]
            if msg.tool_calls:
                for tool in msg.tool_calls:
                    result["tool_calls"].append({
                        "name": tool["name"],
                        "args": tool["args"],
                    })
                    # 提取 SQL
                    if tool["name"] == "run_sql" and "sql" in tool["args"]:
                        result["sql_queries"].append(tool["args"]["sql"])
            elif msg.content:
                result["answer"] = msg.content

        elif "tools" in chunk:
            msg = chunk["tools"]["messages"][0]
            result["tool_results"].append({
                "name": msg.name,
                "content": msg.content,
            })
            # 尝试从 run_sql 结果中解析数据
            if msg.name == "run_sql":
                result["raw_data"] = msg.content

    return result


def process_query(question: str):
    """同步包装：执行查询并更新 session state"""
    ensure_agent()

    loop = asyncio.new_event_loop()
    result = loop.run_until_complete(
        run_query(st.session_state.agent, question, st.session_state.thread_id)
    )
    loop.close()

    # 记录消息
    st.session_state.messages.append({"role": "user", "content": question})
    st.session_state.messages.append({
        "role": "assistant",
        "content": result["answer"],
        "sql": result["sql_queries"],
        "tool_calls": result["tool_calls"],
        "raw_data": result["raw_data"],
    })

    # 记录 SQL 历史
    for sql in result["sql_queries"]:
        st.session_state.sql_history.append({
            "question": question,
            "sql": sql,
            "result_preview": result["raw_data"][:200] if result["raw_data"] else "",
        })

    return result


# ==================== 图表生成 ====================

def _select_primary_metric(question: str, numeric_cols: list[str]) -> str:
    """根据问题关键词选择主指标列"""
    q_lower = question.lower()
    # 关键词 → 列名匹配规则
    rules = [
        (['销售额', '销售金额', '营收', '收入', '金额'], ['sales', 'amount', 'revenue', 'total_sales', 'total_amount']),
        (['订单量', '订单数', '订单', '单量'], ['order_count', 'order_num', 'count']),
        (['数量', '销量', '件数'], ['quantity', 'total_quantity', 'qty']),
        (['评分', '分数', '评价'], ['rating', 'score', 'avg_rating']),
        (['客户数', '用户数', '人数'], ['customer_count', 'user_count']),
        (['库存', '存货'], ['stock', 'inventory']),
        (['价格', '单价', '均价'], ['price', 'avg_price', 'unit_price']),
    ]
    for keywords, col_patterns in rules:
        if any(kw in q_lower for kw in keywords):
            for col in numeric_cols:
                col_lower = col.lower()
                if any(p in col_lower for p in col_patterns):
                    return col
    # 默认取第一个数值列
    return numeric_cols[0]


def try_generate_chart(question: str, sql: str, data_text: str):
    """尝试根据查询结果生成图表"""
    if not data_text or "查询结果为空" in data_text:
        return None

    # 尝试从文本中解析数据
    try:
        rows = []
        lines = data_text.strip().split("\n")
        for line in lines:
            if line.strip().startswith("["):
                # 解析 "  [1] col1: val1 | col2: val2" 格式
                content = line.split("]", 1)[1].strip() if "]" in line else line
                pairs = {}
                for pair in content.split(" | "):
                    if ": " in pair:
                        k, v = pair.split(": ", 1)
                        # 尝试转换数值
                        try:
                            v = float(v)
                            if v == int(v):
                                v = int(v)
                        except (ValueError, TypeError):
                            pass
                        pairs[k.strip()] = v
                if pairs:
                    rows.append(pairs)

        if not rows or len(rows) < 2:
            return None

        df = pd.DataFrame(rows)

        # 根据列特征选择图表类型
        numeric_cols = df.select_dtypes(include=['number']).columns.tolist()
        text_cols = df.select_dtypes(exclude=['number']).columns.tolist()

        if not numeric_cols or not text_cols:
            return None

        # 选择主指标列（避免多列同时绘图导致显示异常）
        y_col = _select_primary_metric(question, numeric_cols)
        x_col = text_cols[0]

        # 智能选择图表类型
        q_lower = question.lower()
        if any(kw in q_lower for kw in ['趋势', '变化', '走势', '折线', '月度', '每日']):
            chart_type = 'line'
        elif any(kw in q_lower for kw in ['占比', '比例', '分布', '饼图']):
            chart_type = 'pie'
        elif any(kw in q_lower for kw in ['排名', '排行', 'top', '前', '最高', '最多']):
            chart_type = 'bar_h'
        else:
            chart_type = 'bar'

        # 生成图表（只使用单个 y 轴指标）
        if chart_type == 'pie':
            fig = px.pie(df, names=x_col, values=y_col, title=f"{x_col} 分布")
        elif chart_type == 'line':
            fig = px.line(df, x=x_col, y=y_col, title=f"{x_col} 趋势")
        elif chart_type == 'bar_h':
            fig = px.bar(df, y=x_col, x=y_col, orientation='h', title=f"{x_col} 排名")
            fig.update_layout(yaxis={'categoryorder': 'total ascending'})
        else:
            fig = px.bar(df, x=x_col, y=y_col, title=f"{x_col} 对比")

        fig.update_layout(
            template="plotly_white",
            height=400,
            margin=dict(l=20, r=20, t=40, b=20),
        )
        return fig

    except Exception:
        return None


# ==================== 侧边栏 ====================

with st.sidebar:
    st.markdown("## 📊 ChatBI")
    st.markdown("电商数据分析助手")
    st.markdown("---")

    # 连接状态
    st.success("✅ Agent 已就绪")

    st.markdown("---")

    # 对话管理
    if st.button("🔄 新对话"):
        st.session_state.thread_id = str(uuid.uuid4())
        st.session_state.messages = []
        st.rerun()

    st.markdown("---")

    # 分析历史
    st.markdown("### 📝 分析历史")
    if st.session_state.sql_history:
        for i, item in enumerate(reversed(st.session_state.sql_history[-10:])):
            with st.expander(f"#{len(st.session_state.sql_history) - i}: {item['question'][:30]}..."):
                st.code(item['sql'], language='sql')
    else:
        st.markdown("*暂无查询记录*")

    st.markdown("---")

    # 快捷问题
    st.markdown("### 💡 试试这些问题")
    sample_questions = [
        "各商品分类的销售额排名",
        "最近3个月每月的订单量和销售额趋势",
        "消费金额最高的前10位客户",
        "各省份的订单分布情况",
        "不同支付方式的占比分析",
        "商品评分分布统计",
        "哪些商品的退货率最高",
        "VIP客户和普通客户的消费差异",
    ]
    for q in sample_questions:
        if st.button(q, key=f"sample_{q}"):
            st.session_state.pending_question = q
            st.rerun()


# ==================== 主区域 ====================

st.markdown('<div class="main-header">📊 ChatBI 电商数据分析</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-header">基于 MCP + LangGraph 的智能数据分析助手</div>', unsafe_allow_html=True)

# 无消息时显示欢迎信息
if not st.session_state.messages:
    st.info("💬 在下方输入问题开始分析")

# 显示历史消息（SQL 和图表内嵌在对话流中）
for msg_idx, msg in enumerate(st.session_state.messages):
    if msg["role"] == "user":
        st.markdown(
            f'<div class="chat-user">🧑 <b>用户</b>: {msg["content"]}</div>',
            unsafe_allow_html=True,
        )
    else:
        # 助手回复
        st.markdown(
            f'<div class="chat-assistant">🤖 <b>助手</b>: {msg["content"]}</div>',
            unsafe_allow_html=True,
        )

        # SQL 展示（可折叠）
        if msg.get("sql"):
            with st.expander("查看 SQL", expanded=False):
                for sql in msg["sql"]:
                    st.code(sql, language='sql')

        # 图表展示（内嵌在对话流中）
        if msg.get("sql") and msg.get("raw_data"):
            # 找到对应的用户问题
            user_question = ""
            for prev_msg in st.session_state.messages[:msg_idx]:
                if prev_msg["role"] == "user":
                    user_question = prev_msg["content"]
            fig = try_generate_chart(user_question, msg["sql"][0], msg["raw_data"])
            if fig:
                st.plotly_chart(fig, use_container_width=True)

        # 工具调用详情（可折叠）
        if msg.get("tool_calls"):
            with st.expander("🔧 工具调用详情", expanded=False):
                for tc in msg["tool_calls"]:
                    st.caption(f"{tc['name']}({json.dumps(tc['args'], ensure_ascii=False)[:80]}...)")

# 输入框
pending = st.session_state.pop("pending_question", None)
user_input = st.chat_input("输入你的分析问题...", key="chat_input")
if pending:
    user_input = pending

if user_input:
    with st.spinner("🤔 正在分析..."):
        result = process_query(user_input)
    st.rerun()
