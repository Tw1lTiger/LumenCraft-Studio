import math
import time

import moderngl as gl
import numpy as np
from PySide6.QtCore import Qt,Signal,QTimer
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from gizmo import Handles

import lighting
import bake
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
FS='''#version 330
uniform sampler2DArray tiles;
uniform vec3 eye;
uniform int selected;
uniform int lit;
uniform float splitAt;
uniform float cut;
in vec3 p;
in vec3 tex;
flat in int objectId;
out vec4 frag;
'''+lighting.shader()+'''
void main(){
    if(p.y>cut)discard;
    vec4 t=texture(tiles,tex);
    if(t.a<.12)discard;
    vec3 n=abs(normalize(cross(dFdx(p),dFdy(p))));
    vec3 base=t.rgb*(.74+.26*n.y+.09*n.z);
    vec3 col=lit==1 && gl_FragCoord.x>=splitAt?lcShade(base,p,eye):base;
    if(splitAt>0. && abs(gl_FragCoord.x-splitAt)<1.)col=vec3(1.,.8,.4);
    if(objectId==selected)col=mix(col,vec3(1,.68,.25),.38);
    frag=vec4(col,1.);
}'''


def unit(v):return v/max(1.e-8,np.linalg.norm(v))


class View(QOpenGLWidget):
    metrics=Signal(str)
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
            self.lights=None
            self.program['lcLights'].value=1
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

    def upload(self):
        mesh,images=self.data[:2]
        if self.vao:
            self.vao.release()
            self.reverse_vao.release()
            self.order.release()
            self.reverse_order.release()
            self.buffer.release()
            self.texture.release()
            self.vao=None
        self.pending=False
        if len(images)>self.ctx.info['GL_MAX_ARRAY_TEXTURE_LAYERS']:
            self.notice.emit('Слишком много текстур для видеокарты. Уменьшите область.')
            return
        self.texture=self.ctx.texture_array((64,64,len(images)),4,images.tobytes())
        self.texture.filter=gl.NEAREST,gl.NEAREST
        self.texture.repeat_x=self.texture.repeat_y=False
        self.buffer=self.ctx.buffer(mesh.tobytes())
        layout=[(self.buffer,'3f 3f 1f','xyz','uv','id')]
        indices=(np.arange(len(mesh),dtype='u4')[:,None]*4+np.asarray(TRI,dtype='u4')).reshape(-1,3)
        self.order=self.ctx.buffer(indices.tobytes())
        self.reverse_order=self.ctx.buffer(indices[::-1].tobytes())
        self.vao=self.ctx.vertex_array(self.program,layout,self.order)
        self.reverse_vao=self.ctx.vertex_array(self.program,layout,self.reverse_order)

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
        if self.pending:self.upload()
        if not self.vao:return
        ctx.clear(*lighting.rgb(self.project['sky']),alpha=1.)
        prog=self.program
        n,data=lighting.params(self.project)
        if self.adaptive.isActive() or self.handles.drag:
            data['lcFx'][0]=min(8,data['lcFx'][0])
        prog['lcCount'].value=n
        for k in ('lcSize','lcEnv','lcFog','lcGrid','lcGrade','lcAir','lcFx'):
            prog[k].value=tuple(map(float,data[k]))
        prog['lcScreen'].value=(self.width()*d,self.height()*d)
        prog['lcTime'].value=time.monotonic()%1200
        animate=self.measure or self.lit and (self.project['dust'] or any(l['enabled'] and l['pulse'] for l in self.project['lights']))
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
        length=lighting.STRIDE*n
        width=min(1024,limit,max(lighting.STRIDE,length))
        height=max(1,(length+width-1)//width)
        if height>limit:
            self.notice.emit('Данные источников не помещаются в текстуру видеокарты')
            return
        if self.lights is None or self.lights.size!=(width,height):
            if self.lights is not None:self.lights.release()
            self.lights=ctx.texture((width,height),4,dtype='f4')
            self.lights.filter=gl.NEAREST,gl.NEAREST
        pixels=np.zeros((width*height,4),'f4')
        pixels[:length]=lighting.records(data).reshape(-1,4)
        self.lights.write(pixels.tobytes())
        self.lights.use(1)
        prog['vp'].write(self.matrix().T.astype('f4').tobytes())
        prog['eye'].value=tuple(self.project['camera'][:3])
        prog['selected'].value=self.selected
        prog['lit'].value=int(self.lit)
        prog['splitAt'].value=self.split*self.width()*d/100
        prog['cut'].value=self.cut
        self.texture.use(0)
        # Resolve the nearest non-transparent texel before evaluating the light loop.
        if self.prepass and self.lit and n>=4:
            prog['lit'].value=0
            self.vao.render()
            prog['lit'].value=1
            ctx.depth_func='=='
            # With equal depth the last triangle wins; preserve first-hit ordering.
            try:self.reverse_vao.render()
            finally:ctx.depth_func='<'
        else:self.vao.render()
        now=time.perf_counter()
        elapsed=now-self.frame_start
        self.frames+=1
        if elapsed>=.75:
            if self.measure:
                self.metrics.emit(f' {self.frames/elapsed:.1f} FPS  ·  {1000*elapsed/self.frames:.1f} мс  ·  {int(data["lcFx"][0])} шагов ')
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
        for j in np.argsort(np.where(mask,t,np.inf)):
            if not mask[j]:break
            uv=mesh[j,:,3:5]
            col,row=np.clip((64*(uv[0]+v[j]*(uv[1]-uv[0])+w[j]*(uv[3]-uv[0]))).astype(int),0,63)
            if self.data[1][int(mesh[j,0,5]),row,col,3]>=31:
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
