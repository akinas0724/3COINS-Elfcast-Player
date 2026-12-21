"""Windows USB player for Elfcast. FFmpeg streams video without writing temporary files."""
import shutil

def log(*args,**kwargs):
    if sys.stdout is not None:
        print(*args,**kwargs)

from contextlib import closing
from itertools import chain
import re
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
P = struct.pack
VIDEO = 2

def check(ok, msg):
    if not ok:
        raise ValueError(msg)

def tag(name, payload=b""):
    return P("<I4s", 8+len(payload), name[::-1].encode())+payload

def pair(key, value):
    k = tag("idxk",P("<H",key)) if isinstance(key,int) else tag("strk",key.encode())
    return tag("keyv",k+value)

def sync(name, seq, data=b""):
    return tag("sync",P("<Q4sQ",0,name[::-1].encode(),seq)+data)

def stream_frame(name, payload):
    return tag("asyn",P("<Q4s",VIDEO,name[::-1].encode())+payload)

def nals(data):
    return [x for x in re.split(b"\x00\x00+\x01",data) if x]


def encode_frame(i,units):
    codes=[u[0]&31 for u in units]
    desc=b""
    if codes and codes[0]==7:
        check(codes in ([7,8,6,5],[7,8,5]),"IDR構成エラー")
        sps,pps=units[:2]
        units=units[2:]
        check(4<=len(sps)<128 and 0<len(pps)<128,"SPS/PPS長エラー")
        blob=b"\x01"+sps[1:4]+b"\xff\xe1"+P(">H",len(sps))+sps+b"\x01"+P(">H",len(pps))+pps
        ext=tag("extn",pair(49,tag("dict",pair(105,tag("datv",blob)))))
        desc=tag("fdsc",tag("mdia",b"ediv")+tag("vdim",P("<II",240,296))+tag("codc",b"1cva")+ext)

    else:
        check(i>0 and codes==[1],"Pフレーム構成エラー")
    sample=b"".join(P(">I",len(u))+u for u in units)
    opts=tag("opts",P("<qIIq",i*1000,30000,1,0))
    buf=tag("sbuf",opts+desc+tag("nsmp",P("<I",1))+tag("ssiz",P("<I",len(sample)))+tag("sdat",sample))
    packet=stream_frame("feed",buf)
    check(len(packet)<16384,"フレーム過大")
    return packet

def filters(mode,rotation):
    ops=["fps=30"]
    ops.extend({0:[],90:["transpose=clock"],180:["hflip","vflip"],270:["transpose=cclock"]}[rotation])
    if mode=="stretch":
        ops.append("scale=240:296")
    else:
        policy="decrease" if mode=="fit" else "increase"
        ops.append("scale=240:296:force_original_aspect_ratio="+policy+":force_divisible_by=2:reset_sar=1")
        ops.append("pad=240:296:(ow-iw)/2:(oh-ih)/2:black" if mode=="fit" else "crop=240:296")
    return ",".join(ops+["setsar=1","format=yuv420p"])

def stream(args):
    ff=str(ROOT/"ffmpeg.exe") if (ROOT/"ffmpeg.exe").is_file() else shutil.which("ffmpeg")
    check(ff,"FFmpeg が見つかりません。PATHを確認してください。")
    if getattr(args,'region',None):
        x,y,w,h=args.region
        check(w>=16 and h>=16,"範囲が小さすぎます")
        source=["-f","gdigrab","-framerate","30","-draw_mouse",str(int(args.cursor)),
                "-offset_x",str(x),"-offset_y",str(y),"-video_size",f"{w}x{h}",
                "-probesize","32","-analyzeduration","0","-i","desktop"]
    else:
        path=args.file.resolve()
        check(path.is_file(),"動画が見つかりません: "+str(path))
        source=["-stream_loop",str(-1 if args.loop else args.repeat-1),"-i",str(path)]
    cmd=[ff,"-nostdin","-v","error","-xerror",*source,
         "-map","0:V:0","-an","-sn","-dn","-vf",filters(args.mode,args.rotate),
         "-c:v","libx264","-preset","veryfast","-tune","zerolatency","-profile:v","high","-level:v","3.0",
         "-crf","21","-maxrate","1800k","-bufsize","100k",
         "-x264-params","threads=1:aud=1:repeat-headers=1:keyint=30:scenecut=0:bframes=0",
         "-f","h264","pipe:1"]
    # Bound buffering to a few frames. AUD marks each access unit.
    boundary=re.compile(rb"\x00\x00\x00\x01\x09")
    buf=b""
    i=0
    if args.offset and not getattr(args,"region",None):
        cmd[cmd.index("-i"):cmd.index("-i")]=["-ss",str(args.offset)]
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW) as proc:
        try:
            while True:
                data=proc.stdout.read1(16384)
                if not data:
                    break
                buf+=data
                while True:
                    match=boundary.search(buf,5)
                    if not match:
                        break
                    check(boundary.match(buf),"AUDが見つかりません")
                    group,buf=buf[:match.start()],buf[match.start():]
                    yield encode_frame(i,nals(group)[1:])
                    i+=1
                check(len(buf)<65536,"映像区切りエラー")
            check(proc.wait()==0,"FFmpeg変換失敗")
            check(boundary.match(buf),"映像フレームなし")
            yield encode_frame(i,nals(buf)[1:])
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()

def boxes(b):
    result={}
    while b:
        check(len(b)>=8,"短い要素")
        size,key=struct.unpack_from("<I4s",b)
        check(8<=size<=len(b) and key not in result,"要素長または重複エラー")
        result[key]=b[8:size]
        b=b[size:]
    return result

def unpack(feed):
    a=boxes(feed)[b"nysa"]
    check(a[8:12]==b"deef","feedエラー")
    buf=boxes(boxes(a[12:])[b"fubs"])
    parts=[]
    if b"csdf" in buf:
        fmt=boxes(buf[b"csdf"])
        check(fmt[b"aidm"]==b"ediv" and struct.unpack("<II",fmt[b"midv"])==(240,296),"映像形式エラー")
        container=fmt[b"ntxe"]
        for key,val in [(49,b"tcid"),(105,b"vtad")]:
            kv=boxes(boxes(container)[b"vyek"])
            check(struct.unpack("<H",kv[b"kxdi"])[0]==key,"拡張キー不一致")
            container=kv[val]
        n=container[7]
        parts=[container[8:8+n],container[11+n:]]
        check(len(parts[1])==container[10+n],"PPS長エラー")
    sample=buf[b"tads"]
    check(struct.unpack("<I",buf[b"ziss"])[0]==len(sample),"サンプル長エラー")
    while sample:
        size=struct.unpack_from(">I",sample)[0]
        check(0<size<=len(sample)-4,"NAL長エラー")
        parts.append(sample[4:4+size])
        sample=sample[4+size:]
    return parts


def device():
    import usb.core,usb.backend.libusb1
    backend=usb.backend.libusb1.get_backend(find_library=lambda _:str(ROOT/"libusb-1.0.dll"))
    check(backend,"libusb初期化失敗")
    devices=list(usb.core.find(find_all=True,idVendor=0x05ac,idProduct=0x12ad,backend=backend))
    check(len(devices)==1,f"Elfcast 05AC:12AD 検出数 {len(devices)}。1台接続してください")
    dev=devices[0]
    intf=dev.get_active_configuration()[(0,0)]
    check("elfcast" in (dev.product or "").lower() and
          (intf.bInterfaceClass,intf.bInterfaceSubClass,intf.bInterfaceProtocol)==(255,42,255)
          and {e.bEndpointAddress for e in intf if e.bmAttributes&3==2}=={1,129},"USB構成不一致")

    return dev

def handshake(dev,timeout_error):
    pending=bytearray()
    seen=set()
    counts={}
    def send(b):
        if b[16:20]!=b"deef": log("TX",b[4:8],b[16:20],len(b),flush=True)
        check(dev.write(1,b,timeout=3000)==len(b),"部分送信")
    def read(deadline):
        while time.monotonic()<deadline:
            if len(pending)>=4:
                n=struct.unpack_from("<I",pending)[0]
                check(8<=n<=1048576,"USB応答長エラー")
                if len(pending)>=n:
                    b=bytes(pending[:n])
                    del pending[:n]
                    key=b[16:20] if b[4:8]==b"nysa" else b[4:8]
                    counts[key]=counts.get(key,0)+1
                    if key not in seen:
                        log("RX",len(b),b[:32].hex(" "),flush=True)
                        seen.add(key)
                    return b
            try:
                pending.extend(dev.read(129,65536,timeout=max(1,min(200,int(1000*(deadline-time.monotonic()))))))
            except timeout_error:
                continue
        return None
    def request(name,seq,extra):
        send(sync(name,seq,extra))
        end=time.monotonic()+3
        while True:
            b=read(end)
            check(b is not None,name+" 応答なし")
            if b[4:8]==b"ylpr" and b[8:16]==P("<Q",seq):
                check(len(b)>=20 and b[16:20]==bytes(4),name+" 失敗")
                log(name,"rply OK",b[20:].hex())
                return

    first=read(time.monotonic()+3)
    if first==stream_frame("need",b""):
        log("既存のVIDEO=2セッションを継続")
    else:
        check(first in (tag("ping",P("<II",0,1)),tag("ping",P("<II",1,1))),"初期pingなし。USBを接続し直してください")
        send(tag("ping",P("<II",1,1)))
        time.sleep(.1)
        request("cwpa",0,P("<Q",0))
        request("cvrp",1,P("<Q",VIDEO)+tag("dict",pair("DisplayName",tag("strv",b"Elfcast"))))
        until=time.monotonic()+1
        while b"deen" not in seen and read(until) is not None:
            pass

    check(b"deen" in seen,"NEEDなし。USBを接続し直してください")

    return send,read,counts
