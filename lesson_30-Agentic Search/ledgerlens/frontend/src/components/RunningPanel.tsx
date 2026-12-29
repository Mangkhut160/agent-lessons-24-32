import { formatDuration } from "../lib/format";

const STAGES = {
  multi: [
    { name: "主管分派", desc: "判断查哪几份年报" },
    { name: "逐份研究", desc: "每份年报独立跑一次 Agent" },
    { name: "合成答案", desc: "对齐口径、合并引用" },
  ],
  single: [
    { name: "定位章节", desc: "读目录、搜页，确定去哪一章" },
    { name: "读页读表", desc: "按需读页与读表，核对口径" },
    { name: "作答引用", desc: "给出答案与页码，逐字校验" },
  ],
};

export function RunningPanel({ elapsedMs, mode }: { elapsedMs: number; mode: "multi" | "single" }) {
  return (
    <section className="card running-card">
      <div className="running-head">
        <span className="pulse" />
        <span className="running-title">正在研究</span>
        <span className="running-timer">{formatDuration(elapsedMs)}</span>
      </div>
      <ol className="stages">
        {STAGES[mode].map((stage, index) => (
          <li key={stage.name} className={`stage ${index === 0 ? "active" : ""}`}>
            <span className="stage-index">{index + 1}</span>
            <span className="stage-name">{stage.name}</span>
            <span className="stage-desc">{stage.desc}</span>
          </li>
        ))}
      </ol>
      <div className="bar">
        <span />
      </div>
      <p className="running-note">
        {mode === "multi"
          ? "三份年报串行检索，通常 1–4 分钟；完成后一次性返回答案、引用与完整轨迹。"
          : "单文档通常 20–90 秒；完成后返回答案、引用与完整轨迹。"}
      </p>
    </section>
  );
}
