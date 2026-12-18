import math
import time

import moderngl as gl
import numpy as np
from PySide6.QtCore import Qt,Signal,QTimer
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from gizmo import Handles

import lighting
import sequence
import pixels
from PIL import Image
import bake
from optics import Lens
from scene import TRI

VS='''#version 330
uniform mat4 vp;
in vec3 xyz;
in vec3 uv;
in float id;
out vec3 p;
out vec3 tex;
flat out int objectId;
void main(){
    p=xyz;tex=uv;objectId=int(id);
    gl_Position=vp*vec4(p,1.);
}'''
FS_TEMPLATE='''#version 330
uniform sampler2DArray tiles;
uniform sampler2DArray emission;
uniform bool hasEmission;
uniform vec3 eye;
uniform int selected;
uniform int lit;
uniform float splitAt;
uniform float cut;
in vec3 p;
in vec3 tex;
flat in int objectId;
out vec4 frag;
/*LIGHTING*/
void main(){
    if(p.y>cut)discard;
    vec4 t=texture(tiles,tex);
    if(t.a<.12)discard;
    vec3 n=abs(normalize(cross(dFdx(p),dFdy(p))));
    vec3 base=t.rgb*(.74+.26*n.y+.09*n.z);
    vec3 col=lit==1 && gl_FragCoord.x>=splitAt?lcShade(base,p,eye):base;
    if(hasEmission && lit==1 && gl_FragCoord.x>=splitAt){
        vec4 glow=texture(emission,tex);
        col=max(col,glow.rgb*glow.a*2.);
    }
    if(splitAt>0. && abs(gl_FragCoord.x-splitAt)<1.)col=vec3(1.,.8,.4);
    if(objectId==selected)col=mix(col,vec3(1,.68,.25),.38);
    frag=vec4(col,t.a);
}'''


FS=FS_TEMPLATE.replace('/*LIGHTING*/',lighting.shader())


def game_program(ctx,project,fast):
    vertex,fragment,_=lighting.game_sources(project,fast)
    origin='ivec3('+','.join(map(str,project['bounds'][:3]))+')'
    header='''#version 330
#extension GL_ARB_separate_shader_objects : require
#define LC_GAME
uniform float lcTime;
uniform vec2 lcScreen;
'''
    vs=VS
    if vertex:
        vs=vs.replace('#version 330',header+'uniform vec3 eye;\n'+vertex)
        vs=vs.replace('    gl_Position=',f'''
    lcAdditive=vec4(0.);
    lcVolume=vec4(0.);
    lcMultiplier=lcShade(vec3(1.),p,eye,{origin});
    gl_Position=''')
    fs=FS_TEMPLATE.replace('#version 330',header)
    fs=fs.replace('/*LIGHTING*/',fragment).replace('lcShade(base,p,eye)',f'lcShade(base,p,eye,{origin})')
    return ctx.program(vertex_shader=vs,fragment_shader=fs),bool(vertex) and lighting.can_interpolate(project)


def unit(v):return v/max(1.e-8,np.linalg.norm(v))


class View(QOpenGLWidget):
    metrics=Signal(str)
    preview_mode=Signal(str)
    lightPicked=Signal(int)
    transformed=Signal()
    committed=Signal(object)
    picked=Signal(int,object)
    notice=Signal(str)
    moved=Signal()

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(380,320)
        self.data=self.project=self.vao=None
        self.pending=False
        self.selected=-1
        self.lit=True
        self.cut=1000
        self.keys=set()
        self.drag=None
        self.timer=QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.step)
        self.time=time.perf_counter()
        self.error=''
        self.handles=Handles(self)
        self.placing=False
        self.setMouseTracking(True)
        self.animation=QTimer(self)
        self.animation.setInterval(33)
        self.animation.timeout.connect(self.update)
        self.orbit=None
        self.split=0
        self.surface_preview=None
        self.game=False
        self.playhead=None
        self.fast=True
        self.game_key=None
        self.game_objects=[]
        self.game_error=''
        self.game_fast=False
        self.settle=QTimer(self)
        self.settle.setSingleShot(True)
        self.settle.timeout.connect(self.update)
        self.measure=False
        self.prepass=True
        self.frame_start=time.perf_counter()
        self.frames=0
        self.adaptive=QTimer(self)
        self.adaptive.setSingleShot(True)
        self.adaptive.timeout.connect(self.update)
        self.moved.connect(lambda:self.adaptive.start(160))

    def resizeEvent(self,e):
        super().resizeEvent(e)
        self.handles.setGeometry(self.rect())

    def update(self):
        super().update()
        self.handles.update()

    def initializeGL(self):
        try:
            self.ctx=gl.create_context(require=330)
            self.program=self.ctx.program(vertex_shader=VS,fragment_shader=FS)
            self.lens=Lens(self.ctx)
            self.lights=None
            self.program['lcLights'].value=1
            self.program['emission'].value=5
            self.atlas=None
            self.baked=None
            self.program['lcBake'].value=2
            self.pending=True
            self.notice.emit(self.ctx.info['GL_RENDERER'])
        except Exception as exc:
            self.error=str(exc)
            self.notice.emit(self.error)

    def install(self,data,project):
        self.data,self.project=data,project
        self.pending=True
        self.selected=-1
        self.orbit=None
        self.cut=1000
        self.update()

    def release_game(self):
        for obj in reversed(self.game_objects):
            if obj is not None:obj.release()
        self.game_objects=[]
        self.game_key=None
        self.game_error=''

    def prepare_game(self,project):
        # Moving the camera never recompiles a shader. Bakes are replaced as a unit.
        key=(self.fast,project['bounds'][:3],repr([
            ({k:v for k,v in r.items() if k not in ('camera','cameras','bake','variants','paint','block_paint')},id(r['bake']))
            for r in lighting.locations(project)]))
        if key==self.game_key:return self.game_objects
        self.release_game()
        try:
            prog,self.game_fast=game_program(self.ctx,project,self.fast)
            self.game_objects.append(prog)
            layout=[(self.buffer,'3f 3f 1f','xyz','uv','id')]
            for order in (self.order,self.reverse_order,self.blend_order):
                self.game_objects.append(self.ctx.vertex_array(prog,layout,order) if order is not None else None)
            prog['emission'].value=5
            prog['hasEmission'].value=bool(self.painted or self.local_tiles)
        except Exception as exc:
            self.release_game()
            self.game_error=str(exc)
            self.notice.emit('Ошибка предпросмотра ZIP: '+str(exc))
        self.game_key=key
        return self.game_objects

    def upload(self):
        self.release_game()
        mesh,images=self.data[:2]
        self.painted=pixels.preview(self.project)
        self.local_tiles={k:v.copy() for k,v in self.project['block_paint'].items()}
        maps=dict(getattr(self.data[2],'emissive',{}))
        if self.painted:
            images=images.copy()
            for i,(path,tint) in getattr(self.data[2],'sprites',{}).items():
                if path not in self.painted:continue
                image,mask=pixels.unpack(self.painted[path])
                images[i]=np.asarray(image.resize((64,64),Image.Resampling.NEAREST))
                glow=images[i].copy()
                glow[:,:,3]=np.rint(np.asarray(mask.resize((64,64),Image.Resampling.NEAREST))*63.75)
                maps[i]=glow
                if tint:images[i,:,:,:3]=images[i,:,:,:3]*(np.asarray(tint)/255.)
        self.painted_images=images
        mesh,layers=pixels.local_layers(mesh,self.data[2],self.local_tiles)
        if layers:
            extra=[]
            for indices,source,tile,tint in layers:
                dest=len(images)+len(extra)
                mesh[indices,:,5]=dest
                image,mask=pixels.unpack(tile)
                def resize(im):return np.array(im.resize((64,64),Image.Resampling.NEAREST))
                changed=resize(Image.frombytes('L',image.size,bytes.fromhex(tile['changed'])))>0
                color=resize(image)
                if tint:color[:,:,:3]=color[:,:,:3]*(np.asarray(tint)/255.)
                color[~changed]=images[source][~changed]
                extra.append(color)
                glow=color.copy()
                glow[:,:,3]=np.rint(resize(mask)*63.75)
                maps[dest]=glow
            images=np.concatenate((images,np.stack(extra)))
        if self.vao:
            for obj in (self.vao,self.reverse_vao,self.order,self.reverse_order,
                        self.buffer,self.texture,self.blend_order,self.blend_vao,self.emission):
                if obj is not None:obj.release()
            self.vao=None
        self.pending=False
        if len(images)>self.ctx.info['GL_MAX_ARRAY_TEXTURE_LAYERS']:
            self.notice.emit('Слишком много текстур для видеокарты. Уменьшите область.')
            return
        self.texture=self.ctx.texture_array((64,64,len(images)),4,images.tobytes())
        self.texture.filter=gl.NEAREST,gl.NEAREST
        self.texture.repeat_x=self.texture.repeat_y=False
        self.program['hasEmission'].value=bool(maps)
        self.emission=None
        if maps:
            atlas=np.zeros_like(images)
            for layer,image in maps.items():
                atlas[layer]=image
                if layer<len(self.painted_images) and getattr(self.data[2],'sprites',{}).get(layer,(None,))[0] not in self.painted:
                    atlas[layer,:,:,3]=image[:,:,3]*.75
            self.emission=self.ctx.texture_array((64,64,len(images)),4,atlas.tobytes())
            self.emission.filter=gl.NEAREST,gl.NEAREST
        self.billboards=[]
        self.billboard_angles=None
        for index,(mode,origin) in getattr(self.data[2],'billboards',{}).items():
            j=np.flatnonzero(mesh[:,0,6]==index)[0]
            self.billboards.append((j,mode,origin,mesh[j,:,:3].copy()-origin))
        self.buffer=self.ctx.buffer(mesh.tobytes())
        layout=[(self.buffer,'3f 3f 1f','xyz','uv','id')]
        self.frame_ids={}
        alpha=images[:,:,:,3]
        transparent=((alpha>=31)&(alpha<255)).any(axis=(1,2))[mesh[:,0,5].astype(int)]
        self.blend_order=self.blend_vao=None
        self.sorted_eye=None
        indices=np.arange(len(mesh),dtype='u4')[:,None]*4+np.asarray(TRI,dtype='u4')
        if transparent.any():
            self.blend_mask=transparent
            self.blend_centers=mesh[transparent,:,:3].mean(axis=1)
            self.blend_indices=indices[transparent]
            self.blend_order=self.ctx.buffer(reserve=self.blend_indices.nbytes)
            self.blend_vao=self.ctx.vertex_array(self.program,layout,self.blend_order)
        visible=~transparent
        if hasattr(self.data[2],'buried'):visible &= ~self.data[2].buried
        indices=indices[visible].reshape(-1,3)
        self.opaque_count=len(indices)*3
        if not len(indices):indices=np.zeros((1,3),dtype='u4')
        self.order=self.ctx.buffer(indices.tobytes())
        self.reverse_order=self.ctx.buffer(indices[::-1].tobytes())
        self.vao=self.ctx.vertex_array(self.program,layout,self.order)
        self.reverse_vao=self.ctx.vertex_array(self.program,layout,self.reverse_order)

    def face_camera(self):
        angles=tuple(self.project['camera'][3:])
        if not self.billboards or self.billboard_angles==angles:return
        self.billboard_angles=angles
        az,el=np.radians(angles)
        mesh=self.data[0]
        for j,mode,origin,local in self.billboards:
            a=az if mode!='horizontal' else np.pi
            b=el if mode!='vertical' else 0.
            normal=-np.array([np.sin(a)*np.cos(b),np.sin(b),np.cos(a)*np.cos(b)])
            right=np.array([-np.cos(a),0.,np.sin(a)])
            mesh[j,:,:3]=origin+local@np.stack((right,np.cross(normal,right),normal))
            self.buffer.write(mesh[j].tobytes(),offset=j*mesh[j].nbytes)
        if self.blend_vao:
            self.blend_centers=mesh[self.blend_mask,:,:3].mean(axis=1)
            self.sorted_eye=None

    def basis(self):
        x,y,z,az,el=self.project['camera']
        a,b=np.radians([az,el])
        front=np.array([np.sin(a)*np.cos(b),np.sin(b),np.cos(a)*np.cos(b)])
        right=unit(np.cross(front,[0.,1.,0.]))
        return np.array([x,y,z],float),front,right,np.cross(right,front)

    def matrix(self):
        eye,f,r,u=self.basis()
        m=np.eye(4)
        m[:3,:3]=[r,u,-f]
        m[:3,3]=-m[:3,:3]@eye
        aspect=self.width()/self.height()
        k=1/math.tan(math.radians(35))
        return np.array([[k/aspect,0,0,0],[0,k,0,0],[0,0,-1.00005,-.020001],[0,0,-1,0]])@m

    def paintGL(self):
        if self.error:return
        ctx=self.ctx
        fbo=ctx.detect_framebuffer(self.defaultFramebufferObject())
        fbo.use()
        d=self.devicePixelRatioF()
        ctx.viewport=(0,0,round(self.width()*d),round(self.height()*d))
        ctx.enable_only(gl.DEPTH_TEST)
        ctx.clear(.09,.1,.12)
        if not self.project:return
        if self.pending or self.painted!=pixels.preview(self.project) or self.local_tiles!=self.project['block_paint']:self.upload()
        if not self.vao:return
        self.face_camera()
        project=self.project if self.surface_preview is None else dict(self.project,surfaces=self.surface_preview)
        game=None
        if self.game and self.lit:
            if self.settle.isActive() or self.handles.drag:
                self.preview_mode.emit('Правка · F8')
            else:
                game=self.prepare_game(project)
                if not game:
                    self.preview_mode.emit('Ошибка ZIP · F8')
                    return
                self.preview_mode.emit('Minecraft · FPS · F8' if self.game_fast else 'Minecraft · Баланс · F8')
        project=lighting.environment(project)
        lens=self.lit and (project['screen_blur'] or project['aperture'] or project['flakes']
                           or project['glitch'] or not game and project['bloom'])
        if lens:self.lens.begin(ctx.viewport[2:])
        ctx.clear(*lighting.rgb(project['sky']),alpha=1.)
        prog=self.program
        seconds=time.monotonic()%1200 if self.playhead is None else self.playhead
        n,data=lighting.params(project,seconds)
        if self.adaptive.isActive() or self.handles.drag:
            data['lcFx'][0]=min(8,data['lcFx'][0])
        prog['lcCount'].value=n
        prog['lcSurfaces'].value=len(project['surfaces'])
        for k in ('lcSize','lcEnv','lcFog','lcGrid','lcGrade','lcAir','lcFx'):
            prog[k].value=tuple(map(float,data[k]))
        prog['lcScreen'].value=(self.width()*d,self.height()*d)
        prog['lcTime'].value=seconds
        animations=getattr(self.data[2],'animations',{})
        tick=int(time.monotonic()*20)
        for layer,(frames,times) in animations.items():
            frame=int(np.searchsorted(times,tick%times[-1],side='right'))
            if self.frame_ids.get(layer)!=frame:
                self.texture.write(frames[frame].tobytes(),viewport=(0,0,layer,64,64,1))
                self.frame_ids[layer]=frame
        animate=self.measure or animations or self.lit and self.playhead is None and (
            project['dust'] or project['flakes'] or project['glitch'] or project['grain'] and project['moving_noise']
            or any(l['pulse'] or l.get('keys') for l in sequence.active(project)))
        interval=16 if self.measure else 33
        if self.animation.interval()!=interval:self.animation.setInterval(interval)
        if animate and not self.animation.isActive():self.animation.start()
        if not animate:self.animation.stop()
        limit=ctx.info['GL_MAX_TEXTURE_SIZE']
        atlas=bake.active(self.project)
        if self.atlas is None or self.baked is not atlas:
            words=np.asarray(atlas['words'] if atlas else [0],dtype='u4')
            w=min(limit,1024,len(words))
            h=(len(words)+w-1)//w
            if self.atlas is not None:self.atlas.release()
            self.atlas=ctx.texture((w,h),1,np.pad(words,(0,w*h-len(words))).tobytes(),dtype='u4')
            self.atlas.filter=gl.NEAREST,gl.NEAREST
            self.baked=atlas
        self.atlas.use(2)
        length=lighting.STRIDE*len(data['lcA'])
        width=min(1024,limit,max(lighting.STRIDE,length))
        height=max(1,(length+width-1)//width)
        if height>limit:
            self.notice.emit('Данные источников не помещаются в текстуру видеокарты')
            return
        if self.lights is None or self.lights.size!=(width,height):
            if self.lights is not None:self.lights.release()
            self.lights=ctx.texture((width,height),4,dtype='f4')
            self.lights.filter=gl.NEAREST,gl.NEAREST
            self.previous_records=None
        buffer=np.zeros((width*height,4),'f4')
        buffer[:length]=lighting.records(data).reshape(-1,4)
        payload=buffer.tobytes()
        if payload!=self.previous_records:
            self.lights.write(payload)
            self.previous_records=payload
        self.lights.use(1)
        vao,reverse,blend=self.vao,self.reverse_vao,self.blend_vao
        if game:
            prog,vao,reverse,blend=game
            if 'lcTime' in prog:prog['lcTime'].value=seconds
            if 'lcScreen' in prog:prog['lcScreen'].value=(self.width()*d,self.height()*d)
        prog['vp'].write(self.matrix().T.astype('f4').tobytes())
        if 'eye' in prog:prog['eye'].value=tuple(self.project['camera'][:3])
        prog['selected'].value=self.selected
        prog['lit'].value=int(self.lit)
        prog['splitAt'].value=self.split*self.width()*d/100
        prog['cut'].value=self.cut
        self.texture.use(0)
        if self.emission:self.emission.use(5)
        # Resolve the nearest non-transparent texel before evaluating the light loop.
        if self.opaque_count and self.prepass and self.lit and n>=4:
            prog['lit'].value=0
            vao.render()
            prog['lit'].value=1
            ctx.depth_func='=='
            # With equal depth the last triangle wins; preserve first-hit ordering.
            try:reverse.render()
            finally:ctx.depth_func='<'
        elif self.opaque_count:vao.render()
        if blend:
            eye=tuple(self.project['camera'][:3])
            if self.sorted_eye!=eye:
                distances=((self.blend_centers-eye)**2).sum(axis=1)
                self.blend_order.write(self.blend_indices[np.argsort(distances)[::-1]].tobytes())
                self.sorted_eye=eye
            ctx.enable(gl.BLEND)
            ctx.blend_func=gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA,gl.ONE,gl.ONE_MINUS_SRC_ALPHA
            try:blend.render()
            finally:ctx.disable(gl.BLEND)
        if lens:self.lens.finish(fbo,dict(project,bloom=0.) if game else project,self.split,seconds)
        now=time.perf_counter()
        elapsed=now-self.frame_start
        self.frames+=1
        if elapsed>=.75:
            if self.measure:
                mode=('ZIP: FPS' if self.game_fast else 'ZIP: Баланс') if game else f'{int(data["lcFx"][0])} шагов'
                self.metrics.emit(f' {self.frames/elapsed:.1f} FPS  ·  {1000*elapsed/self.frames:.1f} мс  ·  {mode} ')
            self.frame_start=now
            self.frames=0

    def pick(self,x,y):
        if not self.data:return None
        eye,f,r,u=self.basis()
        direction=unit(f+math.tan(math.radians(35))*((2*x-self.width())*r+(self.height()-2*y)*u)/self.height())
        mesh=self.data[0]
        a,b,_,c=mesh[:,:,:3].transpose(1,0,2)
        e1,e2=b-a,c-a
        h=np.cross(direction,e2)
        det=(e1*h).sum(1)
        s=eye-a
        q=np.cross(s,e1)
        with np.errstate(divide='ignore',invalid='ignore'):
            v=(s*h).sum(1)/det
            w=(q@direction)/det
            t=(e2*q).sum(1)/det
            mask=(v>=0)&(v<=1)&(w>=0)&(w<=1)&(t>.01)&(eye[1]+t*direction[1]<=self.cut)
        hits=np.flatnonzero(mask)
        for j in hits[np.argsort(t[hits])]:
            if hasattr(self.data[2],'buried') and self.data[2].buried[j]:continue
            uv=mesh[j,:,3:5]
            col,row=np.clip((64*(uv[0]+v[j]*(uv[1]-uv[0])+w[j]*(uv[3]-uv[0]))).astype(int),0,63)
            layer=int(mesh[j,0,5])
            pixels=self.painted_images[layer]
            if layer in getattr(self.data[2],'animations',{}):
                pixels=self.data[2].animations[layer][0][self.frame_ids.get(layer,0)]
            if pixels[row,col,3]>=31:
                return int(mesh[j,0,6]),(eye+direction*t[j]).tolist()

    def aim(self,at):
        eye,*_=self.basis()
        dx,dy,dz=unit(np.asarray(at)-eye)
        self.project['camera'][3:]=[float(np.degrees(np.arctan2(dx,dz))),float(np.degrees(np.arcsin(np.clip(dy,-.999,.999))))]
        self.update()

    def mousePressEvent(self,e):
        self.setFocus()
        if self.handles.drag:
            if e.button()==Qt.RightButton:self.handles.finish(True)
            return
        if e.button()==Qt.LeftButton and not self.placing:
            mouse=np.array(e.position().toTuple())
            hit=self.handles.hit(mouse)
            if hit:
                self.lightPicked.emit(hit[0])
                self.keys.clear()
                self.timer.stop()
                self.handles.begin(mouse,hit)
                self.drag=None
                return
        self.drag=e.position()
        if self.project and e.button()==Qt.MiddleButton and not e.modifiers()&Qt.ShiftModifier:
            eye,f,*_=self.basis()
            hit=self.pick(self.width()/2,self.height()/2)
            self.orbit=np.array(hit[1]) if hit else eye+f*4
        self.distance=0

    def mouseMoveEvent(self,e):
        if not self.project:return
        mouse=np.array(e.position().toTuple())
        if self.handles.drag:
            self.handles.move(mouse,e.modifiers())
            return
        if self.drag is None:
            hit=None if self.placing else self.handles.hit(mouse)
            if self.handles.hover!=hit:
                self.handles.hover=hit
                self.setCursor(Qt.OpenHandCursor if hit else Qt.ArrowCursor)
                self.handles.update()
            return
        delta=e.position()-self.drag
        self.drag=e.position()
        self.distance+=delta.manhattanLength()
        cam=self.project['camera']
        if e.buttons()&Qt.MiddleButton and self.orbit is not None:
            dist=np.linalg.norm(cam[:3]-self.orbit)
            cam[3]-=delta.x()*.23
            cam[4]=max(-89,min(89,cam[4]-delta.y()*.23))
            cam[:3]=(self.orbit-self.basis()[1]*dist).tolist()
        elif e.buttons()&Qt.MiddleButton:
            eye,_,r,u=self.basis()
            cam[:3]=(eye+.006*(-delta.x()*r+delta.y()*u)).tolist()
        else:
            cam[3]-=delta.x()*.23
            cam[4]=max(-89,min(89,cam[4]-delta.y()*.23))
        self.update()
        self.moved.emit()

    def mouseReleaseEvent(self,e):
        self.orbit=None
        if self.handles.drag:
            if e.button()==Qt.LeftButton:self.handles.finish()
            return
        if self.drag is None:return
        self.drag=None
        if self.distance<4 and e.button()==Qt.LeftButton:
            hit=self.pick(e.position().x(),e.position().y())
            if hit:self.picked.emit(*hit)

    def wheelEvent(self,e):
        if self.project and not self.handles.drag:
            eye,f,r,u=self.basis()
            x,y=e.position().toTuple()
            direction=unit(f+math.tan(math.radians(35))*((2*x-self.width())*r+(self.height()-2*y)*u)/self.height())
            self.project['camera'][:3]=(eye+direction*e.angleDelta().y()/480).tolist()
            self.update()
            self.moved.emit()

    def keyPressEvent(self,e):
        if self.handles.drag:return
        if e.key() in (Qt.Key_W,Qt.Key_A,Qt.Key_S,Qt.Key_D,Qt.Key_Q,Qt.Key_E,Qt.Key_Shift):
            self.keys.add(e.key())
            if not self.timer.isActive():
                self.time=time.perf_counter()
                self.timer.start()
        else:super().keyPressEvent(e)

    def keyReleaseEvent(self,e):
        if not e.isAutoRepeat():self.keys.discard(e.key())
        if not self.keys:self.timer.stop()

    def focusOutEvent(self,e):
        self.handles.finish()
        self.drag=None
        self.timer.stop()
        self.keys.clear()
        super().focusOutEvent(e)

    def step(self):
        if not self.project:return
        now=time.perf_counter()
        dt=min(.06,now-self.time)
        self.time=now
        eye,f,r,_=self.basis()
        key=lambda k:int(k in self.keys)
        v=f*(key(Qt.Key_W)-key(Qt.Key_S))+r*(key(Qt.Key_D)-key(Qt.Key_A))
        v[1]+=key(Qt.Key_E)-key(Qt.Key_Q)
        self.project['camera'][:3]=(eye+unit(v)*dt*(7 if key(Qt.Key_Shift) else 2.6)).tolist()
        self.update()
        self.moved.emit()
