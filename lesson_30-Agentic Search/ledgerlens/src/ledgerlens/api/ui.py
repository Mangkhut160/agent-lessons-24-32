"""Single-page trace viewer served by FastAPI."""

INDEX_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>LedgerLens · 年报深读 Agent</title>
  <style>
    :root { --ink:#111827; --muted:#6b7280; --line:#e5e7eb; --bg:#f8fafc; --blue:#2563eb; }
    * { box-sizing: border-box; }
    body { margin:0; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif; color:var(--ink); background:var(--bg); }
    header { padding:28px 6vw 10px; }
    h1 { margin:0 0 6px; font-size:28px; }
    .sub { color:var(--muted); font-size:14px; }
    main { padding:0 6vw 60px; display:grid; grid-template-columns: 1.1fr .9fr; gap:20px; }
    @media (max-width:900px){ main { grid-template-columns:1fr; } }
    .card { background:white; border:1px solid var(--line); border-radius:14px; padding:18px; box-shadow:0 1px 2px rgba(0,0,0,.03); }
    textarea { width:100%; min-height:84px; padding:12px; border:1px solid var(--line); border-radius:10px; font:inherit; resize:vertical; }
    button { margin-top:10px; background:var(--blue); color:white; border:0; border-radius:9px; padding:10px 18px; font-weight:600; cursor:pointer; }
    button:disabled { opacity:.5; cursor:wait; }
    .answer { white-space:pre-wrap; line-height:1.7; font-size:15px; }
    .muted { color:var(--muted); font-size:13px; }
    .pill { display:inline-block; padding:2px 8px; border-radius:999px; background:#eff6ff; color:#1d4ed8; font-size:12px; margin-right:6px; }
    table { width:100%; border-collapse:collapse; font-size:13px; }
    th, td { text-align:left; border-bottom:1px solid var(--line); padding:8px 6px; vertical-align:top; }
    .trace { list-style:none; padding:0; margin:0; }
    .trace li { border-left:3px solid #bfdbfe; padding:8px 12px; margin:0 0 10px; background:#f8fbff; border-radius:0 8px 8px 0; }
    .trace .action { font-weight:600; font-size:13px; }
    .trace .summary { color:var(--muted); font-size:12px; white-space:pre-wrap; margin-top:4px; }
    .section-title { font-size:14px; font-weight:700; margin:18px 0 8px; }
  </style>
</head>
<body>
<header>
  <h1>LedgerLens</h1>
  <div class="sub">年报深读 Agent · 多文档对比 · 页码引用 · 可回放轨迹</div>
</header>
<main>
  <section class="card">
    <div class="section-title">提问</div>
    <textarea id="question">对比宁德时代、比亚迪、亿纬锂能 2023 年营业收入和同比增速，谁最高？</textarea>
    <button id="ask">开始研究</button>
    <div id="meta" class="muted" style="margin-top:10px"></div>
    <div class="section-title">答案</div>
    <div id="answer" class="answer muted">等待提问…</div>
    <div class="section-title">引用</div>
    <table><thead><tr><th>文档</th><th>页</th><th>章节</th><th>原文</th></tr></thead><tbody id="cites"></tbody></table>
  </section>
  <section class="card">
    <div class="section-title">研究计划与轨迹</div>
    <div id="plan" class="muted"></div>
    <ul id="trace" class="trace"></ul>
  </section>
</main>
<script>
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "");
$("ask").onclick = async () => {
  const question = $("question").value.trim();
  if (!question) return;
  $("ask").disabled = true;
  $("answer").textContent = "正在规划与检索…";
  $("cites").innerHTML = "";
  $("trace").innerHTML = "";
  $("plan").textContent = "";
  try {
    const res = await fetch("/ask-multi", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({question, max_steps: 8})
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "请求失败");
    $("answer").textContent = data.answer || "（无答案）";
    $("meta").textContent = `status=${data.status} · steps=${data.steps} · docs=${data.documents.length}`;
    $("plan").textContent = data.plan.tasks.map(t => `${t.doc_id}: ${t.sub_question}`).join("\\n");
    $("cites").innerHTML = (data.citations || []).map(c => `
      <tr><td>${esc(c.doc_id)}</td><td>p.${esc(c.page)}</td><td>${esc(c.section_title)}</td>
      <td>${esc(c.quote)} ${c.verified ? "" : "<span class='pill'>未逐字命中</span>"}</td></tr>`).join("");
    $("trace").innerHTML = (data.trace || []).map(s => `
      <li><div class="action">${esc(s.step)}. ${esc(s.action)}</div>
      <div class="summary">${esc(s.summary)}</div></li>`).join("");
  } catch (err) {
    $("answer").textContent = "出错：" + err.message;
  } finally {
    $("ask").disabled = false;
  }
};
</script>
</body>
</html>
"""
