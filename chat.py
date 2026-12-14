"""
ChatApp - WhatsApp-like web app (Flask + Socket.IO + WebRTC)
Features: real-time chat, image sharing, voice calls, video calls, delete message
"""
import time
import itertools
from flask import Flask, request
from flask_socketio import SocketIO, emit

app = Flask(__name__)
sio = SocketIO(app, cors_allowed_origins="*", max_http_buffer_size=10_000_000)

users = {}   # socket id -> username
owners = {}  # message id -> (sender, receiver)
counter = itertools.count(1)


def sid_of(name):
    for s, n in users.items():
        if n == name:
            return s
    return None


@sio.on("join")
def join(name):
    name = (name or "").strip()[:20]
    if not name or name in users.values():
        emit("join_error", "Name is empty or already taken")
        return
    users[request.sid] = name
    emit("joined", name)
    sio.emit("users", sorted(users.values()))


@sio.on("disconnect")
def disconnect():
    users.pop(request.sid, None)
    sio.emit("users", sorted(users.values()))


@sio.on("msg")
def msg(d):
    me = users.get(request.sid)
    if not me:
        return
    image = d.get("image")
    if image and (not str(image).startswith("data:image/") or len(image) > 8_000_000):
        image = None
    mid = next(counter)
    pkt = {
        "id": mid,
        "from": me,
        "to": d.get("to", "all"),
        "text": str(d.get("text", ""))[:2000],
        "image": image,
        "time": time.strftime("%H:%M"),
    }
    owners[mid] = (me, pkt["to"])
    if pkt["to"] == "all":
        sio.emit("msg", pkt)
    else:
        target = sid_of(pkt["to"])
        if target:
            emit("msg", pkt, to=target)
            emit("msg", pkt)


@sio.on("delete")
def delete(d):
    me = users.get(request.sid)
    mid = d.get("id") if isinstance(d, dict) else None
    info = owners.get(mid)
    if not me or not info:
        return
    sender, receiver = info
    # group: anyone can delete; private chat: only the two people in it
    if not (receiver == "all" or me == sender or me == receiver):
        return
    owners.pop(mid)
    pkt = {"id": mid}
    if receiver == "all":
        sio.emit("deleted", pkt)
    else:
        for name in (sender, receiver):
            target = sid_of(name)
            if target:
                emit("deleted", pkt, to=target)


@sio.on("signal")
def signal(d):
    me = users.get(request.sid)
    target = sid_of(d.get("to"))
    if me and target:
        d["from"] = me
        emit("signal", d, to=target)


@app.route("/")
def index():
    return PAGE


PAGE = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ChatApp</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.5/socket.io.min.js"></script>
<style>
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,sans-serif;background:#ece5dd;height:100vh}
#login{display:flex;flex-direction:column;gap:10px;align-items:center;justify-content:center;height:100vh}
#login input,#login button{padding:12px;font-size:16px;border-radius:8px;border:1px solid #ccc}
#login button{background:#128c7e;color:#fff;border:0;cursor:pointer}
#app{display:none;height:100vh}
#side{width:260px;background:#fff;border-right:1px solid #ddd;overflow-y:auto}
#side h3{margin:0;padding:14px;background:#075e54;color:#fff;font-size:16px}
.u{padding:14px;border-bottom:1px solid #eee;cursor:pointer}
.u:hover,.u.sel{background:#e7f6f3}
.dot{display:inline-block;width:9px;height:9px;background:#25d366;border-radius:50%;margin-right:8px}
.badge{background:#25d366;color:#fff;border-radius:10px;padding:1px 7px;font-size:12px;float:right}
#main{flex:1;display:flex;flex-direction:column;min-width:0}
#head{background:#075e54;color:#fff;padding:12px 14px;display:flex;align-items:center;gap:8px}
#head span{flex:1;font-weight:600}
#head button{background:#128c7e;color:#fff;border:0;border-radius:6px;padding:7px 11px;cursor:pointer;font-size:15px}
#msgs{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:6px}
.m{max-width:70%;padding:7px 10px;border-radius:8px;background:#fff;align-self:flex-start;word-wrap:break-word}
.m.me{background:#dcf8c6;align-self:flex-end}
.m b{display:block;font-size:12px;color:#128c7e}
.m img{max-width:100%;border-radius:6px;display:block;margin:4px 0}
.m i{font-size:11px;color:#888;display:block;text-align:right}
.del{cursor:pointer;margin-left:8px;font-style:normal;font-size:14px}
#bar{display:flex;gap:6px;padding:8px;background:#f0f0f0}
#bar input[type=text]{flex:1;padding:11px;border-radius:20px;border:1px solid #ccc;font-size:15px}
#bar button,#bar label{background:#128c7e;color:#fff;border:0;border-radius:50%;width:42px;height:42px;display:flex;align-items:center;justify-content:center;cursor:pointer;font-size:18px}
#call{display:none;position:fixed;inset:0;background:#111;z-index:9;flex-direction:column;align-items:center;justify-content:center}
#remote{width:100%;max-height:80vh;background:#000}
#local{position:absolute;right:14px;bottom:90px;width:130px;border-radius:8px;border:2px solid #fff}
#call p{color:#fff}
#hang{background:#e53935;color:#fff;border:0;border-radius:30px;padding:12px 28px;font-size:16px;cursor:pointer}
@media(max-width:640px){#side{width:110px}.u{padding:10px;font-size:13px}}
</style>
</head>
<body>
<div id="login">
  <h2>Welcome to ChatApp</h2>
  <input id="nm" placeholder="Enter your name" maxlength="20">
  <button onclick="doJoin()">Join</button>
  <small id="err" style="color:red"></small>
</div>

<div id="app" style="display:none">
  <div id="side"><h3 id="me"></h3><div id="list"></div></div>
  <div id="main">
    <div id="head"><span id="title">Everyone (group)</span>
      <button onclick="startCall(false)" title="Voice call">📞</button>
      <button onclick="startCall(true)" title="Video call">🎥</button>
    </div>
    <div id="msgs"></div>
    <div id="bar">
      <label for="file">📷</label><input id="file" type="file" accept="image/*" hidden>
      <input id="txt" type="text" placeholder="Type a message...">
      <button onclick="sendText()">➤</button>
    </div>
  </div>
</div>

<div id="call">
  <video id="remote" autoplay playsinline></video>
  <video id="local" autoplay playsinline muted></video>
  <p id="cstat">Calling...</p>
  <button id="hang" onclick="endCall(true)">End call</button>
</div>

<script>
const socket = io();
let myName = "", cur = "all", online = [], chats = {all: []}, unread = {};
let pc = null, localStream = null, peer = null, pendingIce = [];
const $ = id => document.getElementById(id);
const GROUP = "Everyone (group)";

function doJoin(){ socket.emit("join", $("nm").value); }
$("nm").addEventListener("keydown", e => { if(e.key==="Enter") doJoin(); });
socket.on("join_error", m => $("err").textContent = m);
socket.on("joined", n => {
  myName = n; $("login").style.display="none"; $("app").style.display="flex";
  $("me").textContent = "👤 " + n; render();
});
socket.on("users", l => { online = l.filter(n => n !== myName); renderList(); });

function renderList(){
  const L = $("list"); L.innerHTML = "";
  const mk = (key, label) => {
    const d = document.createElement("div");
    d.className = "u" + (cur===key ? " sel" : "");
    const dot = document.createElement("span"); dot.className = "dot";
    d.append(dot, label);
    if(unread[key]){ const b = document.createElement("span"); b.className="badge"; b.textContent=unread[key]; d.append(b); }
    d.onclick = () => { cur = key; unread[key] = 0; $("title").textContent = key==="all" ? GROUP : key; render(); };
    L.append(d);
  };
  mk("all", GROUP);
  online.forEach(n => mk(n, n));
}

function render(){
  renderList();
  const box = $("msgs"); box.innerHTML = "";
  (chats[cur] || []).forEach(m => {
    const d = document.createElement("div");
    d.className = "m" + (m.from === myName ? " me" : "");
    if(m.from !== myName){ const b = document.createElement("b"); b.textContent = m.from; d.append(b); }
    if(m.image){ const im = document.createElement("img"); im.src = m.image; d.append(im); }
    if(m.text){ const t = document.createElement("div"); t.textContent = m.text; d.append(t); }
    const tm = document.createElement("i"); tm.textContent = m.time;
    const x = document.createElement("span");
    x.className = "del"; x.textContent = "🗑"; x.title = "Delete message";
    x.onclick = () => { if(confirm("Delete this message for everyone?")) socket.emit("delete", {id: m.id}); };
    tm.append(x);
    d.append(tm);
    box.append(d);
  });
  box.scrollTop = box.scrollHeight;
}

socket.on("msg", m => {
  const key = m.to === "all" ? "all" : (m.from === myName ? m.to : m.from);
  (chats[key] = chats[key] || []).push(m);
  if(key !== cur) unread[key] = (unread[key]||0) + 1;
  render();
});

socket.on("deleted", d => {
  for(const k in chats){ chats[k] = chats[k].filter(m => m.id !== d.id); }
  render();
});

function sendText(){
  const t = $("txt").value.trim(); if(!t) return;
  socket.emit("msg", {to: cur, text: t}); $("txt").value = "";
}
$("txt").addEventListener("keydown", e => { if(e.key==="Enter") sendText(); });

$("file").addEventListener("change", e => {
  const f = e.target.files[0]; if(!f) return;
  if(f.size > 5_000_000){ alert("Image must be smaller than 5MB"); return; }
  const r = new FileReader();
  r.onload = () => socket.emit("msg", {to: cur, image: r.result});
  r.readAsDataURL(f); e.target.value = "";
});

const ICE = {iceServers: [{urls: "stun:stun.l.google.com:19302"}]};

function makePC(){
  pc = new RTCPeerConnection(ICE);
  pc.onicecandidate = e => e.candidate && socket.emit("signal", {to: peer, type: "ice", candidate: e.candidate});
  pc.ontrack = e => { $("remote").srcObject = e.streams[0]; $("cstat").textContent = "Call in progress"; };
  pc.onconnectionstatechange = () => { if(["failed","closed"].includes(pc.connectionState)) endCall(false); };
}
async function getMedia(video){
  localStream = await navigator.mediaDevices.getUserMedia({audio: true, video: video});
  $("local").srcObject = localStream;
  $("local").style.display = video ? "block" : "none";
  localStream.getTracks().forEach(t => pc.addTrack(t, localStream));
  $("call").style.display = "flex";
}
async function startCall(video){
  if(cur === "all"){ alert("Select a user first"); return; }
  if(pc) return;
  peer = cur; makePC();
  try { await getMedia(video); }
  catch(e){ alert("Allow camera/microphone access (needs HTTPS or localhost)"); endCall(false); return; }
  const offer = await pc.createOffer(); await pc.setLocalDescription(offer);
  socket.emit("signal", {to: peer, type: "offer", sdp: offer, video: video});
  $("cstat").textContent = "Calling " + peer + "...";
}
socket.on("signal", async d => {
  if(d.type === "offer"){
    if(pc){ socket.emit("signal", {to: d.from, type: "end"}); return; }
    const kind = d.video ? "video" : "voice";
    if(!confirm(d.from + " is calling you (" + kind + " call). Answer?")){
      socket.emit("signal", {to: d.from, type: "end"}); return;
    }
    peer = d.from; makePC();
    try { await getMedia(d.video); } catch(e){ endCall(true); return; }
    await pc.setRemoteDescription(d.sdp);
    pendingIce.forEach(c => pc.addIceCandidate(c)); pendingIce = [];
    const ans = await pc.createAnswer(); await pc.setLocalDescription(ans);
    socket.emit("signal", {to: peer, type: "answer", sdp: ans});
  } else if(d.type === "answer" && pc){
    await pc.setRemoteDescription(d.sdp);
    pendingIce.forEach(c => pc.addIceCandidate(c)); pendingIce = [];
  } else if(d.type === "ice"){
    if(pc && pc.remoteDescription) pc.addIceCandidate(d.candidate); else pendingIce.push(d.candidate);
  } else if(d.type === "end"){ endCall(false); }
});
function endCall(notify){
  if(notify && peer) socket.emit("signal", {to: peer, type: "end"});
  if(pc){ pc.close(); pc = null; }
  if(localStream){ localStream.getTracks().forEach(t => t.stop()); localStream = null; }
  $("remote").srcObject = null; $("call").style.display = "none"; peer = null; pendingIce = [];
}
</script>
</body>
</html>
"""

if __name__ == "__main__":
    sio.run(app, host="0.0.0.0", port=5000, allow_unsafe_werkzeug=True)
