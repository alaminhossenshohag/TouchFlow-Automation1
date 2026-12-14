import re, struct
# ---------- port of InputDeviceScanner.parse ----------
ADD=re.compile(r"^add device \d+: (/dev/input/event\d+)")
NAME=re.compile(r'^\s+name:\s+"(.*)"')
HEADER=re.compile(r"^\s+(KEY|REL|ABS|SW|MSC|LED|SND|FF|REP) \(([0-9a-fA-F]{4})\):\s*(.*)$")
ABSE=re.compile(r"^([0-9a-fA-F]{4})\s*:\s*value\s+(-?\d+),\s*min\s+(-?\d+),\s*max\s+(-?\d+)")
CODE=re.compile(r"\b([0-9a-fA-F]{4})\b"); PROP=re.compile(r"(INPUT_PROP_\w+)")
def parse(text):
    out=[];cur=None;sec=""
    def entry(s,raw):
        line=raw.strip()
        if not line or cur is None: return
        if s=="ABS":
            m=ABSE.search(line)
            if m: cur["abs"][int(m[1],16)]=(int(m[3]),int(m[4]))
        elif s=="KEY":
            for m in CODE.finditer(line): cur["keys"].add(int(m[1],16))
        elif s=="PROPS":
            for m in PROP.finditer(line): cur["props"].add(m[1])
    for line in text.split("\n"):
        a=ADD.search(line)
        if a:
            if cur: out.append(cur)
            cur={"path":a[1],"name":"","keys":set(),"abs":{},"props":set()};sec="";continue
        if cur is None: continue
        n=NAME.search(line)
        if n: cur["name"]=n[1];continue
        t=line.strip()
        if t.startswith("events:"): sec="";continue
        if t.startswith("input props:"): sec="PROPS";continue
        if any(t.startswith(p) for p in("name:","bus:","location:","id:","version:","uniq:")): continue
        h=HEADER.search(line)
        if h: sec=h[1];entry(sec,h[3]);continue
        if sec: entry(sec,line)
    if cur: out.append(cur)
    return out
SAMPLE='''add device 1: /dev/input/event5
  name:     "gpio-keys"
  events:
    KEY (0001): 0073  0072  0074 
  input props:
    <none>
add device 2: /dev/input/event3
  bus:      0000
  vendor    0000
  name:     "fts_ts"
  location: "fts/input0"
  events:
    KEY (0001): 008f  0066  014a  014b 
    ABS (0003): 0000  : value 0, min 0, max 1079, fuzz 0, flat 0, resolution 0
                0001  : value 0, min 0, max 2399, fuzz 0, flat 0, resolution 0
                002f  : value 0, min 0, max 9, fuzz 0, flat 0, resolution 0
                0035  : value 0, min 0, max 1079, fuzz 0, flat 0, resolution 0
                0036  : value 0, min 0, max 2399, fuzz 0, flat 0, resolution 0
                0039  : value 0, min 0, max 65535, fuzz 0, flat 0, resolution 0
  input props:
    INPUT_PROP_DIRECT
add device 3: /dev/input/event7
  name:     "uinput-fpc"
  events:
    KEY (0001): 0066
'''
d=parse(SAMPLE)
assert [x["name"] for x in d]==["gpio-keys","fts_ts","uinput-fpc"]
t=d[1]
assert t["abs"][0x35]==(0,1079) and t["abs"][0x36]==(0,2399) and t["abs"][0x2f]==(0,9)
assert 0x14a in t["keys"] and "INPUT_PROP_DIRECT" in t["props"]
assert not d[0]["abs"] and 0x73 in d[0]["keys"]
print("PASS getevent -p parsing (3 devices, touchscreen axes 1080x2400, 10 slots, DIRECT prop)")

# ---------- port of EventStreamParser.detect ----------
def plausible(b,size,frames):
    for i in range(frames):
        o=i*size
        if size==24: usec=struct.unpack_from("<q",b,o+8)[0]; typ=struct.unpack_from("<H",b,o+16)[0]
        else: usec=struct.unpack_from("<I",b,o+4)[0]; typ=struct.unpack_from("<H",b,o+8)[0]
        if not(0<=usec<=999999) or typ>0x1f: return False
    return True
def detect(b,pref=24):
    a,c=plausible(b,24,4),plausible(b,16,6)
    return 24 if a and not c else 16 if c and not a else (16 if pref==16 else 24)
def enc(size,sec,usec,t,c,v):
    return (struct.pack("<qq",sec,usec) if size==24 else struct.pack("<II",sec,usec))+struct.pack("<HHi",t,c,v)
def gesture(size,start_us,x0,y0,n=6,tid=100):
    ev=[(3,0x39,tid),(3,0x35,x0),(3,0x36,y0),(1,0x14a,1),(0,0,0)]
    for i in range(n): ev+= [(3,0x35,x0+i*10),(3,0x36,y0+i*5),(0,0,0)]
    ev+=[(3,0x39,-1),(1,0x14a,0),(0,0,0)]
    out=[];t=start_us
    for (ty,c,v) in ev:
        out.append((t,ty,c,v)); 
        if ty==0: t+=8000
    return out
def blob(size,evs,sec=5000):
    return b"".join(enc(size,sec+u//1_000_000,u%1_000_000,t,c,v) for (u,t,c,v) in evs)
g=gesture(24,123456,500,900)
for size in (24,16):
    b=blob(size,g)
    assert detect(b[:96])==size,(size,detect(b[:96]))
print("PASS frame-size auto-detection for 24-byte (64-bit) and 16-byte (32-bit) streams")

# ---------- port of ContactTracker + RecordingValidator ----------
class Tr:
    def __init__(s): s.slot=0;s.active=set();s.btn=False;s.trk=False;s.maxc=0
    def eat(s,t,c,v):
        if t==3 and c==0x2f: s.slot=v
        elif t==3 and c==0x39:
            s.trk=True
            (s.active.add if v>=0 else s.active.discard)(s.slot); s.maxc=max(s.maxc,len(s.active))
        elif t==1 and c==0x14a: s.btn=v!=0
    @property
    def idle(s): return not s.active and not s.btn
def validate(evs):
    probs=[]
    if evs[-1][1:]!=(0,0,0)[0:0]+ (0,0,0) and not(evs[-1][1]==0 and evs[-1][2]==0): probs.append("not SYN_REPORT")
    tr=Tr();g=0;was=True
    uses=any(e[1]==3 and e[2]==0x39 for e in evs);btn=any(e[1]==1 and e[2]==0x14a for e in evs)
    checked=False;pos=False;start=False
    for (u,t,c,v) in evs:
        tr.eat(t,c,v)
        if t==3 and c in(0x35,0x36,0,1): pos=True
        if t==3 and c==0x39 and v>=0: start=True
        if t==1 and c==0x14a and v: start=True
        if t==0 and c==0:
            if not checked and pos:
                checked=True
                if (uses or btn) and not start: probs.append("mid-touch start")
            idle=tr.idle
            if was and not idle: g+=1
            was=idle;pos=False;start=False
    if not tr.idle: probs.append("finger still down")
    return probs,g
p,gc=validate(g); assert p==[] and gc==1,(p,gc)
# truncated (no touch-up) -> invalid
bad=g[:-3]+[(g[-1][0],0,0,0)]; p,_=validate(bad); assert "finger still down" in p
# starts mid-touch -> invalid
mid=[e for e in g if not(e[1]==3 and e[2]==0x39 and e[3]>=0) and not(e[1]==1 and e[2]==0x14a and e[3]==1)]
p,_=validate(mid); assert "mid-touch start" in p,p
# two taps -> 2 gestures
g2=g+gesture(24,g[-1][0]+500000,200,300,tid=101); p,gc=validate(g2); assert p==[] and gc==2
print("PASS validator: valid tap, missing touch-up rejected, mid-touch start rejected, 2 gestures counted")

# ---------- port of recorder gesture-drop + pause time shift ----------
def record_filter(frames_with_arrival, on_panel, pauses):
    """frames: list of (gesture events list, arrival_ns of first event). Returns kept events re-timed."""
    kept=[]
    for gev,arr in frames_with_arrival:
        pos=next((e[3] for e in gev if e[1]==3 and e[2]==0x35),None); posy=next((e[3] for e in gev if e[1]==3 and e[2]==0x36),None)
        paused=any(s<=arr<e for s,e in pauses)
        if paused or on_panel(pos,posy): continue
        kept+= [(e,arr) for e in gev]
    base=kept[0][0][0]; sh0=sum(e-s for s,e in pauses if e<=kept[0][1])
    out=[];prev=0
    for e,arr in kept:
        sh=sum(pe-ps for ps,pe in pauses if pe<=arr)
        t=max(prev,(e[0]-base)-(sh-sh0)//1000); prev=t; out.append((t,)+e[1:])
    return out
ga=gesture(24,0,300,300); gpanel=gesture(24,2_000_000,900,2300); gb=gesture(24,10_000_000,400,500,tid=102)
# panel gesture dropped; 6 s paused between (arrival ns); timing of gb should be reduced by pause
pauses=[(2_500_000_000,8_500_000_000)]
out=record_filter([(ga,0),(gpanel,2_000_000_000),(gb,10_000_000_000)],lambda x,y:x>800 and y>2200,pauses)
first_b=[e for e in out if e[1]==3 and e[2]==0x39 and e[3]==102][0][0]
assert all(not(e[1]==3 and e[2]==0x35 and e[3]>=900) for e in out)
assert abs(first_b-(10_000_000-6_000_000))<1,first_b
print("PASS recorder: overlay-panel gesture dropped, 6 s pause removed from timeline (gesture B at %.1f s)"%(first_b/1e6))
