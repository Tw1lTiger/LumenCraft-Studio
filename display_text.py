"""Local preview for Java Text Display components. Never evaluate NBT commands."""
import json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont

COLORS=dict(zip('black dark_blue dark_green dark_aqua dark_red dark_purple gold gray dark_gray blue green aqua red light_purple yellow white'.split(),
                '000000 0000aa 00aa00 00aaaa aa0000 aa00aa ffaa00 aaaaaa 555555 5555ff 55ff55 55ffff ff5555 ff55ff ffff55 ffffff'.split()))


def chunks(value,color='#ffffff',depth=0):
    if depth>32:return
    if isinstance(value,dict):
        current=str(value.get('color',color))
        if current in COLORS:color='#'+COLORS[current]
        elif current.startswith('#') and len(current)==7:
            try:int(current[1:],16);color=current
            except ValueError:pass
        yield str(value.get('text',value.get('fallback',value.get('translate','')))),color
        yield from chunks(value.get('extra',[]),color,depth+1)
    elif isinstance(value,list):
        for item in value:yield from chunks(item,color,depth+1)
    else:yield str(value),color


def raster(entity):
    value=entity.get('text','')
    if isinstance(value,str) and value.startswith(('{','[','"')):
        try:value=json.loads(value)
        except ValueError:pass
    font=ImageFont.truetype(str(Path(__file__).parent/'fonts/jetbrainsmono.ttf'),16)
    limit=max(1,min(100,int(entity.get('line_width',200))//5))
    lines=[[]]
    for text,color in chunks(value):
        for char in text:
            if char=='\n' or len(lines[-1])>=limit:lines.append([])
            if len(lines)>24:break
            if char!='\n':lines[-1].append((char,color))
        if len(lines)>24:break
    n=max(map(len,lines))
    if not n:return None
    width,height=n*10+4,len(lines)*20+4
    bg=int(entity.get('background',0x40000000))&0xffffffff
    image=Image.new('RGBA',(width,height),tuple(bg>>i&255 for i in (16,8,0,24)))
    draw=ImageDraw.Draw(image)
    opacity=int(entity.get('text_opacity',-1))&255
    for j,line in enumerate(lines):
        align=str(entity.get('alignment','center'))
        x=2+(n-len(line))*{'left':0,'right':10}.get(align,5)
        for char,color in line:
            if entity.get('shadow'):draw.text((x+1,3+20*j),char,font=font,fill=(0,0,0,opacity))
            draw.text((x,2+20*j),char,font=font,fill=color+f'{opacity:02x}')
            x+=10
    return np.asarray(image.resize((64,64),Image.Resampling.LANCZOS)),width/80,height/80
