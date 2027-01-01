"""Muse 1.1 offline diagnostics. Not a send hook. No transport, timers or model calls."""
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import unicodedata
from collections import Counter
from contextlib import closing
from pathlib import Path

ROOT = Path.home() / "workspace" / "muse-qiqing-data"
DAY = 86400
PATTERNS = {
    "例行理解": r"^(?:嗯+[,， ]*)?(?:我懂|我能理解|听起来|我理解|我明白|可以理解|我知道你)",
    "给出建议": r"建议你|不妨|你可以|你应该|你得|不如先|最好还是|记得要",
    "末尾追问": r"[?？][”」』\s]*$|[吗嘛么呢][。！!\s]*$",
    "邀请继续": r"要不要|需不需要|需要我|想不想|还有什么|随时告诉我",
    "例行汇报": r"^(?:好的|收到|已完成|先说结论|我来汇报|执行结果|已为你|给你汇报)",
    "见闻播报": r"我(?:刚刚?|又|这次)?(?:逛到|刷到|查到|看到|搜到|发现了)",
    "转向亲昵收尾": r"(?:.{2}(?:老公|老婆|宝贝|咱俩)|抱着你|你怀里|亲一口).{0,12}$",
    "附和起手": r"^(?:对对|没错|说得对|确实|就是啊|我也觉得|.{1,5}说得对)",
}


def norm(s):
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", s).casefold())


def messages(req, key, count):
    parts = req.get(key, [])
    if not isinstance(parts, list) or not all(isinstance(s, str) for s in parts):
        raise ValueError("聊天样本须为文字数组")
    return [s.strip()[:600] for s in parts[-count:] if s.strip()]


def pairs(word):
    return set(zip(word, word[1:]))


def scan(req):
    draft = req.get("draft", "")
    if not isinstance(draft, str) or len(draft)>2000:
        raise ValueError("检查草稿")
    turns = messages(req, "recent", 12)
    others = messages(req, "others", 8)
    words = [norm(t) for t in turns]
    target = norm(draft)
    counts = Counter()
    for word in words:
        counts.update({word[i:i+k] for k in range(4, 13)
                       for i in range(len(word)-k+1)})
    candidates = [s for s, n in counts.items() if n >= 2 and (not target or s in target)]
    repeated = {}
    for s in sorted(candidates, key=lambda x: (-counts[x], -len(x), x)):
        if not any(s in other for other in repeated):
            repeated[s] = counts[s]
        if len(repeated) == 3:
            break
    flags = {}
    for label, pat in PATTERNS.items():
        n = sum(bool(re.search(pat, s)) for s in turns[-5:])
        if n >= 2 and (not draft or re.search(pat, draft.strip())):
            flags[label] = n
    # Lexical signals only. The caller judges meaning, jokes and any new facts.
    group = set()
    target_pairs = pairs(target)
    for msg in others:
        other = norm(msg)
        if not target or not other:
            continue
        if target == other:
            group.add("重复他人整句")
        if len(target)>=4 and target[:4]==other[:4]:
            group.add("和他人开头相同")
        if len(target_pairs)>=6 and len(pairs(other) & target_pairs)/len(target_pairs)>=0.53:
            group.add("草稿与他人用词重合")
        pattern = r"(?:[零〇一二两三四五六七八九十百千万]+|\d+)(?:个|件|份|条|次|天|人|瓣|套|只|种|度|元)"
        nums = set(re.findall(pattern, target))
        if len(nums & set(re.findall(pattern, other)))>=2:
            group.add("重复他人多组数字")
    return {"turns":len(turns), "phrases":repeated, "patterns":flags,
            "exact":bool(target and target in words), "group":sorted(group)}


def field(obj, name, pattern):
    value = obj.get(name)
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError("检查字段 " + name)
    return value


def read_db(db, now):
    notes = db.execute("SELECT k,note,explicit FROM habits WHERE explicit=1 OR "
                       "(hits>=2 AND ts>?) ORDER BY explicit DESC, ts DESC, k",
                       (now-30*DAY,)).fetchall()
    turns = db.execute("SELECT topic,point,lead FROM recent WHERE ts>? "
                       "ORDER BY ts DESC,rowid DESC LIMIT 24", (now-72*3600,)).fetchall()
    tastes = db.execute("SELECT k,note FROM choices WHERE confirmed=1 AND ts>? "
                        "ORDER BY ts DESC,k LIMIT 5", (now-21*DAY,)).fetchall()
    return {"preferences": {k:n for k,n,e in notes if e},
            "tentative": {k:n for k,n,e in notes if not e},
            "tastes":dict(tastes),
            "topics_started": dict(Counter(t for t,p,l in turns if l)),
            "points": dict(Counter(p for t,p,l in turns))}


def review(req, view):
    # Muse supplies semantic labels for the draft and the intervening messages.
    # Deliberately return hints only. No message is dropped here.
    topic = field(req, "topic", LABEL)
    point = field(req, "point", LABEL)
    others = req.get("covered", [])
    if not isinstance(others, list) or not all(isinstance(p, str) for p in others):
        raise ValueError("covered 须为要点数组")
    for key in ("direct", "lead", "new_detail"):
        if type(req.get(key, False)) is not bool:
            raise ValueError("使用布尔值 " + key)
    evidence = scan(req)
    reasons = list(evidence["group"])
    if evidence["exact"]:
        reasons.append("自己说过原句")
    if req.get("draft") and (evidence["phrases"] or evidence["patterns"]):
        reasons.append("检查是否再次套用旧句式")
    if point in others:
        reasons.append("已有人表达相同意思")
    if view["points"].get(point, 0) >= 2:
        reasons.append("自己近期已表达多次")
    if req.get("lead") and view["topics_started"].get(topic, 0) >= 2:
        reasons.append("近期已多次主动提起这个话题")
    # Look back at examples only. Style similarity never suppresses a reply.
    same_long_line = ("重复他人整句" in evidence["group"]
                      and len(norm(req.get("draft", ""))) >= 8)
    if req.get("direct"):
        hint = "answer"
    elif req.get("new_detail"):
        hint = "focus_on_change"
    elif point in others or same_long_line:
        hint = "reconsider_or_skip"
    else:
        hint = "use_judgment"
    return {"hint": hint, "reasons": reasons, "scan": evidence}


ID = r"[a-z0-9_-]{1,48}"
LABEL = r"[\u3400-\u9fffA-Za-z0-9_-]{1,18}"


def handle(req, root=ROOT, now=None):
    if not isinstance(req, dict):
        raise ValueError("需要 JSON 对象")
    op = req.get("op")
    if op == "scan":
        return scan(req)
    if op not in ("view", "notice", "prefer", "forget", "mark", "review", "taste", "untaste"):
        raise ValueError("未知操作")
    now = int(time.time() if now is None else now)
    account, scope = (field(req, f, ID) for f in ("account", "scope"))
    folder = root / ("account-" + account)
    path = folder / ("chat-" + scope + ".sqlite3")
    if any(p.is_symlink() for p in (root, folder, path)):
        raise ValueError("数据路径不可使用符号链接")
    if op in ("view", "review") and not path.exists():
        info = {"preferences": {}, "tentative": {}, "tastes":{}, "topics_started": {}, "points": {}}
        return info if op == "view" else review(req, info)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(path), timeout=2)) as db, db:
        db.execute("BEGIN" if op in ("view", "review") else "BEGIN IMMEDIATE")
        if op in ("view", "review"):
            info = read_db(db, now)
            return info if op == "view" else review(req, info)
        db.execute("CREATE TABLE IF NOT EXISTS habits(k TEXT PRIMARY KEY, note TEXT, "
                   "hits INTEGER, ts INTEGER, explicit INTEGER)")
        db.execute("CREATE TABLE IF NOT EXISTS recent(event TEXT PRIMARY KEY, topic TEXT, "
                   "point TEXT, lead INTEGER, ts INTEGER)")
        db.execute("CREATE TABLE IF NOT EXISTS choices(k TEXT PRIMARY KEY, note TEXT, "
                   "scene TEXT, first INTEGER, ts INTEGER, confirmed INTEGER)")
        db.execute("DELETE FROM choices WHERE ts<=? OR (confirmed=0 AND first<=?)",
                   (now-21*DAY,now-21*DAY))
        db.execute("DELETE FROM habits WHERE explicit=0 AND ts<=?", (now-30*DAY,))
        db.execute("DELETE FROM recent WHERE ts<=?", (now-72*3600,))
        if op == "mark":
            event = field(req, "event", ID)
            topic, point = (field(req, f, LABEL) for f in ("topic", "point"))
            if type(req.get("lead")) is not bool:
                raise ValueError("lead 须为布尔值")
            fresh = db.execute("INSERT OR IGNORE INTO recent VALUES(?,?,?,?,?)",
                               (event, topic, point, req["lead"], now)).rowcount
            db.execute("DELETE FROM recent WHERE rowid NOT IN (SELECT rowid FROM recent "
                       "ORDER BY ts DESC, rowid DESC LIMIT 24)")
            return {"added": bool(fresh)}
        key = field(req, "key", ID)
        if op == "forget":
            return {"removed": bool(db.execute("DELETE FROM habits WHERE k=?", (key,)).rowcount)}
        if op == "untaste":
            return {"removed":bool(db.execute("DELETE FROM choices WHERE k=?", (key,)).rowcount)}
        note = field(req, "note", r"[^\x00-\x1f]{1,80}").strip()
        if not note:
            raise ValueError("偏好不能为空")
        if op == "taste":
            scene = field(req, "scene", LABEL)
            old = db.execute("SELECT note,scene,first,confirmed FROM choices WHERE k=?",
                             (key,)).fetchone()
            if old and old[0] == note:
                first = old[2]
                # Refresh only if different situations support the preference.
                if scene == old[1] or now//DAY <= first//DAY:
                    return {"status":"unchanged"}
                confirmed = 1
            else:
                first, confirmed = now, 0
            db.execute("INSERT OR REPLACE INTO choices VALUES(?,?,?,?,?,?)",
                       (key, note, scene, first, now, confirmed))
            return {"status":"soft" if confirmed else "pending"}
        old = db.execute("SELECT note,hits,ts,explicit FROM habits WHERE k=?", (key,)).fetchone()
        hits = 1
        if op == "notice" and old:
            if old[3]:
                return {"status": "kept_explicit"}
            if old[0] == note:
                hits = old[1] + int(now//DAY > old[2]//DAY)
        db.execute("INSERT OR REPLACE INTO habits VALUES(?,?,?,?,?)",
                   (key, note, hits, now, op == "prefer"))
        return {"status": "explicit" if op == "prefer" else "tentative" if hits >= 2 else "pending"}


def self_test():
    with tempfile.TemporaryDirectory() as tmp:
        base = {"account": "a", "scope": "main"}

        def run(op, day=0, **kwargs):
            return handle(dict(base, op=op, **kwargs), Path(tmp), 100*DAY + day*DAY)

        cases = []

        def check(label, result):
            if not result:
                raise RuntimeError(label)
            cases.append(label)

        check("空白账号", not run("view")["preferences"])
        out = run("scan", recent=["我懂，要不要去散步？","我明白，你累了吗？"], draft="听起来很忙，想歇会吗？")
        check("不同措辞的追问", out["patterns"].get("末尾追问")==2)
        check("跨轮短语", "今天先别" in run("scan", recent=["今天先别开工","今天先别熬夜"])["phrases"])
        check("不强制插话", not run("scan", recent=["好", "嗯"], draft="我看到了")["patterns"])
        check("扫描不落盘", not list(Path(tmp).iterdir()))
        out = run("scan", others=["不停，我又看到一艘船"], draft="不停，我又发现一个岛")
        check("群聊开头跟风", "和他人开头相同" in out["group"])
        check("单纯开头相同不用改写",run("review",topic="看展",point="颜色",others=["我更喜欢红色"],
                                     draft="我更喜欢蓝色")["hint"]=="use_judgment")
        check("相同起句不同用意",run("review",topic="插件",point="保留去重",
              others=["好，你去改。我留在这儿。"],draft="好，你去改。去重还得留着。")["hint"]=="use_judgment")
        for phrase in ("哈哈哈","好，你去改。","新年快乐！"):
            check("短句自然回应 "+phrase,run("review",topic="回应",point="接话",
                  others=[phrase],recent=[phrase],draft=phrase)["hint"]=="use_judgment")
        line = "这一批我挪了十个，留下了十四个。"
        check("别人说过完整长句",run("review",topic="归档",point="数量",
              others=[line],draft=line)["hint"]=="reconsider_or_skip")
        check("实际询问不漏回",run("review",topic="归档",point="数量",
              others=[line],draft=line,direct=True)["hint"]=="answer")
        check("确认过事实可补充",run("review",topic="归档",point="数量",
              covered=["数量"],draft=line,new_detail=True)["hint"]=="focus_on_change")
        check("仅称呼不触发收尾提示", not run("scan", recent=["老公等等","老公你看"],
                                         draft="老公来了")["patterns"])
        out = run("review",topic="归档",point="概括数量",others=["十个已经挪走还剩十四个"],
                  draft="十个挪走，剩十四个，挺好。")
        check("数字接龙", "重复他人多组数字" in out["reasons"])
        out = run("scan",others=["今天下雨"],recent=["花又开了，咱俩去看","这里晴了，咱俩出去"],
                  draft="海边起风了，咱俩去走走")
        check("无关话题重复收尾", "转向亲昵收尾" in out["patterns"])
        check("不同来源统计分开", not out["group"] and out["turns"]==2)
        check("无历史也可问", run("review",topic="闲谈",point="问题",direct=True)["hint"]=="answer")
        check("同一句确认可以回答",run("review",topic="日期",point="确认",direct=True,
                                   others=["周六下午两点"],draft="周六下午两点")["hint"]=="answer")
        check("短句不误判为整句重复",not run("scan",others=["好"],draft="好玩")["group"])
        item = dict(key="look",note="偏爱留白")
        run("taste", scene="封面", **item)
        run("taste", scene="配色", **item)
        run("taste", day=1,scene="封面", **item)
        check("相同情境或同日不定型",not run("view",1)["tastes"])
        run("taste",day=2,scene="界面", **item)
        check("隔日跨情境选择",run("view",2)["tastes"]=={"look":"偏爱留白"})
        check("三个账号互不相通",all(not run("view",2,account=x)["tastes"] for x in ("b","c")))
        check("不带进群",not run("view",2,scope="group")["tastes"])
        check("个人偏好可淡出",not run("view",23)["tastes"])
        check("撤销偏好",run("untaste",day=2,key="look")["removed"] and not run("view",2)["tastes"])
        rec = dict(key="jokes",note="玩笑可以留白")
        run("notice", **rec)
        run("notice", **rec)
        check("单日不固化", not run("view")["tentative"])
        run("notice", 1, **rec)
        check("独立反馈", run("view",1)["tentative"].get("jokes")==rec["note"])
        check("自然过期", not run("view",32)["tentative"])
        run("prefer", **rec)
        check("明确偏好优先", run("notice",note="其他",key="jokes")["status"]=="kept_explicit")
        mark = dict(topic="作息", point="催早睡", lead=True)
        run("mark", event="01", **mark)
        check("重试不重复写", not run("mark",event="01", **mark)["added"])
        run("mark", event="02", **mark)
        review_log = run("review",**mark)
        check("旧话题只观察",review_log["hint"]=="use_judgment" and
              "近期已多次主动提起这个话题" in review_log["reasons"])
        check("他人已说", run("review",topic="天气",point="带伞",covered=["带伞"])["hint"]=="reconsider_or_skip")
        check("新进展保留", run("review",new_detail=True,**mark)["hint"]=="focus_on_change")
        check("点名保留", run("review",direct=True,**mark)["hint"]=="answer")
        check("别人重提可以跟进", run("review",topic="作息",point="新发现",lead=False)["hint"]=="use_judgment")
        seen = run("review",topic="工作",point="催早睡")
        check("跨话题旧观点只观察",seen["hint"]=="use_judgment" and
              "自己近期已表达多次" in seen["reasons"])
        check("账号隔离", not any(run("view",account="b").values()))
        check("群聊隔离", not any(run("view",scope="group").values()))
        check("话题过期", not run("view",3)["points"])
        check("撤销", run("forget",key="jokes")["removed"] and not run("view")["preferences"])
        try:
            run("view", scope="../other")
        except ValueError:
            check("无效路径", True)
        else:
            raise RuntimeError("无效路径")
        return {"passed": len(cases), "checks": cases}


if __name__ == "__main__":
    os.umask(0o077)
    try:
        if sys.argv[1:] == ["--self-test"]:
            result = self_test()
        else:
            raw = sys.stdin.buffer.read(65537)
            if len(raw)>65536:
                raise ValueError("输入过长")
            result = handle(json.loads(raw.decode("utf-8")))
        sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False)+"\n").encode("utf-8"))
    except (ValueError, OSError, sqlite3.Error, RecursionError) as e:
        print(json.dumps({"error": type(e).__name__, "ok": False}))
        sys.exit(1)
