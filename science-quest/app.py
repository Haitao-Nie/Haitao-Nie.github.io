#!/usr/bin/env python3
"""Science Quest: single-classroom web app, Python 3.10+, standard library only."""
import argparse
import csv
import hashlib
import hmac
import html
import io
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import time
from contextlib import contextmanager
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

MISSIONS = [
    ("🌱", "植物研究站", "基地的幼苗缺少能量。哪一項是綠色植物進行光合作用時需要的能量來源？",
     ["陽光", "泥土", "風聲", "月光反射的熱"], 0),
    ("💧", "水之迷宮", "實驗室地面有一灘水，過了一段時間變乾了。水主要去了哪裏？",
     ["變成泥土", "蒸發成水蒸氣，進入空氣", "消失得無影無蹤", "全部變成冰"], 1),
    ("🧲", "磁力救援", "機械人需要用磁鐵找回掉落的物品。哪一件最可能被普通磁鐵吸引？",
     ["木筷子", "塑膠尺", "鐵釘", "玻璃珠"], 2),
    ("💡", "光影實驗室", "手電筒、紙板和牆排成一直線。將不透明紙板移近手電筒，牆上的影子通常會怎樣改變？",
     ["完全消失", "變成彩虹", "變小", "變大"], 3),
    ("🔬", "終極實驗", "要公平比較陽光對幼苗生長的影響，以下哪個實驗設計最好？",
     ["兩盆同種幼苗，水量、泥土等相同，只改變光照", "一盆多水多光，另一盆少水少光", "用兩種不同植物且水量不同", "只觀察一盆植物一天"], 0),
]
SEATS = [str(i).zfill(2) for i in range(1, 18)]
DATA = Path.home() / ".science-quest"
DB = DATA / "classroom.sqlite3"
HOURS = 12

def esc(value):
    return html.escape(str(value), quote=True)

def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

@contextmanager
def connect():
    db = sqlite3.connect(DB, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()

def initialize():
    DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS accounts (id TEXT PRIMARY KEY, code_hash TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, account TEXT NOT NULL, csrf TEXT NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS answers (
            seat TEXT NOT NULL, mission INTEGER NOT NULL, choice INTEGER NOT NULL,
            reason TEXT NOT NULL, updated TEXT NOT NULL, PRIMARY KEY(seat, mission)
        );
        """)
        if db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 0:
            credentials = [(s, secrets.token_urlsafe(9)) for s in SEATS]
            credentials.append(("teacher", secrets.token_urlsafe(18)))
            db.executemany("INSERT INTO accounts VALUES (?,?)", [(a, digest(c)) for a,c in credentials])
            with (DATA / "credentials.txt").open("w", encoding="utf-8") as f:
                for a,c in credentials:
                    f.write(f"{a}: {c}\n")
            print("首次建立登入資料：", DATA / "credentials.txt")
        db.execute("DELETE FROM sessions WHERE expires < ?", (int(time.time()),))
    for file in (DB, DATA / "credentials.txt"):
        if file.exists():
            os.chmod(file, 0o600)

CSS = """
:root{color-scheme:light;--ink:#18344b;--blue:#1959a6;--mint:#d8f5e6;--muted:#526b7c}
*{box-sizing:border-box}body{margin:0;background:#eef5fa;font:18px/1.65 -apple-system,BlinkMacSystemFont,"PingFang TC","Noto Sans TC",sans-serif;color:var(--ink)}
header{background:#102c46;color:#fff;padding:18px max(20px,calc((100% - 1000px)/2));display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header strong{font-size:23px}header form{margin:0}header button{background:#254965;padding:10px 18px}
main{max-width:1000px;margin:auto;padding:24px 18px 60px}.hero{background:linear-gradient(125deg,#113e71,#146e75);border-radius:24px;padding:30px;color:white;margin-bottom:20px}
.hero h1{font-size:clamp(28px,4vw,42px);margin:0 0 8px}.hero p{margin:4px 0}.tag{font-size:13px;letter-spacing:2px;font-weight:700}
.panel{background:white;border:1px solid #dce7ee;border-radius:20px;padding:24px;margin:18px 0;box-shadow:0 8px 28px #1234560c}
h1,h2,h3{line-height:1.3}h2{margin:0 0 16px;font-size:26px}h3{font-size:19px}.muted{color:var(--muted);font-size:15px}
a{color:var(--blue)}button,.button{display:inline-block;border:0;border-radius:13px;background:var(--blue);color:white;font:inherit;font-weight:700;padding:14px 24px;cursor:pointer;text-decoration:none;min-height:48px}button:focus-visible,a:focus-visible,input:focus-visible,textarea:focus-visible,select:focus-visible{outline:3px solid #d48200;outline-offset:3px}
input:not([type=radio]),select,textarea{width:100%;font:inherit;font-size:18px;padding:12px;border:1px solid #91a9bd;border-radius:10px;background:white;color:var(--ink)}label{display:block;margin:12px 0 5px;font-weight:600}textarea{min-height:100px;resize:vertical}form{margin:12px 0}fieldset{border:0;margin:0;padding:0}legend{font-weight:700;margin-bottom:10px}
.option{display:flex;gap:13px;align-items:center;border:2px solid #dce7ee;padding:15px;border-radius:14px;margin:10px 0;cursor:pointer;background:#f8fbfd;min-height:62px}.option:has(input:checked){background:#e1f3ff;border-color:#1959a6}.option input{width:24px;height:24px;flex:none;accent-color:#1959a6}
.steps{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin:20px 0}.step{display:block;text-align:center;background:white;border:2px solid #d7e5ed;border-radius:14px;padding:9px 2px;text-decoration:none;color:var(--ink);font-size:13px;line-height:1.4}.step span{display:block;font-size:28px}.step.done{background:var(--mint);border-color:#78c7a2}.step.current{border-color:var(--blue);box-shadow:0 0 0 1px var(--blue)}
progress{width:100%;height:16px;accent-color:#16866b}.notice{border-left:5px solid #d87919;background:#fff2dd;padding:13px;border-radius:10px}.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}.stat{background:#fff;border:1px solid #dce7ee;border-radius:16px;padding:18px}.stat b{display:block;font-size:31px;color:#1959a6}
.tablewrap{overflow:auto}table{width:100%;border-collapse:collapse;min-width:620px}th,td{text-align:left;padding:12px;border-bottom:1px solid #dce7ee;vertical-align:top}th{background:#eaf2f8;font-size:15px}details{border-top:1px solid #dce7ee;padding:12px 0}summary{cursor:pointer;font-weight:700;min-height:44px}.answer{background:#f4f8fb;padding:12px;border-radius:12px;margin:10px 0}.good{color:#08754b}.bad{color:#a34d14}.row{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
@media(max-width:540px){main{padding:14px 10px}.panel,.hero{padding:18px}.stats{gap:6px}.stat{padding:9px;font-size:13px}.stat b{font-size:24px}.step span{font-size:23px}}
"""
def page(title, body, session=None):
    nav = ""
    if session:
        nav = f'<form method="post" action="/logout"><input type="hidden" name="csrf" value="{esc(session["csrf"])}"><button>登出</button></form>'
    return f"""<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(title)} · 科學探險隊</title><style>{CSS}</style></head><body><header><strong>🧪 科學探險隊</strong>{nav}</header><main>{body}</main></body></html>"""

def login_page(error=""):
    options = "".join(f'<option value="{s}">{s} 號</option>' for s in SEATS)
    note = f'<p class="notice" role="alert">{esc(error)}</p>' if error else ""
    return page("登入", f"""<section class="hero"><div class="tag">SCIENCE QUEST / MISSION 01—05</div><h1>科學基地等你來拯救！</h1><p>五個科學任務，收集五枚探險徽章。</p></section>
    <section class="panel"><h2>探險員登入</h2>{note}<form method="post" action="/login"><label for="account">你的座號／身分</label><select id="account" name="account" required><option value="">請選擇座號</option>{options}<option value="teacher">老師</option></select><label for="code">個人登入碼（由老師派發）</label><input id="code" name="code" type="password" autocapitalize="none" autocorrect="off" required maxlength="100"><p><button>進入科學基地 →</button></p></form><p class="muted">不需要學生姓名或電郵。每關提交後，答案會保存在老師電腦。</p></section>""")

def get_answers(seat):
    with connect() as db:
        return {r["mission"]:r for r in db.execute("SELECT * FROM answers WHERE seat=?", (seat,))}

def student_page(session, index=None, error=""):
    seat = session["account"]
    answers = get_answers(seat)
    count = len(answers)
    if index is None:
        index = next((i for i in range(len(MISSIONS)) if i not in answers), len(MISSIONS))
    steps = "".join(f'<a class="step {"done" if i in answers else ""} {"current" if i==index else ""}" href="/play?mission={i}"><span>{m[0]}</span>第 {i+1} 關{" ✓" if i in answers else ""}</a>' for i,m in enumerate(MISSIONS))
    body = f'<section class="hero"><div class="tag">探險員 {seat} 號</div><h1>基地修復進度 {count}/{len(MISSIONS)}</h1><progress value="{count}" max="{len(MISSIONS)}" aria-label="任務進度"></progress><p>每完成一關，就獲得一枚徽章！</p></section>{steps}'
    if index == len(MISSIONS):
        if count != len(MISSIONS):
            return student_page(session)
        score = sum(r["choice"] == MISSIONS[i][4] for i,r in answers.items())
        body += f'<section class="panel"><h2>🏆 任務全部完成！</h2><p>你收集了 5 枚徽章，答對 {score} / 5 題。</p><p>全部答案已保存在老師電腦。你可以點選上方關卡重新查看或修正答案。</p></section>'
        return page("完成任務", body, session)
    emoji, title, question, choices, _ = MISSIONS[index]
    old = answers.get(index)
    options = "".join(f'<label class="option"><input type="radio" name="choice" value="{n}" {"checked" if old and old["choice"]==n else ""} required><span>{chr(65+n)}. {esc(c)}</span></label>' for n,c in enumerate(choices))
    reason = esc(old["reason"] if old else "")
    notice = f'<p class="notice" role="alert">{esc(error)}</p>' if error else ""
    body += f"""<section class="panel"><div class="tag">MISSION {index+1:02d}</div><h2>{emoji} {esc(title)}</h2>{notice}<form method="post" action="/answer"><input type="hidden" name="csrf" value="{esc(session['csrf'])}"><input type="hidden" name="mission" value="{index}"><fieldset><legend>{esc(question)}</legend>{options}</fieldset><label for="reason">科學小筆記：為甚麼你這樣選？</label><textarea id="reason" name="reason" required maxlength="500" placeholder="用一兩句說明你的想法">{reason}</textarea><p class="muted">按下按鈕後才會儲存本關的答案。</p><button>儲存答案並繼續 →</button></form></section>"""
    return page(title, body, session)

def teacher_rows():
    with connect() as db:
        rows = list(db.execute("SELECT * FROM answers ORDER BY seat, mission"))
    return {s: [r for r in rows if r["seat"] == s] for s in SEATS}

def teacher_page(session):
    rows = teacher_rows()
    completed = sum(len(v)==len(MISSIONS) for v in rows.values())
    started = sum(bool(v) for v in rows.values())
    total = sum(map(len,rows.values()))
    table, details = [], []
    for s, values in rows.items():
        count = len(values)
        score = sum(r["choice"]==MISSIONS[r["mission"]][4] for r in values)
        status = "已完成" if count==len(MISSIONS) else "進行中" if count else "未開始"
        last = max((r["updated"] for r in values), default="—")
        table.append(f'<tr><td><a href="#seat-{s}">{s} 號</a></td><td>{status}</td><td>{count}/5</td><td>{score}/5</td><td>{esc(last)}</td></tr>')
        cards = []
        for i, m in enumerate(MISSIONS):
            r = next((r for r in values if r["mission"]==i),None)
            if not r:
                cards.append(f'<div class="answer">{m[0]} {esc(m[1])}：尚未作答</div>')
                continue
            correct = r["choice"]==m[4]
            result = '<b class="good">答對</b>' if correct else '<b class="bad">答錯</b>'
            cards.append(f'<div class="answer"><b>{m[0]} {esc(m[1])}</b> · {result}<p>{esc(m[2])}</p><p>學生答案：{esc(m[3][r["choice"]])}<br>正確答案：{esc(m[3][m[4]])}<br>學生筆記：{esc(r["reason"])}</p><span class="muted">{esc(r["updated"])}</span></div>')
        details.append(f'<details id="seat-{s}"><summary>{s} 號 · {status} · {count}/5 關 · {score}/5 分</summary>{"".join(cards)}</details>')
    body = f"""<section class="hero"><div class="tag">TEACHER CONTROL ROOM</div><h1>班級任務控制台</h1><p>17 位探險員 · 5 項任務 · 僅老師可查看答案</p></section>
    <section class="stats"><div class="stat">已開始<b>{started}/17</b></div><div class="stat">已完成<b>{completed}/17</b></div><div class="stat">已收答案<b>{total}/85</b></div></section>
    <section class="panel"><div class="row"><a class="button" href="/teacher">↻ 更新進度</a><a class="button" href="/export">下載 CSV</a></div><p class="muted">每題 1 分，滿分 5 分；未回答題目不計分。按更新進度可讀取最新資料。</p><div class="tablewrap"><table><thead><tr><th>座號</th><th>狀態</th><th>完成</th><th>分數</th><th>最後儲存（UTC）</th></tr></thead><tbody>{"".join(table)}</tbody></table></div></section>
    <section class="panel"><h2>逐位學生的答案及科學筆記</h2>{"".join(details)}</section>"""
    return page("老師控制台",body,session)

def csv_cell(value):
    value = str(value)
    if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t","\r","\n")):
        return "'" + value
    return value

def export_csv():
    stream=io.StringIO(newline="")
    writer=csv.writer(stream)
    writer.writerow(["座號","任務","問題","學生答案","正確答案","得分","科學筆記","儲存時間 UTC"])
    for s, rows in teacher_rows().items():
        for i,m in enumerate(MISSIONS):
            r=next((r for r in rows if r["mission"]==i),None)
            writer.writerow([s,m[1],m[2],m[3][r["choice"]] if r else "",m[3][m[4]],int(r["choice"]==m[4]) if r else "",csv_cell(r["reason"]) if r else "",r["updated"] if r else ""])
    return stream.getvalue().encode("utf-8-sig")

class Handler(BaseHTTPRequestHandler):
    def send_data(self,data,status=200,ctype="text/html; charset=utf-8",headers=None):
        if isinstance(data,str):
            data=data.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        for k,v in (headers or {}).items():
            self.send_header(k,v)
        self.end_headers()
        self.wfile.write(data)

    def redirect(self,path,headers=None):
        self.send_data("",303,headers={"Location":path,**(headers or {})})

    def session(self):
        cookie=SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie",""))
            token=cookie["sq"].value
        except (KeyError,ValueError):
            return None
        with connect() as db:
            return db.execute("SELECT * FROM sessions WHERE token=? AND expires>?",(digest(token),int(time.time()))).fetchone()

    def do_GET(self):
        url=urlsplit(self.path)
        s=self.session()
        if url.path=="/":
            if s:
                return self.redirect("/teacher" if s["account"]=="teacher" else "/play")
            return self.send_data(login_page())
        if url.path not in ("/play","/teacher","/export"):
            return self.send_data(page("找不到頁面",'<p>找不到頁面。 <a href="/">返回首頁</a></p>'),404)
        if not s:
            return self.redirect("/")
        if url.path=="/play" and s["account"] in SEATS:
            try:
                raw=parse_qs(url.query).get("mission",[None])[0]
                index=int(raw) if raw is not None else None
                if index is not None and not 0<=index<=len(MISSIONS):
                    raise ValueError()
            except ValueError:
                return self.redirect("/play")
            return self.send_data(student_page(s,index))
        if s["account"]=="teacher":
            if url.path=="/teacher":
                return self.send_data(teacher_page(s))
            if url.path=="/export":
                return self.send_data(export_csv(),ctype="text/csv; charset=utf-8",headers={"Content-Disposition":'attachment; filename="science-quest.csv"'})
        return self.send_data(page("沒有權限",'<p class="notice">沒有權限查看此頁面。</p><a href="/">返回首頁</a>',s),403)

    def do_POST(self):
        path=urlsplit(self.path).path
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=16000 or self.headers.get_content_type()!="application/x-www-form-urlencoded":
                raise ValueError()
            fields=parse_qs(self.rfile.read(length).decode("utf-8"),max_num_fields=10,keep_blank_values=True)
        except (ValueError,UnicodeError):
            return self.send_data("Invalid request",400,ctype="text/plain")
        def field(k):
            return fields.get(k,[""])[0]
        if path=="/login":
            account,code=field("account"),field("code").strip()
            with connect() as db:
                row=db.execute("SELECT code_hash FROM accounts WHERE id=?",(account,)).fetchone()
                if not row or not hmac.compare_digest(row[0],digest(code)):
                    return self.send_data(login_page("座號或登入碼不正確，請向老師確認。"),401)
                previous=self.session()
                if previous:
                    db.execute("DELETE FROM sessions WHERE token=?",(previous["token"],))
                token=secrets.token_urlsafe(32)
                db.execute("INSERT INTO sessions VALUES (?,?,?,?)",(digest(token),account,secrets.token_urlsafe(24),int(time.time())+HOURS*3600))
            return self.redirect("/teacher" if account=="teacher" else "/play",{"Set-Cookie":f"sq={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={HOURS*3600}"})
        s=self.session()
        if not s:
            return self.redirect("/")
        if not hmac.compare_digest(s["csrf"],field("csrf")):
            return self.send_data("Invalid session request",403,ctype="text/plain")
        if path=="/logout":
            with connect() as db:
                db.execute("DELETE FROM sessions WHERE token=?",(s["token"],))
            return self.redirect("/",{"Set-Cookie":"sq=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"})
        if path=="/answer" and s["account"] in SEATS:
            try:
                i,c=int(field("mission")),int(field("choice"))
                if not 0<=i<len(MISSIONS) or not 0<=c<len(MISSIONS[i][3]):
                    raise ValueError()
            except ValueError:
                return self.redirect("/play")
            reason=field("reason").strip()
            if not 1<=len(reason)<=500:
                return self.send_data(student_page(s,i,"請輸入 1 至 500 字的科學筆記。"),400)
            with connect() as db:
                db.execute("""INSERT INTO answers VALUES (?,?,?,?,strftime('%Y-%m-%d %H:%M:%S','now'))
                    ON CONFLICT(seat,mission) DO UPDATE SET choice=excluded.choice,reason=excluded.reason,updated=excluded.updated""",(s["account"],i,c,reason))
            return self.redirect("/play")
        return self.send_data("Forbidden",403,ctype="text/plain")

def main():
    global DATA,DB
    parser=argparse.ArgumentParser(description="科學探險隊：教室區域網絡伺服器")
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--host",default="0.0.0.0")
    parser.add_argument("--data",type=Path,default=DATA)
    args=parser.parse_args()
    DATA=args.data.expanduser().resolve()
    DB=DATA/"classroom.sqlite3"
    initialize()
    print("老師及學生登入碼：", DATA/"credentials.txt")
    print(f"老師電腦：http://localhost:{args.port}/")
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1",9))
            print(f"iPad 網址（確認與老師電腦同一網絡）：http://{sock.getsockname()[0]}:{args.port}/")
    except OSError:
        print("請查閱老師電腦的 Wi-Fi IPv4 位址，再使用 http://IP:連接埠/")
    print("僅限可信任的教室區域網絡。停止請按 Ctrl+C。")
    server=ThreadingHTTPServer((args.host,args.port),Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__=="__main__":
    main()
