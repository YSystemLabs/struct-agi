"""Produce the portable Chinese review from scored records and the project notebook."""
from argparse import ArgumentParser
from html import escape
from pathlib import Path
from common import HERE, read
from audit import verify

STYLE = """
*{box-sizing:border-box}html{--ink:#102d38;--muted:#486171;--green:#006b62;--line:#d7e3e5;--orange:#ab481d;--paper:#fff;scroll-padding-top:1rem}
body{margin:0;background:#edf3f1;color:var(--ink);font:16px/1.85 system-ui,"PingFang SC","Noto Sans CJK SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:980px;background:var(--paper);margin:26px auto 38px;box-shadow:0 6px 36px #1433440a}
header{background:#0e3039;color:white;padding:clamp(24px,6vw,68px);border-bottom:6px solid #2db59b}
.legend,header small,.eyebrow{font-size:12px;font-weight:650;letter-spacing:1.2px}
header small{color:#a9dfd3}h1,h2,h3{line-height:1.4;letter-spacing:-.03em;text-wrap:balance}
h1{font-size:clamp(27px,4.4vw,46px);margin:18px 0 16px}header p{margin:0;max-width:740px;color:#d7edeb;font-size:17px}
.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:22px;margin-top:32px}
.metrics div{border-top:1px solid #557780;padding-top:10px}
.metrics b{display:block;font-size:clamp(25px,4vw,38px);font-weight:570;line-height:1.55;color:#9aead2}
.metrics div:last-child b{color:#ffd4a6}.metrics span{font-size:13px;display:block;line-height:1.5}
nav{padding:18px clamp(20px,6vw,68px);display:flex;gap:10px 25px;flex-wrap:wrap;border-bottom:1px solid var(--line);font-size:14px}
a{color:var(--green);text-underline-offset:.23em;text-decoration-thickness:1px}
section{padding:32px clamp(20px,6vw,68px) 36px;border-bottom:1px solid var(--line)}
h2{font-size:clamp(22px,3vw,28px);margin:.3em 0 .8em}h3{font-size:20px;margin:26px 0 12px}p{margin:13px 0}
.eyebrow{color:var(--green);letter-spacing:2px}strong{font-weight:650}
.box,.warn{background:#f0f7f5;border-left:3px solid #148473;padding:15px 20px;margin:22px 0}
.warn{background:#fff6eb;border-color:#c66021}.warn strong{color:var(--orange)}
ul,ol{padding-left:1.35em}li{padding-left:.15em;margin:.5em 0}
.note,figcaption,footer{color:var(--muted);font-size:14px;line-height:1.75}
.table{overflow:auto;border:1px solid var(--line);border-radius:10px;margin:20px 0}
table{font-size:14px;line-height:1.45;width:100%;border-spacing:0;white-space:nowrap}th,td{padding:12px 11px;text-align:right;border-bottom:1px solid #e4ebec}
th{color:#365764;background:#f1f6f6;font-weight:620}tr:last-child td{border:0}td:first-child,th:first-child{text-align:left}tbody tr:nth-child(even){background:#fafcfc}
tbody tr:hover{background:#eaf6f3}.up{color:var(--green)}.down{color:var(--orange)}
summary{cursor:pointer;font-size:15px;color:var(--green);font-weight:620}details{padding:13px 16px;border:1px solid var(--line);border-radius:10px;margin:18px 0}details[open]{padding-bottom:5px}
details .table{max-height:490px}details th{position:sticky;top:0}figure{margin:26px 0 12px}
.bar{display:grid;grid-template-columns:106px 1fr 68px;gap:13px;align-items:center;margin:10px 0;font-size:15px}.bar b{text-align:right;font-weight:640}
.track{height:16px;background:#edf2f4;border-radius:3px;overflow:hidden}.track i{display:block;background:#91a9b4;height:100%;border-radius:3px}
.strong .track i{background:#008878}.near .track i{background:#456b81}
.strong b{color:var(--green)}figcaption{margin-top:12px}.plot{padding:18px 22px;border:1px solid var(--line);border-radius:12px}
.plot h3{margin:0 0 16px;font-size:18px}svg{width:100%;height:auto;display:block}svg text{font-family:inherit;fill:var(--ink);font-size:17px;text-anchor:middle}
.schema{background:#f5f8f8;padding:16px 15px;border-radius:10px}
footer{padding:24px clamp(20px,6vw,68px) 38px}footer a{margin-right:14px}code{overflow-wrap:anywhere}
@media(max-width:620px){
body{font-size:15px;line-height:1.8}main{margin:0}header p{font-size:15px}
.metrics{gap:13px;grid-template-columns:1fr}.metrics div{display:flex;align-items:center;gap:12px}.metrics b{width:104px;flex-shrink:0;font-size:25px}
section{padding-block:25px}nav{gap:10px 18px;font-size:13px}.bar{grid-template-columns:80px 1fr 58px;gap:6px;font-size:13px}
.plot{padding:14px 12px}table{font-size:13px}th,td{padding:10px}.box,.warn{padding:12px 15px}.schema{padding:10px 5px}
details{padding:11px 12px}figcaption,.note{font-size:13px}.track{height:12px}
}
@media print{body,main{background:white;box-shadow:none;margin:0;font-size:10pt}section,header{padding:14pt 8pt}header,header p,header small,.metrics b,.metrics div:last-child b{color:var(--ink);background:white}
nav,details{display:none}.plot,figure,table,.box,.warn{break-inside:avoid}.table{overflow:visible}th,td{font-size:8pt;padding:5pt}h2,h3{break-after:avoid}*{print-color-adjust:exact}}
"""


def table(head, rows):
    def cell(x):
        s = escape(str(x))
        cls = 'up' if s.startswith('+') else 'down' if s.startswith('−') else ''
        return f'<td class="{cls}">{s}</td>'
    titles = ''.join('<th scope="col">'+escape(k)+'</th>' for k in head)
    body = ''.join('<tr>'+''.join(map(cell, row))+'</tr>' for row in rows)
    return f'<div class="table" tabindex="0"><table><thead><tr>{titles}</tr></thead><tbody>{body}</tbody></table></div>'


def note(s):
    return '<p class="note">'+s+'</p>'


def pct(x):
    return f'{100*x:.2f}%'


def diff(x):
    return f'{100*x:+.2f}'.replace('-', '−') if x else '0.00'


def more(title, content):
    return '<details><summary>'+title+'</summary>'+content+'</details>'


def plot(title, items, caption):
    out = '<figure class="plot"><h3>'+title+'</h3>'
    for label, score, kind in items:
        out += (f'<div class="bar {kind}"><span>{label}</span><div class="track">'
                f'<i style="width:{pct(score)}"></i></div><b>{pct(score)}</b></div>')
    return out+'<figcaption>'+caption+'</figcaption></figure>'


def worked():
    s = read(HERE/'docs/example.json')
    a, b = s['actions']
    assert s['relative']['both'] and s['difference_pixels'] == 128
    assert a['edits'][0]['first_rc'] == [40, 40] and b['edits'][0]['first_rc'] == [48, 48]
    cells = []
    for i, (label, pos, x, y) in enumerate([('动作前', '原位置', 1, 0), ('动作 3', '向左 8 格', 0, 0),
                                          ('动作 2', '向下 8 格', 1, 1)]):
        left = 18+i*182
        cells.append(f'<text x="{left+72}" y="24">{label}</text>')
        for r in range(2):
            for c in range(2):
                fill = '#007e70' if (c, r) == (x, y) else '#e0e9ea'
                cells.append(f'<rect x="{left+c*73}" y="{38+r*73}" width="71" height="71" fill="{fill}" rx="3"/>')
        if i:
            cells.append(f'<rect x="{left+75}" y="40" width="67" height="67" rx="3" stroke="#5e7882" '
                         'stroke-width="2" stroke-dasharray="5 5" fill="none"/>')
        cells.append(f'<text x="{left+72}" y="209">{pos}</text>')
    return ('<figure class="schema"><svg viewBox="0 0 546 220" role="img" aria-label="原区域在右上，动作三后在左上，动作二后在右下">'
            +''.join(cells)+'</svg><figcaption>pb01 · 把相关的 16×16 格简化为四块。绿色为颜色 15，虚框为清空的位置。两个动作都从左图出发。示意图只标出改色范围。</figcaption></figure>')


def by_game(root, name):
    old = read(root/('f4-'+name)/'scores.json')['games']
    ablated = read(root/'f6b/scores.json')[name]['games']
    rows = []
    for n, t in old.items():
        frames = t['all']['metrics']
        base = frames['rnd/origin']['frame']
        full = frames['rnd/relative']['frame']
        effect = t.get('different')
        rows.append((full-base, [n, t['all']['n'], pct(base), pct(ablated[n]['all']['scores']['single']['frame']),
                                pct(full), diff(full-base), effect['n'] if effect else 0,
                                pct(effect['metrics']['rnd/relative']['delta']) if effect else '无']))
    return table(['游戏', '配对', '固定', '单例', '跨例', '净增百分点', '真有差异', '差异命中'],
                 [r for _, r in sorted(rows, key=lambda z: (z[0], z[1][0]))])


def notebook():
    """Read the curated text, retaining the archive's original tables."""
    text = (HERE/'docs/results.md').read_text()
    blocks = {}
    current = ''
    for para in text.strip().split('\n\n'):
        if para.startswith('##'):
            current = para.strip('# ')
            blocks[current] = []
            continue
        if not current:
            continue
        lines = para.splitlines()
        if para.startswith('|'):
            rows = [[s.strip() for s in r.strip('|').split('|')] for r in lines]
            html = table(rows[0], rows[2:])
        elif para.startswith('* '):
            html = '<ul>'+''.join('<li>'+escape(t[2:])+'</li>' for t in lines)+'</ul>'
        else:
            html = '<p>'+escape(para)+'</p>'
        blocks[current].append(html)
    return [''.join(v) for v in blocks.values()]


def local_table(root):
    results = read(root/'f7/scores.json')
    lists = []
    for group, title in [('extra', '社区组'), ('earlier', '原有组')]:
        rows = []
        for name, data in results[group]['fresh']['games'].items():
            t, e = data.get('different'), data.get('same')
            counts = ([t['scores'][k]['count'] for k in ('24/full', '24/local', '72/full', '72/local')]
                      if t else ['–']*4)
            noise = ([e['n']-e['scores'][k]['count'] for k in ('72/full', '72/local')]
                     if e else ['–']*2)
            rows.append([name, t['n'] if t else 0, *counts, e['n'] if e else 0, *noise])
        lists.append('<h3>'+title+'</h3>'+table(['游戏', '真有差异', '24 步旧', '24 步新', '72 步旧', '72 步新',
                                                   '真实相同', '72 步旧误报', '72 步新误报'], rows))
    return ''.join(lists)


def render(root):
    a = read(root/'f4-extra/scores.json')['summary']['all']['rates']
    b = read(root/'f6b/scores.json')['extra']['summary']['all']['rates']['frame']
    c = read(root/'f1/scores.json')['summary']
    cap = read(root/'f6c/scores.json')['extra']
    main, example, factors, bounds, local, feedback, grids, decision = notebook()
    demo = plot('55 个社区环境 · 一步完整预测', [
        ('高频绝对坐标', a['rnd/origin']['frame'], ''),
        ('最近例原坐标', a['rnd/near']['frame'], ''),
        ('单例选参照', b['single'], 'near'),
        ('跨例统计参照', b['full'], 'strong')],
        '横条满宽为 100%。单例选参照是追加的强对照。它和跨例模型都能检索全部历史，区别在于是否跨事件统计相对写法的重复次数。')
    times = table(['提问数', '主动', '选点不看反馈', '视觉分散', '随机均值'],
                  [[i]+[pct(c[str(i)]['arms'][k]['accuracy']) for k in ('active', 'blind', 'visual', 'random')]
                   for i in (1, 2, 4, 8, 16)])
    sub = table(['社区游戏', '双点击对', '实际正确', '任取旧事件', '再放宽定位'],
                [[n, len(v)]+[sum(r[k] for r in v) for k in ('model', 'tight', 'expanded')]
                 for n, v in cap['games'].items()])
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light">
<title>参照位置与变化规则 · struct-agi F1–F7 研究报告</title>
<style>{STYLE}</style></head><body><main id="start">
<header><small>STRUCT-AGI　/　F1–F7　·　2027.01.01　·　研究报告</small>
<h1>位置变了，什么关系还能用？</h1>
<p>用同一份行动经历比较不同写法。把变化写成相对于可见区域的位移，能显著改善下一帧预测。把旧事件搬到新位置，仍解释不了多数双点击产生的差异。</p>
<div class="metrics"><div><b>+30.62</b><span>完整预测提高的百分点<br>55 个社区环境 · 414 对动作</span></div>
<div><b>+22.48</b><span>动作差异命中提高的百分点<br>378 对结果不同的动作</span></div>
<div><b>45 / 54</b><span>原有候选集仍无法表达的<br>双点击差异 · 另测新写法</span></div></div></header>
<nav aria-label="目录"><a href="#finding">主检验</a><a href="#case">实际例子</a><a href="#prior">先验与学习</a>
<a href="#limit">失败边界</a><a href="#local">新规则</a><a href="#ask">主动提问</a><a href="#grid">静态网格</a><a href="#next">审核建议</a></nav>
<section id="finding"><div class="eyebrow">01　/　F4　·　预先固定的两项比较</div>
<h2>同一画面选两个动作，分别走一次</h2>
<div class="box"><strong>最值得保留的是相对定位。</strong> 新增社区组用单例参照已达到 45.61%，再统计多次经历达到 46.64%。完整的提升不能都算在学习算法头上。</div>
{demo}
{note('前两项增益均以高频绝对坐标为对照。所有模型在每个游戏内从头学习。主要分数衡量同游戏的一步预测，不代表解题率、过关率或官方榜单成绩。')}
{main}
{more('展开 55 个社区环境的逐项对照，退步项在前',by_game(root,'extra'))}
{more('展开原有 21 个公开环境的逐项对照',by_game(root,'earlier'))}
{note('小屏可以横向滑动表格。净增按跨例减固定计算。单例列来自追加实验 F6b。')}</section>
<section id="case"><div class="eyebrow">02　/　PB01　·　可重放示例</div><h2>两组改色，产生一次可预测的移动</h2>
{worked()}{example}</section>
<section id="prior"><div class="eyebrow">03　/　F6　·　机制复查</div><h2>重复观察的价值随环境而变</h2>{factors}</section>
<section id="limit"><div class="eyebrow">04　/　F6b 与 F6c　·　事后诊断</div><h2>如果事后可以挑最好的旧经验呢？</h2>
<div class="warn"><strong>只给检索器换一种排序，最多能补回 5 对。</strong> 另外 49 对的正确差异没有出现在原有相对改写的候选里。</div>
{bounds}{more('查看 54 对双点击分别来自哪些游戏',sub)}</section>
<section id="local"><div class="eyebrow">05　/　F7　·　新增 457 对实际点击</div><h2>局部拼接补对了几道旧题，也引入了误报</h2>
<div class="box"><strong>原有候选无法表达的 45 对中，有 3 对在相同训练经历下被新方法答对。</strong> 这 3 对集中在同一系列。新规则的普遍适用性仍待验证。</div>
{local}
{more('查看两个预算的逐游戏命中数及误报',local_table(root))}
</section>
<section id="ask"><div class="eyebrow">06　/　F1、F2、F5　·　干预与取样</div><h2>优先询问不确定的地方，有多少用？</h2>
{times}{note('F1 使用同一可重置画面。选点不看反馈的策略在最后预测时仍可使用已获得的反馈。1 次时还没有信息可供主动调整。')}{feedback}</section>
<section id="grid"><div class="eyebrow">07　/　F3　·　静态训练示范</div><h2>换到 ARC2 和补充题，主动选例尚不稳定</h2>{grids}</section>
<section id="next"><div class="eyebrow">08　/　下一轮决策</div><h2>哪些变化应该一起发生，又在何时失效？</h2>
{decision}
<div class="box"><strong>建议保留双动作实验作为检验。</strong> 在相同训练记录上比较逐格规则、共同变化的区域和等规模随机分组。三者都先按训练反例决定哪些规则生效，再用新关卡检验。只有在减少误报的同时保留真实差异和整帧预测，才值得升级为默认方法。</div>
</section>
<footer><b>复核说明</b>　原有 25 个环境中 4 个用于开发。55 个社区环境来自独立公开仓库，属于社区实现。每个环境只观察有限初始条件，近似同类关卡会带来相关性。后续复用的面板仅作诊断。所有原始标签仅在本地使用，证据目录收录摘要、动作与结果。<p>查看仓库中的 experiments/arc_feedback/docs/record.md 获取固定版本与排除清单。运行离线核验可重算 1,042 份证据文件对应的计分。本报告无联网依赖。</p>
<a href="#start">回到顶部</a> struct-agi　·　研究报告</footer>
</main></body></html>"""


if __name__ == '__main__':
    p = ArgumentParser()
    p.add_argument('evidence', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    verify(args.evidence)
    with args.output.open('x', encoding='utf-8') as f:
        f.write(render(args.evidence))
