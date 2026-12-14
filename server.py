#!/usr/bin/env python3
"""Grounded, local-first RAG demo. Python standard library only."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import json, os, re, sqlite3, time, urllib.request, urllib.error

ROOT = Path(__file__).parent
DB = ROOT / "data" / "knowledge.db"
DB.parent.mkdir(exist_ok=True)
SEED = [
 {"title":"基金净值与收益","category":"基础知识","source":"匿名投教 FAQ · v1","body":"基金净值是每份基金份额对应的资产净值。基金收益受市场波动、费用和持有时间等因素影响，过去表现不代表未来表现。投资者应阅读基金法律文件并结合自身风险承受能力独立判断。","tags":"基金 净值 收益 风险"},
 {"title":"定期定额投资","category":"基础知识","source":"匿名投教 FAQ · v1","body":"定期定额是按固定周期投入固定金额的方式，可以分散不同买入时点的影响，但不能消除市场风险，也不保证盈利。是否适合应结合资金安排和风险承受能力判断。","tags":"定投 定期 定额 风险"},
 {"title":"虚构平台交易时间规则","category":"产品规则","source":"示例产品规则 · v1","body":"本演示平台的模拟交易日为周一至周五（法定节假日除外），交易确认时间以页面提示为准。该规则为虚构示例，不代表任何真实机构或真实交易安排。","tags":"交易 时间 确认 规则"},
 {"title":"风险提示标准话术","category":"合规话术","source":"匿名合规话术 · v1","body":"投资有风险，决策需谨慎。市场可能波动，投资者可能损失部分或全部本金。请阅读产品法律文件，了解产品风险等级，并根据自身情况独立决策。","tags":"风险 合规 本金"},
 {"title":"转人工处理范围","category":"服务流程","source":"匿名服务规范 · v1","body":"涉及个性化投资建议、具体证券买卖时点、收益承诺、账户或订单查询、投诉及无法从已发布知识中核实的问题，应转交人工服务。助手不得代替持牌专业人员作出投资判断。","tags":"人工 转人工 投资建议 投诉 账户"},
 {"title":"模拟平台费用说明","category":"产品规则","source":"示例产品规则 · v1","body":"演示环境不执行真实交易，也不收取真实费用。具体产品费用应以对应产品法律文件及正式渠道披露为准。本条为虚构演示内容。","tags":"费用 手续费 交易"},
]
STOP = set("什么 怎么 如何 是否 可以 请问 有哪些 的 是 了 吗 我 想 知道 帮助 一下 投资 介绍".split())
RISK = ["推荐买", "推荐卖", "买什么", "卖什么", "买入时点", "卖出时点", "预测收益", "保证收益", "稳赚", "明天涨", "目标价", "具体标的", "股票代码", "替我操作", "投资组合", "适合我买", "收益率多少"]
HANDOFF = ["账户", "订单", "投诉", "人工", "客服", "持仓", "赎回进度", "我的基金", "我的资产"]

def conn():
 c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
def init():
 with conn() as c:
  c.execute("CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, title TEXT, category TEXT, source TEXT, body TEXT, tags TEXT, version INTEGER, status TEXT, updated TEXT)")
  c.execute("CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, question TEXT, status TEXT, reason TEXT, confidence INTEGER, sources TEXT, created TEXT)")
  if not c.execute("SELECT 1 FROM docs LIMIT 1").fetchone():
   for d in SEED: c.execute("INSERT INTO docs(title,category,source,body,tags,version,status,updated) VALUES(?,?,?,?,?,1,'published',?)", (*d,time.strftime('%Y-%m-%d %H:%M')))
def chunks(body, size=115):
 # Chunk at sentence boundaries, then split long sentences without losing content.
 sentences=re.split(r'(?<=[。！？；])',body); out=[]; cur=''
 for s in filter(None,sentences):
  if len(cur)+len(s)>size and cur: out.append(cur); cur=''
  while len(s)>size:
   if cur: out.append(cur); cur=''
   out.append(s[:size]); s=s[size:]
  cur+=s
 if cur: out.append(cur)
 return out
def toks(s):
 out=[]
 for part in re.findall(r'[\u4e00-\u9fff]+|[a-zA-Z0-9]+',s.lower()):
  if re.fullmatch(r'[\u4e00-\u9fff]+',part):
   out.extend(part[i:i+2] for i in range(len(part)-1))
   if len(part)==1: out.append(part)
  elif part not in STOP: out.append(part)
 return out
def search(q):
 query=set(toks(q)); rows=conn().execute("SELECT * FROM docs WHERE status='published'").fetchall(); hits=[]
 for d in rows:
  for ix,ch in enumerate(chunks(d['body'])):
   words=set(toks(ch+' '+d['title']+' '+d['tags'])); overlap=query&words
   score=len(overlap)/max(1,len(query))
   if score>0: hits.append((score,d,ch,ix))
 return sorted(hits,key=lambda x:x[0],reverse=True)[:3]
def ask(q):
 q=q.strip()
 if not q: return {"status":"unknown","reason":"请输入问题","confidence":0,"answer":"","sources":[]}
 flagged=next((r for r in RISK if r in q),None)
 if flagged:
  result={"status":"boundary","reason":"命中个性化投资建议或收益承诺边界","confidence":0,"answer":"这个问题涉及个性化投资判断或收益承诺，我不能代替专业人员给出建议。已记录并建议转人工服务。","sources":[]}
 elif any(term in q for term in HANDOFF):
  result={"status":"handoff","reason":"涉及账户、订单或人工服务范围，演示助手无法核验身份或业务状态","confidence":0,"answer":"这类问题需要人工服务核验，我无法查询账户、持仓或订单。已记录转人工建议；请通过正式服务渠道联系工作人员。","sources":[]}
 else:
  hits=search(q); best=hits[0][0] if hits else 0
  if best<0.22:
   result={"status":"unknown","reason":"已发布知识中没有足够相关的依据","confidence":0,"answer":"我暂时无法从已发布知识中找到足够依据。问题已记为知识缺口，建议转人工核实。","sources":[]}
  else:
   # Conservative confidence derived from lexical coverage and corroboration, never model self-report.
   conf=min(94,round(38+best*48+(12 if len(hits)>1 and hits[1][0]>=best*.7 else 0)))
   sources=[]
   for score,d,ch,ix in hits:
    if len(sources)<3 and d['id'] not in [s['id'] for s in sources]: sources.append({"id":d['id'],"title":d['title'],"source":d['source'],"version":d['version'],"chunk":ix+1,"excerpt":ch,"score":round(score,2)})
   result={"status":"answered","reason":"答案由已发布知识片段支持；匹配分低于人工复核阈值时仍需核实","confidence":conf,"answer":"根据已发布知识："+hits[0][2]+"\n\n请以来源文件的完整内容及正式披露为准。","sources":sources}
 result['question']=q
 with conn() as c: c.execute("INSERT INTO events(question,status,reason,confidence,sources,created) VALUES(?,?,?,?,?,?)",(q,result['status'],result['reason'],result['confidence'],json.dumps(result['sources'],ensure_ascii=False),time.strftime('%Y-%m-%d %H:%M')))
 return result
class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*a,**kw): super().__init__(*a,directory=str(ROOT),**kw)
 def log_message(self,*a): pass
 def send_json(self,obj,code=200):
  b=json.dumps(obj,ensure_ascii=False).encode(); self.send_response(code); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Content-Length',str(len(b))); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(b)
 def do_GET(self):
  init(); path=self.path.split('?')[0]
  if path=='/api/state':
   with conn() as c:
    docs=[dict(r) for r in c.execute("SELECT * FROM docs ORDER BY id DESC")]; events=[dict(r) for r in c.execute("SELECT * FROM events ORDER BY id DESC LIMIT 250")]
   self.send_json({"docs":docs,"events":events,"model":"本地检索模式"}); return
  if path=='/api/health': self.send_json({"ok":True}); return
  return super().do_GET()
 def do_POST(self):
  init(); n=int(self.headers.get('Content-Length','0'))
  try: data=json.loads(self.rfile.read(n) or b'{}')
  except Exception: return self.send_json({"error":"请求数据格式无效"},400)
  if self.path=='/api/ask': return self.send_json(ask(str(data.get('question',''))))
  if self.path=='/api/docs':
   title=str(data.get('title','')).strip(); body=str(data.get('body','')).strip(); category=str(data.get('category','基础知识')).strip() or '基础知识'; source=str(data.get('source','人工录入')).strip() or '人工录入'; tags=str(data.get('tags','')).strip()
   if not title or len(body)<12: return self.send_json({"error":"请填写标题，正文至少 12 个字"},400)
   now=time.strftime('%Y-%m-%d %H:%M')
   with conn() as c:
    version=(c.execute("SELECT MAX(version) v FROM docs WHERE title=?",(title,)).fetchone()['v'] or 0)+1
    cur=c.execute("INSERT INTO docs(title,category,source,body,tags,version,status,updated) VALUES(?,?,?,?,?,?,'draft',?)",(title,category,source,body,tags,version,now)); did=cur.lastrowid
   return self.send_json({"id":did,"chunks":chunks(body),"version":version,"status":"draft"},201)
  if self.path=='/api/publish':
   did=int(data.get('id',0))
   with conn() as c:
    old=c.execute("SELECT * FROM docs WHERE id=?",(did,)).fetchone()
    if not old:return self.send_json({"error":"知识记录不存在"},404)
    c.execute("UPDATE docs SET status='published',updated=? WHERE id=?",(time.strftime('%Y-%m-%d %H:%M'),did))
   return self.send_json({"ok":True,"version":old['version']})
  if self.path=='/api/close-event':
   with conn() as c:c.execute("UPDATE events SET reason=reason||' · 已人工跟进' WHERE id=?",(int(data.get('id',0)),))
   return self.send_json({"ok":True})
  return self.send_json({"error":"接口不存在"},404)
 def do_DELETE(self):
  init()
  if self.path.startswith('/api/docs/'):
   did=int(self.path.rsplit('/',1)[1])
   with conn() as c: c.execute("DELETE FROM docs WHERE id=? AND status='draft'",(did,))
   return self.send_json({"ok":True})
  return self.send_json({"error":"接口不存在"},404)
if __name__=='__main__':
 init(); port=int(os.getenv('PORT','8000')); print(f'Knowledge Harbor running at http://127.0.0.1:{port}'); ThreadingHTTPServer(('0.0.0.0',port),Handler).serve_forever()
