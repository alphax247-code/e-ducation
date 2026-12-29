import time

from app import jobs


def thread(u, **kw):
    r = u.post("/forum/threads", {"category": "study", "title": "How do you plan revision?", "body": "I split topics by difficulty.", **kw})
    assert r.status_code == 201, r.json
    return r.json["id"]


def test_forum_cites_members_and_outsiders(make, app):
    a, b = make("a@x.com", "Ana Silva"), make("b@x.com", "Bruno")
    tid = thread(a)
    r = b.post(f"/forum/threads/{tid}/posts", {"body": "I agree, and Prof. Mondlane says so too.", "quote_post_id": 1,
        "citations": [{"kind": "member", "user_id": a.id, "quote": "split topics"},
                      {"kind": "external", "name": "Prof. Mondlane", "detail": "University lecturer", "quote": "Spacing beats cramming.", "source_url": "https://example.org/talk"}]})
    assert r.status_code == 201, r.json
    t = make("anon@x.com").c.get(f"/api/forum/threads/{tid}").json          # reading needs no account
    post = t["posts"][1]
    assert post["quote_text"].startswith("I split") and post["quote_author"] == "Ana Silva"
    assert {c["kind"] for c in post["citations"]} == {"member", "external"}
    assert any(n["kind"] == "forum_cited" for n in a.get("/notifications").json)
    # guests cannot post, bad links are rejected
    guest = app.test_client()
    assert guest.post(f"/api/forum/threads/{tid}/posts", json={"body": "hi there"}, headers={"X-EDU": "1"}).status_code == 401
    bad = b.post(f"/forum/threads/{tid}/posts", {"body": "link test", "citations": [{"kind": "external", "name": "Eve", "source_url": "javascript:alert(1)"}]})
    assert bad.status_code == 400
    assert b.post(f"/forum/threads/{tid}/posts", {"body": "ghost cite", "citations": [{"kind": "member", "user_id": 9999}]}).status_code == 400


def test_forum_retry_dedupe_rate_limit_and_search(make, app):
    a = make("a@x.com", "Ana Silva")
    tid = thread(a)
    for _ in range(2):
        assert a.post(f"/forum/threads/{tid}/posts", {"body": "same message", "nonce": "n1"}).status_code == 201
    assert a.get(f"/forum/threads/{tid}").json["thread"]["post_count"] == 2
    codes = [a.post(f"/forum/threads/{tid}/posts", {"body": f"msg {i}"}).status_code for i in range(10)]
    assert 429 in codes
    assert [m["name"] for m in make("c@x.com", "Carla").get("/forum/members?q=An").json] == ["Ana Silva"]
    assert a.get("/forum/threads?q=revision").json["threads"][0]["id"] == tid
    assert a.get("/forum/threads?category=nope").status_code == 404


def test_moderation(make, app, staff):
    a, b = make("a@x.com", "Ana"), make("b@x.com", "Bruno")
    tid = thread(a)
    pid = b.post(f"/forum/threads/{tid}/posts", {"body": "something rude"}).json["id"]
    assert a.post(f"/forum/posts/{pid}/report", {"reason": "abusive"}).status_code == 200
    s = staff("support")
    rep = s.get("/staff/forum/reports").json
    assert rep[0]["post_id"] == pid
    assert s.post(f"/staff/forum/posts/{pid}/hide", {"note": "abuse"}).status_code == 200
    shown = [p for p in a.get(f"/forum/threads/{tid}").json["posts"] if p["id"] == pid][0]
    assert shown["hidden"] == 1 and shown["body"] == ""
    s.post(f"/staff/forum/threads/{tid}/flags", {"locked": True})
    assert a.post(f"/forum/threads/{tid}/posts", {"body": "after lock"}).status_code == 409
    assert b.post(f"/staff/forum/threads/{tid}/flags", {"locked": False}).status_code in (401, 403)


def test_announcements(make, app, staff):
    assert staff("tech").post("/staff/announcements", {"title": "Maintenance", "body": "Short downtime tonight."}).status_code == 403
    s = staff("management")
    assert s.post("/staff/announcements", {"title": "Welcome", "body": "New forum and planner are live.", "pinned": True}).status_code == 201
    s.post("/staff/announcements", {"title": "So portugues", "body": "Mensagem apenas em portugues.", "language": "pt"})
    c = app.test_client()
    assert [a["title"] for a in c.get("/api/announcements?lang=en").json] == ["Welcome"]
    assert len(c.get("/api/announcements?lang=pt").json) == 2


def test_live_chat_guest_and_staff_flow(make, app, staff):
    c = app.test_client()
    H = {"X-EDU": "1"}
    r = c.post("/api/chat/start", json={"name": "Visitor", "contact": "v@x.com", "topic": "payments", "message": "My payment is pending"}, headers=H)
    assert r.status_code == 201
    tok = r.json["token"]
    first = c.get(f"/api/chat/{tok}").json
    assert first["status"] == "waiting" and [m["body"] for m in first["messages"]][-1] == "sys:offline"
    s = staff("support")
    assert s.get("/staff/chats").json["agents_online"] == 1          # polling is the heartbeat
    cid = s.get("/staff/chats").json["chats"][0]["id"]
    assert s.post(f"/staff/chats/{cid}/send", {"body": "too early"}).status_code == 409
    assert s.post(f"/staff/chats/{cid}/claim").status_code == 200
    assert s.post(f"/staff/chats/{cid}/send", {"body": "Hello, checking now.", "nonce": "a"}).status_code == 200
    s.post(f"/staff/chats/{cid}/send", {"body": "Hello, checking now.", "nonce": "a"})
    view = c.get(f"/api/chat/{tok}").json
    assert view["status"] == "active" and [m["sender"] for m in view["messages"]].count("staff") == 1
    newer = c.get(f"/api/chat/{tok}?after={view['messages'][-1]['id']}").json
    assert newer["messages"] == []
    assert c.post(f"/api/chat/{tok}/send", json={"body": "thanks"}, headers=H).status_code == 200
    assert s.post(f"/staff/chats/{cid}/ticket").status_code == 409     # guests cannot get tickets
    s.post(f"/staff/chats/{cid}/close")
    assert c.post(f"/api/chat/{tok}/send", json={"body": "more"}, headers=H).status_code == 409
    assert c.post(f"/api/chat/{tok}/rate", json={"rating": 5}, headers=H).status_code == 200
    assert c.get("/api/chat/not-a-token").status_code == 404


def test_member_chat_becomes_ticket_and_idle_chats_close(make, app, staff):
    u = make("m@x.com", "Maria")
    tok = u.post("/chat/start", {"topic": "account", "message": "I cannot see my credits"}).json["token"]
    assert u.post("/chat/start", {"message": "again please"}).json["resumed"] is True
    s = staff("support")
    cid = s.get("/staff/chats").json["chats"][0]["id"]
    s.post(f"/staff/chats/{cid}/claim")
    t = s.post(f"/staff/chats/{cid}/ticket")
    assert t.status_code == 200
    assert any(x["id"] == t.json["ticket_id"] for x in u.get("/help").json["tickets"])
    u2 = make("n@x.com", "Nuno")
    u2.post("/chat/start", {"message": "anyone there?"})
    with app.app_context():
        jobs.tidy_chats(int(time.time()) + 25 * 3600)
    assert s.get("/staff/chats").json["chats"] == []
