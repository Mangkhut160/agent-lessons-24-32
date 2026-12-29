from PIL import Image, ImageDraw, ImageFont, ImageFilter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONT = "/System/Library/Fonts/STHeiti Medium.ttc"
FONT_L = "/System/Library/Fonts/STHeiti Light.ttc"

INK = "#172033"
MUTED = "#5F6B7A"
BG = "#F6F8FB"
WHITE = "#FFFFFF"
BLUE = "#2F6BFF"
BLUE_L = "#EAF1FF"
PURPLE = "#7657FF"
PURPLE_L = "#F0ECFF"
GREEN = "#00A870"
GREEN_L = "#E8F8F1"
ORANGE = "#FF8A3D"
ORANGE_L = "#FFF1E7"
RED = "#E5484D"
RED_L = "#FDECEC"
LINE = "#DDE4EE"

def f(size):
    return ImageFont.truetype(FONT, size)
def fl(size):
    return ImageFont.truetype(FONT_L, size)

def rr(d, box, r=24, fill=WHITE, outline=None, width=2):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)

def text(d, xy, s, font, fill=INK, anchor="la", spacing=8):
    d.multiline_text(xy, s, font=font, fill=fill, anchor=anchor, spacing=spacing)

def wrap(d, xy, s, font, maxw, fill=INK, spacing=10, line_gap=8, anchor=None):
    # basic CJK/ascii wrapping by pixel
    lines=[]; cur=""
    for ch in s:
        if ch == "\n":
            lines.append(cur); cur=""; continue
        test=cur+ch
        if d.textlength(test, font=font) <= maxw:
            cur=test
        else:
            lines.append(cur); cur=ch
    if cur: lines.append(cur)
    y=xy[1]
    for line in lines:
        d.text((xy[0], y), line, font=font, fill=fill, anchor=anchor)
        y += font.size + line_gap
    return y

def badge(d, xy, n, color=BLUE, r=18):
    x,y=xy
    d.ellipse((x-r,y-r,x+r,y+r), fill=color, outline=WHITE, width=3)
    d.text((x,y-1), str(n), font=f(20), fill=WHITE, anchor="mm")

def arrow(d, p1, p2, color=LINE, width=4, head=14):
    d.line((p1,p2), fill=color, width=width)
    import math
    ang=math.atan2(p2[1]-p1[1],p2[0]-p1[0])
    for s in [-0.55,0.55]:
        q=(p2[0]-head*math.cos(ang+s), p2[1]-head*math.sin(ang+s))
        d.line((p2,q), fill=color, width=width)

# 01 UI map
base=Image.open(ROOT/"00-workbuddy-home.png").convert("RGB")
W,H=base.size
SX,SY=W/1710,H/1068
SCALE=1.9
canvas=Image.new("RGB",(W+880,H),BG)
canvas.paste(base,(0,0))
d=ImageDraw.Draw(canvas)
regions=[
 (1,(13,138,320,187),"新建任务"),
 (2,(13,188,320,558),"能力入口"),
 (3,(884,205,1162,252),"场景模式"),
 (4,(548,322,1280,362),"任务快捷入口"),
 (5,(548,374,1497,594),"任务合同"),
 (6,(552,552,1070,592),"工作空间与权限"),
]
colors=[BLUE,PURPLE,GREEN,ORANGE,"#00A6A6",RED]
for i,(n,box,label) in enumerate(regions):
    col=colors[i]
    x1,y1,x2,y2=box
    box2=(x1*SX,y1*SY,x2*SX,y2*SY)
    d.rounded_rectangle(box2, radius=26, outline=col, width=9)
    badge(d,(box2[0]-34,box2[1]+22),n,col,34)
# legend panel
x0=W+48
text(d,(x0,50),"WorkBuddy 界面地图",f(58),INK)
text(d,(x0,132),"把“聊天框”看成任务入口，\n把左侧看成能力库，把右侧看成交付台。",f(36),MUTED,spacing=14)
legend=[
 ("1","新建任务：每个任务独立上下文与工作空间"),
 ("2","助理 / 专家·技能·连接器 / 定时任务 / 资料库"),
 ("3","办公、开发、设计三种工作模式"),
 ("4","文档、数据、PPT、深度研究等任务模板"),
 ("5","目标 + 上下文 + 工作空间 + 权限 + 验收"),
 ("6","默认权限沙箱，重要动作逐次确认"),
]
y=260
for n,s in legend:
    badge(d,(x0+34,y+26),n,colors[int(n)-1],30)
    y=wrap(d,(x0+92,y),s,fl(34),720,INK,line_gap=10)+34
text(d,(x0,1470),"提示：先用“窄任务”跑通，\n再把稳定流程做成技能与定时任务。",f(34),BLUE,spacing=14)
canvas.save(ROOT/"20-workbuddy-ui-map.png")

# 02 Harness layers
W,H=1680,1120
img=Image.new("RGB",(W,H),BG); d=ImageDraw.Draw(img)
text(d,(70,54),"WorkBuddy 的桌面 Agent Harness 分层",f(40),INK)
text(d,(70,112),"模型负责判断，Harness 负责让判断在真实电脑上可执行、可约束、可验收。",fl(22),MUTED)
layers=[
 ("交互层","桌面任务界面 · 本地助理 · 微信/企微/飞书/钉钉远程通道","user",BLUE,BLUE_L),
 ("编排层","任务拆解 · 多轮对话 · 专家/专家团 · 并行任务 · 失败重试","plan",PURPLE,PURPLE_L),
 ("能力层","Skills 技能 · Connectors/MCP · 浏览器与电脑操控 · 文档/表格/PPT 工具","tools",GREEN,GREEN_L),
 ("上下文层","工作空间 · @ 引用 · 资料库 · 用户偏好 · 云端/本地记忆","context",ORANGE,ORANGE_L),
 ("执行与安全层","沙箱 · 默认/完全权限 · 删除保护 · 敏感信息规则 · 审计","guard","#00A6A6","#E6F8F8"),
 ("交付层","文件预览 · 变更记录 · 分享/发布 · 定时运行 · 消息回传","deliver",RED,RED_L),
]
# model pill left
rr(d,(72,190,302,900),28,"#172033",None)
text(d,(187,230),"LLM",f(46),WHITE,anchor="ma")
text(d,(187,300),"推理与\n判断",f(26),WHITE,anchor="ma",spacing=6)
text(d,(187,520),"不直接拥有\n文件、账号、\n日程与记忆",fl(17),"#C7D0DD",anchor="ma",spacing=6)
# layer boxes
x1,x2=356,1588
y=190; h=95; gap=20
for i,(name,desc,key,col,light) in enumerate(layers):
    rr(d,(x1,y,x2,y+h),20,light,col,3)
    rr(d,(x1+18,y+18,x1+210,y+h-18),14,col,None)
    text(d,(x1+114,y+h/2-1),name,f(24),WHITE,anchor="mm")
    wrap(d,(x1+238,y+24),desc,fl(20),x2-x1-270,INK,line_gap=4)
    # arrows from model to layers
    if i<3:
        d.line((302,y+h/2,x1-4,y+h/2),fill=LINE,width=3)
        d.polygon([(x1-4,y+h/2),(x1-16,y+h/2-7),(x1-16,y+h/2+7)],fill=LINE)
    y += h+gap
text(d,(356,970),"共同设计取向：模型能力越强，外围越要提供边界、证据与可恢复性。",f(21),BLUE)
img.save(ROOT/"21-workbuddy-harness-layers.png")

# 03 personal workbench model
W,H=1600,920
img=Image.new("RGB",(W,H),BG); d=ImageDraw.Draw(img)
text(d,(70,48),"个人工作台的 6 个模块",f(40),INK)
text(d,(70,104),"不是“再做一个笔记软件”，而是把每天的工作闭环压缩到一屏。",fl(21),MUTED)
mods=[
 ("01","今日焦点","只放今天最重要的一件事",BLUE,BLUE_L),
 ("02","待办清单","优先级、完成状态、下一步",PURPLE,PURPLE_L),
 ("03","内容/项目管线","选题、阶段、负责人、截止日",GREEN,GREEN_L),
 ("04","习惯与复盘","打卡、连续天数、每日复盘",ORANGE,ORANGE_L),
 ("05","AI 快捷指令","把高频提示词变成按钮","#00A6A6","#E6F8F8"),
 ("06","工具与入口","文档、网盘、会议、发布平台",RED,RED_L),
]
x0,y0=70,190; w=430; h=250; gx=60; gy=40
for i,(n,t,s, col,light) in enumerate(mods):
    row=i//3; col_i=i%3
    x=x0+col_i*(w+gx); y=y0+row*(h+gy)
    rr(d,(x,y,x+w,y+h),26,light,col,3)
    text(d,(x+28,y+22),n,f(20),col)
    text(d,(x+28,y+66),t,f(30),INK)
    wrap(d,(x+28,y+122),s,fl(19),w-56,MUTED,line_gap=6)
rr(d,(70,800,1530,875),20,"#172032",None)
text(d,(100,820),"落地原则：数据少而稳定、动作可回滚、每个模块都能被 Agent 读取和更新；先跑通“今天做什么”，再增加自动化。",fl(19),WHITE)
img.save(ROOT/"22-personal-workbench-model.png")

# 04 automation pipeline
W,H=1600,650
img=Image.new("RGB",(W,H),BG); d=ImageDraw.Draw(img)
text(d,(66,44),"一条可用的定时任务，长什么样",f(40),INK)
text(d,(66,100),"定时只负责“什么时候开始”；真正决定成败的是上下文、动作、产物和回传。",fl(21),MUTED)
steps=[
 ("01","触发","每天 08:30\n工作日 / 单次","T",BLUE,BLUE_L),
 ("02","上下文","工作空间\n资料库 / 连接器","C",PURPLE,PURPLE_L),
 ("03","Agent 循环","检索 → 分析\n生成 → 自检","L",GREEN,GREEN_L),
 ("04","动作","写文件\n发消息 / 建日程","A",ORANGE,ORANGE_L),
 ("05","产物","Markdown / 表格\nPPT / 报告","O","#00A6A6","#E6F8F8"),
 ("06","回传与留痕","企微/飞书通知\n运行历史","R",RED,RED_L),
]
x=70; y=235; w=220; h=250; gap=28
for i,(n,t,s,icon,col,light) in enumerate(steps):
    rr(d,(x,y,x+w,y+h),26,WHITE,col,3)
    rr(d,(x+18,y+18,x+66,y+66),16,light,None)
    text(d,(x+42,y+42),icon,f(24),col,anchor="mm")
    text(d,(x+92,y+24),n,f(18),col)
    text(d,(x+24,y+92),t,f(25),INK)
    wrap(d,(x+24,y+142),s,fl(17),w-44,MUTED,line_gap=6)
    if i<len(steps)-1: arrow(d,(x+w+4,y+h/2),(x+w+gap-4,y+h/2),col,4,12)
    x += w+gap
rr(d,(70,535,1530,605),18,WHITE,LINE,2)
text(d,(96,554),"上线前检查：测试运行、权限、文件命名、幂等、失败告警、结果复核、电脑不休眠。",fl(18),MUTED)
img.save(ROOT/"23-automation-pipeline.png")

# 05 permission model
W,H=1600,820
img=Image.new("RGB",(W,H),BG); d=ImageDraw.Draw(img)
text(d,(66,44),"权限不是弹窗，而是任务合同的一部分",f(40),INK)
text(d,(66,100),"默认权限是“可恢复的慢”，完全访问是“高效率的高风险”。",fl(21),MUTED)
# two big cards
rr(d,(66,170,760,650),28,WHITE,BLUE,3)
rr(d,(840,170,1534,650),28,WHITE,RED,3)
text(d,(104,205),"默认权限",f(30),BLUE)
text(d,(878,205),"完全访问",f(30),RED)
items1=[
 "• 文件操作限制在沙箱/工作空间",
 "• 越界访问需要逐次允许",
 "• 删除、修改、脚本、联网会确认",
 "• 适合日常真实工作与首次任务",
 "• 推荐作为默认工作模式",
]
items2=[
 "• 可访问计算机任意位置",
 "• 删除/修改多数直接执行",
 "• 终端命令、安装、联网更少确认",
 "• 全局生效，不跨设备",
 "• 仅建议隔离环境短时使用",
]
y=265
for s in items1:
    text(d,(104,y),s,fl(19),INK); y+=46
y=265
for s in items2:
    text(d,(878,y),s,fl(19),INK); y+=46
rr(d,(66,695,1530,765),18,"#172033",None)
text(d,(96,714),"一条铁律：不要为了少点几次确认，把唯一副本、生产资料或敏感目录交给完全访问。",fl(19),WHITE)
img.save(ROOT/"24-permission-model.png")

# 06 use case map
W,H=1600,980
img=Image.new("RGB",(W,H),BG); d=ImageDraw.Draw(img)
text(d,(66,42),"WorkBuddy 的 8 类高频任务",f(40),INK)
text(d,(66,98),"所有行业案例，最后都会落到这 8 种任务模式之一；组合起来就是完整工作流。",fl(21),MUTED)
cards=[
 ("生成","报告 / 文案 / PPT\n周报 / 邮件","01",BLUE,BLUE_L),
 ("分析","Excel / 数据看板\n经营复盘","02",PURPLE,PURPLE_L),
 ("研究","行业 / 竞品 / 政策\n带来源报告","03",GREEN,GREEN_L),
 ("转换","PDF / Word / 图片\n批量整理","04",ORANGE,ORANGE_L),
 ("监控","舆情 / 价格 / 风险\n定时巡检","05","#00A6A6","#E6F8F8"),
 ("协作","专家团 / 多人资料库\n任务分派","06",RED,RED_L),
 ("发布","草稿箱 / 云文档\n网站 / 小程序","07","#3D7EFF","#EAF1FF"),
 ("提醒","日程 / 待办 / 审批\n消息回传","08", "#8B5CF6","#F2ECFF"),
]
x0,y0=66,190; w=352; h=300; gx=30; gy=28
for i,(t,s,icon,col,light) in enumerate(cards):
    row=i//4; col_i=i%4
    x=x0+col_i*(w+gx); y=y0+row*(h+gy)
    rr(d,(x,y,x+w,y+h),26,WHITE,col,3)
    rr(d,(x+24,y+24,x+88,y+88),18,light,None)
    text(d,(x+56,y+56),icon,f(30),col,anchor="mm")
    text(d,(x+24,y+112),t,f(30),INK)
    wrap(d,(x+24,y+170),s,fl(19),w-48,MUTED,line_gap=5)
# bottom note
rr(d,(66,840,1534,920),18,"#172033",None)
text(d,(96,860),"个人工作台 = 任务模式 × 你的资料 × 你的连接器 × 你的时间表。",fl(21),WHITE)
img.save(ROOT/"25-use-case-map.png")

# 07 30 day roadmap
W,H=1600,620
img=Image.new("RGB",(W,H),BG); d=ImageDraw.Draw(img)
text(d,(66,44),"30 天落地路线：从“会用”到“离不了”",f(38),INK)
weeks=[
 ("W1","单任务跑通","选 3 个高频任务\n建立个人工作台\n形成任务合同模板",BLUE,BLUE_L),
 ("W2","沉淀技能","把重复提示词做成技能\n建立专家/团队角色\n固定输出规范",PURPLE,PURPLE_L),
 ("W3","接上系统","连接文档/邮箱/IM\n做 3 个定时任务\n打通结果回传",GREEN,GREEN_L),
 ("W4","形成闭环","远程助理\n每周复盘\n权限与审计检查",ORANGE,ORANGE_L),
]
x=66; y=180; w=340; h=300; gap=30
for i,(w1,t,s,col,light) in enumerate(weeks):
    rr(d,(x,y,x+w,y+h),26,WHITE,col,3)
    text(d,(x+24,y+26),w1,f(22),col)
    text(d,(x+24,y+72),t,f(28),INK)
    wrap(d,(x+24,y+132),s,fl(18),w-48,MUTED,line_gap=8)
    text(d,(x+24,y+245),["目标：省时","目标：复用","目标：自动","目标：稳定"][i],f(17),col)
    if i<3: arrow(d,(x+w+4,y+h/2),(x+w+gap-5,y+h/2),LINE,4,12)
    x+=w+gap
text(d,(66,530),"衡量指标：每周节省时长、返工率、产物一次验收率、自动化成功率、异常恢复时间。",fl(19),MUTED)
img.save(ROOT/"26-30-day-roadmap.png")

print("done")
