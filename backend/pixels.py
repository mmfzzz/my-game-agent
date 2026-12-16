"""Trusted renderer for bounded, model-authored pixel art recipes."""
import math
import random
from typing import Literal

from PIL import Image, ImageColor, ImageDraw
from pydantic import BaseModel, ConfigDict, Field

from .media import png

THEMES = [
    ("fox", "#ff884d", "#573978", "#ffbb77"),
    ("sub", "#ffd450", "#123464", "#3fdcce"),
    ("bot", "#8eecff", "#191642", "#9862d6"),
    ("bee", "#ffbc36", "#6381b2", "#ffdab7"),
    ("car", "#ff6179", "#241b55", "#db5b95"),
    ("bird", "#77c8ee", "#204c77", "#bdffe4"),
]


class Design(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    scene: int = Field(ge=0,le=5)
    hero: Literal["fox","sub","bot","bee","car","bird","cat","bunny"]
    accent: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    sky: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    horizon: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    details: Literal["stars","petals","snow","bubbles","rain"]
    summary: str = Field(min_length=1,max_length=140)
    sprite: list[str] = Field(default_factory=list,max_length=12)


def mix(a,b,t):
    return tuple(round(x*(1-t)+y*t) for x,y in zip(a,b))


def valid_sprite(rows):
    if len(rows)!=12 or any(len(row)!=12 or set(row)-set(".12345") for row in rows):
        return False
    filled = [(x,y) for y,row in enumerate(rows) for x,c in enumerate(row) if c!="."]
    # Reject an almost empty outline, a single vertical stripe or a solid block.
    pixels = "".join(rows)
    return (38<=len(filled)<=118 and len(set(pixels))>=5 and pixels.count("2")>=10
            and pixels.count("1")>=6 and sum(1 for row in rows if row.count(".")<=6)>=4 and
            len({x for x,y in filled})>=7 and len({y for x,y in filled})>=7)


def character(d):
    im = Image.new("RGBA",(16,16))
    g = ImageDraw.Draw(im)
    ink,light,pink = "#191933","#fff6dc","#ff717d"
    base = ImageColor.getrgb(d.accent)
    shadow = mix(base,(32,23,62),.4)
    if valid_sprite(d.sprite):
        for y,row in enumerate(d.sprite):
            for x,c in enumerate(row):
                if c!=".":
                    g.point((x+2,y+2),[ink,base,shadow,light,pink][int(c)-1])
    elif d.hero in ("car","sub"):
        g.rectangle((1,7,14,12),ink)
        g.rectangle((3,4,12,11),ink)
        g.rectangle((4,5,11,9),base)
        g.rectangle((2,8,13,11),base)
        g.rectangle((5,6,10,8),ink)
        g.rectangle((6,6,8,7),"#81f3ff")
        if d.hero=="sub":
            g.rectangle((6,2,7,4),ink)
            g.rectangle((7,2,9,3),base)
            g.rectangle((0,7,1,11),shadow)
            g.point((12,9),light)
        else:
            for x in (3,10):
                g.rectangle((x,11,x+2,13),ink)
                g.point((x+1,12),light)
                g.rectangle((x,9,x+1,9),light)
    else:
        if d.hero=="bot":
            g.line((8,1,8,5),ink)
            g.rectangle((7,0,9,2),pink)
            g.rectangle((0,7,15,10),ink)
        if d.hero in ("fox","cat","bunny","bee"):
            for x in (3,10):
                top = 0 if d.hero=="bunny" else 2
                g.rectangle((x-1,top,x+2,6),ink)
                g.rectangle((x,top+1,x+1,6),light if d.hero=="bee" else base)
                g.point((x,top+2),pink)
        g.rectangle((2,5,13,12),ink)
        g.rectangle((4,4,11,14),ink)
        g.rectangle((3,6,12,11),base)
        g.rectangle((4,5,11,11),base)
        g.rectangle((5,11,10,13),shadow)
        g.line((5,5,7,5),light)
        if d.hero=="bot":
            g.rectangle((4,7,11,10),ink)
        else:
            g.rectangle((4,9,11,11),light)
        for x in (5,10):
            g.line((x,8,x,9),light if d.hero=="bot" else ink)
            g.point((x,12),base)
        g.rectangle((7,10,8,10),"#ef8234" if d.hero=="bird" else pink)
        if d.hero=="bee":
            g.line((5,12,10,12),ink)
    return png(im.resize((128,128),Image.Resampling.NEAREST))


def landscape(d,seed):
    rng = random.Random(seed)
    im = Image.new("RGB",(320,180))
    g = ImageDraw.Draw(im)
    top,bottom = map(ImageColor.getrgb,(d.sky,d.horizon))
    dark = (17,18,52)
    for y in range(180):
        g.line((0,y,319,y), mix(top,bottom,min(1,(y//3)*3/130)))
    cx,cy = rng.randint(200,263),rng.randint(42,69)
    if d.scene!=1:
        for r,amount in ((36,.12),(29,.18),(23,.86)):
            g.ellipse((cx-r,cy-r,cx+r,cy+r),mix(mix(top,bottom,.4),(255,246,193),amount))
        if d.scene==2:
            for i in range(-1,2):
                g.line((cx-35,cy+11+i,cx+35,cy-11+i),"#f7c5a9")
    for i in range(96):
        x,y = rng.randrange(320),rng.randrange(170)
        tint = mix(im.getpixel((x,y)), (255,247,211),rng.uniform(.17,.7))
        if d.details=="bubbles":
            g.ellipse((x,y,x+i%5+1,y+i%5+1),outline=tint)
        elif d.details=="rain":
            g.line((x,y,x-2,y+5),tint)
        elif d.details=="stars" and i%8==0:
            g.line((x-1,y,x+1,y),tint)
            g.line((x,y-1,x,y+1),tint)
        else:
            g.rectangle((x,y,x+i%2,y+int(d.details=="petals")),tint)
    for layer in range(3):
        ground = mix(bottom,dark,.35+layer*.25)
        rim = mix(ground,bottom,.22)
        offset = rng.randrange(80)
        for x in range(-6,330,2):
            y = int(110+layer*26+math.sin((x+offset)/31)*10+math.cos(x/13+offset)*4)
            g.rectangle((x,y,x+1,180),ground)
            if d.scene==4:
                if x%12==0:
                    h = rng.randrange(8,54)
                    g.rectangle((x,y-h,x+10,179),ground)
                    for j in range(y-h+3,y-2,4):
                        if rng.random()<.6:
                            g.line((x+3,j,x+6,j),bottom)
            elif d.scene in (0,3,5) and x%12==0 and rng.random()<.63:
                h = rng.randint(7,32)
                g.rectangle((x-1,y-h//2,x+1,y+3),ground)
                if d.scene==3:
                    g.ellipse((x-9,y-h,x+9,y-h+15),ground)
                    g.ellipse((x-6,y-h+2,x+2,y-h+5),rim)
                else:
                    g.polygon([(x,y-h),(x-8,y),(x+8,y)],ground)
                    g.line((x,y-h,x-4,y-h//2),rim)
            elif d.scene==1 and x%10==0:
                for dx in (-4,0,5):
                    g.line([(x,y),(x+dx,y-7),(x+dx-3,y-rng.randrange(9,22))],ground,2)
            else:
                g.point((x,y),rim)
        if d.scene in (0,3):
            for _ in range(36):
                x,y = rng.randrange(320),rng.randint(125+layer*18,179)
                if im.getpixel((x,y))==ground:
                    g.line((x,y,x+1,y-2),rim)
                    g.rectangle((x,y-3,x+2,y-2),rng.choice([d.accent,"#fff4ab","#ff978c"]))
    return png(im.resize((960,540),Image.Resampling.NEAREST))
