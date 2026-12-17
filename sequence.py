"""Light layers and looping colour/intensity tracks. Time keys are tenths of a second."""
PERIOD=120


def layer(row,lamp):
    return row.get('layers',{}).get(lamp.get('layer',''),{})


def visible(row,lamp):
    solo=row.get('solo')
    if solo is not None:return lamp.get('layer','')==solo
    return layer(row,lamp).get('on',True)


def active(row):
    return [l for l in row['lights'] if l['enabled'] and visible(row,l)]


def locked(row,lamp):
    return bool(lamp and layer(row,lamp).get('locked'))


def validate(row):
    layers=row.setdefault('layers',{})
    solo=row.setdefault('solo',None)
    if not isinstance(layers,dict) or (solo is not None and solo not in layers):
        raise ValueError('Неверный список слоёв')
    for name,flags in layers.items():
        if not isinstance(name,str) or not isinstance(flags,dict) or any(
                type(flags.get(k)) is not bool for k in ('on','locked')):
            raise ValueError('Неверные параметры слоя')
    for lamp in row['lights']:
        if lamp.get('layer','') not in ('',*layers):raise ValueError('Неизвестный слой')
        keys=lamp.get('keys',[])
        if not isinstance(keys,list) or len(keys)>PERIOD:raise ValueError('Неверная дорожка')
        prev=-1
        for tick,color,power in keys:
            if (type(tick)!=int or not prev<tick<PERIOD or not isinstance(color,str)
                    or len(color)!=7 or color[0]!='#' or any(c not in '0123456789abcdefABCDEF' for c in color[1:])
                    or type(power) not in (int,float) or not 0<=power<=25):
                raise ValueError('Неверный ключ освещения')
            prev=tick


def segments(keys):
    for i,key in enumerate(keys):
        t,c,p=key
        end,color,power=keys[(i+1)%len(keys)]
        if end<=t:end+=PERIOD
        def rgba(hexcode,value):
            return [int(hexcode[j:j+2],16)/255 for j in (1,3,5)]+[value]
        yield t,end,rgba(c,p),rgba(color,power)


def sample(keys,seconds):
    t=seconds*10%PERIOD
    if t<keys[0][0]:t+=PERIOD
    for start,end,a,b in segments(keys):
        if t<end:
            f=(t-start)/(end-start)
            return [x+(y-x)*f for x,y in zip(a,b)]


def function(name,keys,vec):
    """Emit literal values, never a dynamically indexed GLSL key array."""
    lines=[f'vec4 {name}(){{float t=mod(lcTime*10.,{PERIOD}.);',
           f'if(t<{keys[0][0]}.)t+={PERIOD}.;']
    for start,end,a,b in segments(keys):
        value=vec(a) if a==b else f'mix({vec(a)},{vec(b)},(t-{start}.)/{end-start}.)'
        lines.append(f'if(t<{end}.)return {value};')
    return '\n'.join(lines)+f'\nreturn {vec(b)};}}\n'
