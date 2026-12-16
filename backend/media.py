"""Private visual library, bounded image decoding and video contact sheets."""
import colorsys
import io
import json
import subprocess
import tempfile
import threading
from pathlib import Path
from uuid import uuid4

import imageio_ffmpeg
from PIL import Image, ImageChops, ImageOps, ImageStat

from . import db, store
from .inference import PlanError

DECODERS = threading.BoundedSemaphore(2)
MAX_PIXELS = 12_000_000
SLOTS = ("actor", "background", "reference")


def png(image):
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def still(data):
    try:
        with Image.open(io.BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as image:
            if image.width * image.height > MAX_PIXELS or max(image.size) > 8192:
                raise PlanError("图片过大，请控制在 1200 万像素、单边 8192 像素以内")
            if getattr(image, "is_animated", False):
                raise PlanError("请上传静态图片，动态背景请使用 MP4")
            rgba = ImageOps.exif_transpose(image).convert("RGBA")
            if not rgba.getbbox():
                raise PlanError("图片完全透明，无法作为游戏素材")
            rgba.info.clear()
            return rgba
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise PlanError("图片无法解码，请检查文件") from None


def video_frames(data):
    # Read only a local movie, never follow referenced media or network URLs.
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "clip.mp4"
        path.write_bytes(data)
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error",
               "-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0",
               "-threads", "1", "-max_pixels", str(MAX_PIXELS), "-i", str(path),
               "-map", "0:v:0", "-an", "-sn", "-dn", "-t", "12", "-frames:v", "24",
               "-vf", "fps=2:round=up,scale=160:90:force_original_aspect_ratio=decrease,pad=160:90:(ow-iw)/2:(oh-ih)/2",
               "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
        try:
            raw = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 timeout=12, check=True).stdout
        except (OSError, subprocess.SubprocessError):
            raise PlanError("视频解析失败或超时，请换用较短的 MP4") from None
    size = 160*90*3
    if not raw or len(raw) % size:
        raise PlanError("视频没有可读取的画面")
    return [Image.frombytes("RGB",(160,90),raw[i:i+size]) for i in range(0,len(raw),size)]


def describe(frames):
    # Use only visible pixels, so transparent padding never dominates a sprite's palette.
    samples = []
    for im in frames:
        small = im.convert("RGBA").resize((48,32))
        samples.extend(rgb[:3] for rgb in small.get_flattened_data() if rgb[3] >= 32)
    if not samples:
        raise PlanError("可见内容过少，请提高不透明度")
    swatch = Image.new("RGB", (len(samples),1))
    swatch.putdata(samples)
    colors = swatch.quantize(colors=5).convert("RGB").getcolors()
    dominant = [rgb for n,rgb in sorted(colors,reverse=True)]
    palette = ["#%02x%02x%02x" % rgb for rgb in dominant]
    value = sum(sum(rgb) for rgb in samples)/len(samples)/3
    h,s,_ = colorsys.rgb_to_hsv(*(v/255 for v in dominant[0]))
    scene = (2 if value < 65 else 5 if s < .18 else 0 if h < .12 else
             3 if h < .45 else 1 if h < .66 else 4)
    motion = [sum(ImageStat.Stat(ImageChops.difference(a,b)).mean)/3 for a,b in zip(frames,frames[1:])]
    energy = sum(motion)/max(1,len(motion))
    pace = "单帧" if not motion else "变化小" if energy < 4 else "变化适中" if energy < 20 else "变化快"
    tone = "暗调" if value < 86 else "明亮" if value > 165 else "中间调"
    return dict(palette=palette, scene=scene, tone=tone, movement=pace, change=round(energy,1))


def shape(im):
    x0,y0,x1,y1 = im.getbbox()
    w,h = x1-x0,y1-y0
    ratio = w/h
    aspect = "横向" if ratio>1.2 else "竖向" if ratio<.83 else "方形"
    if im.getchannel("A").getextrema()[0]>=255:
        return aspect+"画面"
    return aspect+"主体"


def track(frames):
    """Estimate direction for a distinct foreground over a plain background."""
    centers = []
    for frame in frames:
        corners = [frame.getpixel(p) for p in [(0,0),(159,0),(0,89),(159,89)]]
        if any(max(abs(x-y) for x,y in zip(c,corners[0]))>25 for c in corners):
            return "复杂画面"
        diff = ImageChops.difference(frame,Image.new("RGB",frame.size,corners[0]))
        mask = diff.convert("L").point(lambda n: 255 if n>36 else 0)
        if not .005 < ImageStat.Stat(mask).mean[0]/255 < .55:
            return "方向不确定"
        x,y,r,b = mask.getbbox()
        centers.append(((x+r)/2,(y+b)/2))
    dx = centers[-1][0]-centers[0][0]
    dy = centers[-1][1]-centers[0][1]
    if max(abs(dx),abs(dy))<6:
        return "无明显位移"
    if abs(dx)>abs(dy):
        return "向右移动" if dx>0 else "向左移动"
    return "向下移动" if dy>0 else "向上移动"


def inspect(data, ext):
    with DECODERS:
        if ext=="mp4":
            frames = video_frames(data)
            indices = sorted({round(i*(len(frames)-1)/3) for i in range(4)})
            cols = min(len(indices),2)
            thumb = Image.new("RGB",(160*cols,90*((len(indices)+1)//2)))
            for col,index in enumerate(indices):
                thumb.paste(frames[index], (160*(col%cols),90*(col//cols)))
            info = dict(kind="video", frames=len(frames), layout=track(frames), keyframes=indices, **describe(frames))
        else:
            im = still(data)
            thumb = im.copy()
            thumb.thumbnail((384,256))
            info = dict(kind="image", layout=shape(im), width=im.width, height=im.height,
                        alpha=im.getchannel("A").getextrema()[0]<255, **describe([im]))
        return info, png(thumb)


def save(owner, data, ext, label, source="upload"):
    aid = str(uuid4())
    key = f"uploads/{aid}/source.{ext}"
    info = None
    if ext!="txt":
        info, thumbnail = inspect(data, ext)
        info.update(name=label[:48], source=source, size=len(data))
        store.put(f"uploads/{aid}/preview.png", thumbnail)
    store.put(key, data)
    with db.connect(write=True) as conn:
        conn.execute("INSERT INTO assets VALUES(?,?,?,?)", (aid,owner,key,len(data)))
        if info:
            conn.execute("INSERT INTO visual_assets VALUES(?,?,?)", (aid,json.dumps(info,ensure_ascii=False),db.now()))
    return dict(id=aid, **(info or {"kind":"text"}))


def find(aid, owner):
    row = db.one("""SELECT a.id,a.key,v.info FROM assets a LEFT JOIN visual_assets v ON v.asset=a.id
                    WHERE a.id=? AND a.owner=?""",aid,owner)
    if not row or row["key"].endswith(".txt"):
        raise PlanError("素材不可用")
    if not row["info"]:  # Lazy migration of V2.2 uploads
        info, preview = inspect(store.get(row["key"]),row["key"].rsplit(".",1)[1])
        info.update(name="历史素材",source="upload")
        store.put(f"uploads/{aid}/preview.png",preview)
        row["info"] = json.dumps(info,ensure_ascii=False)
        db.execute("INSERT OR IGNORE INTO visual_assets VALUES(?,?,?)",aid,row["info"],db.now())
    return dict(id=aid,**json.loads(row["info"]))


def options(conn, owner, body, parent, asset):
    supplied = body.get("art", {})
    if not isinstance(supplied,dict) or set(supplied)-set(SLOTS)-{"vision"}:
        raise PlanError("美术选项无效")
    slots = dict.fromkeys(SLOTS,"")
    if parent and "art" not in body and "asset" not in body:
        row = conn.execute("SELECT document FROM artwork WHERE task=?", (parent,)).fetchone()
        if row:
            slots.update(json.loads(row["document"])["slots"])
    if "art" not in body and asset:
        key = conn.execute("SELECT key FROM assets WHERE id=? AND owner=?",(asset,owner)).fetchone()["key"]
        if not key.endswith(".txt"):
            slots["background" if key.endswith(".mp4") else "actor"] = asset
    for role in SLOTS:
        value = supplied.get(role,slots[role])
        if not isinstance(value,str):
            raise PlanError("素材编号无效")
        if value and not (value=="generate" and role!="reference"):
            row = conn.execute("SELECT key FROM assets WHERE id=? AND owner=?",(value,owner)).fetchone()
            if not row or row["key"].endswith(".txt"):
                raise PlanError("素材不可用")
            if role=="actor" and row["key"].endswith(".mp4"):
                raise PlanError("视频仅可用作背景或参考")
        slots[role] = value
    return dict(slots=slots,vision=supplied.get("vision") is True)


def document(tid):
    row = db.one("SELECT document FROM artwork WHERE task=?",tid)
    return json.loads(row["document"]) if row else None


def persist(tid, doc):
    db.execute("UPDATE artwork SET document=? WHERE task=?",json.dumps(doc,ensure_ascii=False),tid)


def reference_sheet(items):
    sheet = Image.new("RGB",(640,160*len(items)), "#222034")
    for i,item in enumerate(items):
        im = still(store.get("uploads/"+item["id"]+"/preview.png"))
        im.thumbnail((640,156))
        sheet.paste(im,((640-im.width)//2,i*160+(160-im.height)//2),im)
    return png(sheet)
