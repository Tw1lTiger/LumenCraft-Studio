"""Viewport handles in logical pixels. The drag plane is frozen on mouse-down."""
import math
import numpy as np
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget
from skin import AXES, ACCENT, COAL, INK, KINDS, icon
from scene import rotation
import lighting
import sequence

ANGLES=np.linspace(0,2*math.pi,121)
CIRCLE=np.array([np.cos(ANGLES),np.sin(ANGLES)])


def reference(axis):
    up=[0,0,1] if abs(axis[1])>.98 else [0,1,0]
    right=np.cross(axis,up)
    return right/np.linalg.norm(right)


class Handles(QWidget):
    def __init__(self,view):
        super().__init__(view)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.view=view
        self.index=-1
        self.mode='pos'
        self.hover=self.drag=None
        self.snap=False

    # -1 means no selection; -2, -3, ... refer to environment spheres.
    def item(self,index):
        p=self.view.project
        return p['spheres'][-index-2] if index<=-2 else p['lights'][index]

    def anchor(self,index):
        pos=np.asarray(self.item(index)['pos'],float)
        if index<=-2:
            if self.drag and self.drag['handle'][0]==index and 'anchor_offset' in self.drag:
                return pos+self.drag['anchor_offset']
            eye,front,*_=self.view.basis()
            if np.linalg.norm(pos-eye)<=self.item(index)['radius'] and (pos-eye)@front<max(.15,np.linalg.norm(pos-eye)*.86):
                return eye+front*max(1.,self.item(index)['radius'])
        return pos

    def layout_points(self):
        v=self.view
        if not v.project or self.isHidden():return {},{},None
        vp=v.matrix()
        size=np.array([v.width(),v.height()])*.5
        def project(p):
            q=vp@np.array([*p,1.])
            if q[3]<=.02:return None
            return size+q[:2]/q[3]*size*[1,-1]
        marks={}
        for i,l in enumerate(v.project['lights']):
            if not l.get('visible',True) or not sequence.visible(v.project,l) or sequence.locked(v.project,l):continue
            pos=project(l['pos'])
            if pos is not None:marks[i]=pos
        for j,s in enumerate(v.project['spheres']):
            index=-2-j
            if index!=self.index and not s['enabled']:continue
            pos=project(self.anchor(index) if index==self.index else s['pos'])
            if pos is not None:marks[index]=pos
        if self.index not in marks:return marks,{},None
        light=self.item(self.index)
        target=project(light['target']) if light.get('kind',0) not in (0,6) else None
        if self.mode in ('rotate','scale'):return marks,{},target
        pivot=target if self.mode=='target' else marks.get(self.index)
        arrows={}
        if pivot is not None:
            eye,f,r,u=v.basis()
            rel=self.anchor(self.index)-eye if self.mode=='pos' else np.subtract(light[self.mode],eye)
            depth=rel@f
            # Derivative of perspective division at the selected point.
            for i in range(3):
                direction=np.array([r[i]-(rel@r)*f[i]/depth,-u[i]+(rel@u)*f[i]/depth])
                length=np.linalg.norm(direction)
                if length<.045:continue
                delta=direction/length*np.clip(88*length,49,94)
                # A foreshortened pair can otherwise have identical hit regions.
                def fit(vec):
                    # Keep the axis label on-screen in a narrow viewport.
                    n=vec/np.linalg.norm(vec)
                    room=np.where(n>0,2*size-pivot,pivot)
                    available=np.min(room/np.maximum(np.abs(n),1e-6))-23
                    return n*np.clip(available,33,np.linalg.norm(vec))
                def score(vec):
                    tip=pivot+vec
                    clipped=np.any(tip<20) or np.any(tip>size*2-20)
                    crowd=max((vec@prev/(np.linalg.norm(vec)*np.linalg.norm(prev))
                               for prev in arrows.values()),default=-1)
                    return 2*int(clipped)+int(crowd>.88)
                arrows[i]=min((fit(delta),fit(-delta)),key=score)
        return marks,arrows,target

    def rings(self):
        _,front,right,up=self.view.basis()
        projection=np.array([right,-up])
        for axis in range(3):
            m=projection[:,[(axis+1)%3,(axis+2)%3]]
            # Widen edge-on rings just enough for a stable mouse angle.
            u,s,v=np.linalg.svd(m)
            s[1]=max(.18,s[1])
            yield axis,(u*s)@v*(74+axis*6)

    @staticmethod
    def planes(pivot,arrows):
        """A two-axis pad is usable only when its projected axes are distinct."""
        for normal in range(3):
            a,b=(normal+1)%3,(normal+2)%3
            if a not in arrows or b not in arrows:continue
            u,v=arrows[a],arrows[b]
            u,v=u/np.linalg.norm(u),v/np.linalg.norm(v)
            if abs(u@v)>.68:continue
            center=pivot+24*(u+v)
            yield normal,center

    def frame(self):
        if self.isHidden() or self.mode not in ('pos','scale') or self.index==-1:return {}
        if self.index<=-2:
            origin=self.layout_points()[0].get(self.index)
            if origin is None:return {}
            eye,front,*_=self.view.basis()
            depth=(self.anchor(self.index)-eye)@front
            units=depth*2*math.tan(math.radians(35))/self.view.height()
            radius=self.item(self.index)['radius']
            span=np.clip(radius/units,30 if self.mode=='scale' else 120,.42*min(self.width(),self.height()))
            return {d:(origin+np.array(d)*span,max(units,radius/span),None)
                    for d in ((1,0),(-1,0),(0,1),(0,-1))}
        light=self.view.project['lights'][self.index]
        if sequence.locked(self.view.project,light) or not sequence.visible(self.view.project,light):return {}
        if light['kind'] not in lighting.AREA or not light.get('visible',True):return {}
        n=np.subtract(light['target'],light['pos'])
        n=n/np.linalg.norm(n) if np.linalg.norm(n)>.0001 else np.array([0.,-1.,0.])
        r=reference(n)
        roll=light.get('roll',0.)
        u=r*math.cos(roll)+np.cross(n,r)*math.sin(roll)
        basis=np.column_stack((u,np.cross(u,n)))
        vp=self.view.matrix()
        size=np.array([self.width(),self.height()])*.5
        result={}
        for x,y in ((-1,-1),(0,-1),(1,-1),(1,0),(1,1),(0,1),(-1,1),(-1,0)):
            pos=light['pos']+basis@[x*light['width'],y*light['height']]
            q=vp@np.r_[pos,1.]
            if q[3]<=.02:continue
            point=size+size*[1,-1]*q[:2]/q[3]
            # Frozen screen derivative for each signed half-extent.
            b=vp[:,:3]@basis*[x,y]
            jac=(size*[1,-1])[:,None]*(b[:2]-np.outer(q[:2]/q[3],b[3]))/q[3]
            result[x,y]=(point,jac,b[3]/q[3])
        return result

    def hit(self,mouse):
        marks,arrows,target=self.layout_points()
        if self.drag:return self.drag['handle']
        origin=marks.get(self.index)
        if origin is not None and (self.mode=='scale' or self.index<=-2):
            for side,(pt,*_) in self.frame().items():
                if np.max(abs(mouse-pt))<=8:return self.index,'size',side
        if self.mode=='rotate' and origin is not None:
            distance,axis=min((np.linalg.norm((m@CIRCLE).T+origin-mouse,axis=1).min(),i)
                              for i,m in self.rings())
            if distance<8:return (self.index,'rotate',axis)
        pivot=origin if self.mode=='pos' else target if self.mode=='target' else None
        if self.mode!='rotate' and pivot is not None and np.linalg.norm(mouse-pivot)<14:
            return (self.index,self.mode,None)
        if target is not None and np.linalg.norm(mouse-target)<11:return (self.index,'target',None)
        if pivot is not None:
            for normal,c in self.planes(pivot,arrows):
                if np.max(np.abs(mouse-c))<=8:return (self.index,self.mode,normal+3)
            for i,d in arrows.items():
                rel=mouse-pivot
                closest=np.clip(rel@d/(d@d),.16,1+12/np.linalg.norm(d))*d
                if np.linalg.norm(rel-closest)<9:return (self.index,self.mode,i)
        if origin is not None and self.mode=='pos':
            for side,(pt,*_) in self.frame().items():
                if np.max(abs(mouse-pt))<=8:return self.index,'size',side
        for i,p in marks.items():
            if np.linalg.norm(mouse-p)<14:return (i,'pos',None)

    def begin(self,mouse,handle):
        index,key,axis=handle
        v=self.view
        l=self.item(index)
        if index>=0 and (sequence.locked(v.project,l) or not sequence.visible(v.project,l)):return
        eye,f,r,u=v.basis()
        if key=='size':
            _,jac,depth_gradient=self.frame()[axis]
            self.drag=dict(handle=handle,start=mouse,jac=jac,depth_gradient=depth_gradient,
                           original={'radius':l['radius']} if index<=-2 else
                           {k:l[k] for k in ('width','height','legacy','linked')})
            self.hover=handle
            v.setCursor(Qt.ClosedHandCursor)
            return
        base=self.anchor(index) if index<=-2 else np.array(l['pos' if key=='rotate' else key],float)
        depth=(base-eye)@f
        scale=2*math.tan(math.radians(35))/v.height()
        self.drag=dict(handle=handle,start=mouse,depth=depth,
                       ray=(base-eye)/depth,front=f,right=r,up=u,scale=scale,
                        pos=np.array(l['pos'],float),target=np.array(l.get('target',l['pos']),float))
        if index<=-2:
            self.drag['original']={'pos':list(l['pos'])}
            self.drag['anchor_offset']=base-self.drag['pos']
        if key=='rotate':
            center=self.layout_points()[0][index]
            inverse=np.linalg.inv(dict(self.rings())[axis])
            x,y=inverse@(mouse-center)
            self.drag.update(center=center,inverse=inverse,angle=0.,shown=0.,
                             previous=math.atan2(y,x),roll=l.get('roll',0.))
        self.hover=handle
        v.setCursor(Qt.ClosedHandCursor)
        self.update()

    def move(self,mouse,mods):
        d=self.drag
        index,key,axis=d['handle']
        if key=='size':
            src=d['original']
            offset=mouse-d['start']
            if index<=-2:
                change=float(offset@axis)*d['jac']
                if mods & Qt.ShiftModifier:change*=.1
                if self.snap or mods & Qt.ControlModifier:change=round(change*4)/4
                self.item(index)['radius']=min(256.,max(.05,src['radius']+change))
                self.view.transformed.emit()
                self.view.update()
                return
            # Undo perspective division at the dragged point, not at the center.
            jac=d['jac']-np.outer(offset,d['depth_gradient'])
            delta=np.linalg.pinv(jac,rcond=.035)@offset
            if mods & Qt.ShiftModifier:delta*=.1
            if self.snap or mods & Qt.ControlModifier:delta=np.round(delta*4)/4
            w=src['width']+float(delta[0]) if axis[0] else src['width']
            h=src['height']+float(delta[1]) if axis[1] else src['height']
            driver='height' if not axis[0] else 'width' if not axis[1] else None
            self.view.project['lights'][index].update(lighting.dimensions(src,w,h,driver))
            self.view.transformed.emit()
            self.view.update()
            return
        if key=='rotate':
            self.turn(mouse,mods)
            return
        dx,dy=(mouse-d['start'])*d['scale']
        if mods & Qt.ShiftModifier:dx,dy=dx*.1,dy*.1
        offset=d['right']*dx-d['up']*dy
        if axis is None:
            shift=d['depth']*offset
        elif axis>=3:
            # Intersect the cursor ray with the plane through the grab point.
            normal=axis-3
            ray=d['ray']+offset
            if abs(ray[normal])<1e-4:return
            shift=d['depth']*(offset-ray*offset[normal]/ray[normal])
            shift[normal]=0
        else:
            # Solve for the point on the world axis nearest the mouse ray.
            ray=d['ray']+offset
            a=np.eye(3)[axis]
            projected=a-ray*(a@ray)/(ray@ray)
            denominator=projected@projected
            if denominator<1e-5:return
            shift=a*(d['depth']*(offset@projected)/denominator)
        if self.snap or mods & Qt.ControlModifier:
            shift=np.round(shift*4)/4
        if shift@d['front']+d['depth']<.05:return
        l=self.item(index)
        l[key]=(d[key]+shift).tolist()
        if key=='pos' and index>=0:l['target']=(d['target']+shift).tolist()
        self.view.transformed.emit()
        self.view.update()

    def turn(self,mouse,mods):
        d=self.drag
        index,_,axis=d['handle']
        x,y=d['inverse']@(mouse-d['center'])
        if math.hypot(x,y)<.1:return
        a=math.atan2(y,x)
        step=math.remainder(a-d['previous'],math.tau)
        d['previous']=a
        d['angle']+=math.degrees(step)*(.1 if mods & Qt.ShiftModifier else 1)
        degrees=d['angle']
        if self.snap or mods & Qt.ControlModifier:degrees=round(degrees/15)*15
        d['shown']=degrees
        light=self.view.project['lights'][index]
        delta=d['target']-d['pos']
        if np.linalg.norm(delta)<.0001:delta=np.array([0.,-1.,0.])
        rot=rotation(axis,degrees)
        light['target']=(d['pos']+rot@delta).tolist()
        if light['kind'] in lighting.AREA:
            # Rotate the rectangle as well as its normal, including pure roll.
            n=delta/np.linalg.norm(delta)
            r=reference(n)
            rotated=rot@(r*math.cos(d['roll'])+np.cross(n,r)*math.sin(d['roll']))
            n=rot@n
            r=reference(n)
            light['roll']=math.atan2(rotated@np.cross(n,r),rotated@r)
        if degrees==0:
            light['target']=d['target'].tolist()
            light['roll']=d['roll']
        self.view.transformed.emit()
        self.view.update()

    def finish(self,cancel=False):
        if not self.drag:return
        d,self.drag=self.drag,None
        index=d['handle'][0]
        l=self.item(index)
        before=d.get('original') or {k:d[k].tolist() for k in ('pos','target')}
        if 'roll' in d:before['roll']=d['roll']
        if cancel:l.update(before)
        self.hover=None
        self.view.unsetCursor()
        if any(l.get(k,0.)!=before[k] for k in before):
            self.view.committed.emit(dict(sphere=-index-2,**before) if index<=-2 else before)
        self.view.transformed.emit()
        self.view.update()

    def paintEvent(self,event):
        if not self.view.project:return
        marks,arrows,target=self.layout_points()
        origin=marks.get(self.index)
        pivot=origin if self.mode=='pos' else target if self.mode=='target' else None
        q=QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        font=q.font()
        font.setBold(True)
        q.setFont(font)
        def box(p,h=10):return QRectF(p[0]-h,p[1]-h,h*2,h*2)
        def line(a,b,col,width=2):
            q.setPen(QPen(QColor(col),width))
            q.drawLine(QPointF(*a),QPointF(*b))
        if self.view.project.get('spheres'):
            vp=self.view.matrix()
            size=np.array([self.width(),self.height()])*.5
            for j,sphere in enumerate(self.view.project['spheres']):
                selected=self.index==-2-j
                if not sphere['enabled'] and not selected:continue
                center=np.array(sphere['pos'])
                radius=sphere['radius']
                if not selected and np.linalg.norm(center-self.view.basis()[0])<=radius:continue
                for axis in range(3):
                    prev=None
                    for angle in np.linspace(0,np.pi*2,65):
                        pos=center+radius*np.roll([np.sin(angle),np.cos(angle),0.],axis)
                        point=vp@np.r_[pos,1.]
                        cur=size+point[:2]/point[3]*size*[1,-1] if point[3]>.05 else None
                        if cur is not None and prev is not None:line(prev,cur,'#85aadfff',1)
                        prev=cur
                mid=vp@np.r_[center,1.]
                if mid[3]>.05:
                    q.setPen(QColor('#aadfff'))
                    q.drawText(QPointF(*(size+mid[:2]/mid[3]*size*[1,-1]+[17,-17])),sphere['name'])
        if not self.drag:
            _,front,right,up=self.view.basis()
            center=np.array([58,self.height()-58])
            labels={}
            for i in np.argsort(abs(front)):
                tip=center+np.array([right[i],-up[i]])*40
                line(center,tip,COAL,5)
                line(center,tip,AXES[i],3)
                # Offset only the label, never the projected axis itself.
                if any(np.max(abs(pt-tip))<20 for pt in labels.values()):
                    tip=center+(tip-center)*.4
                labels[i]=tip
            for i,tip in labels.items():
                q.fillRect(box(tip,9),QColor(COAL))
                q.setPen(QColor(AXES[i]))
                q.drawText(box(tip,9),Qt.AlignCenter,'XYZ'[i])
        if origin is not None:
            frame=self.frame()
            for side,(pt,*_) in frame.items():
                x,y=side
                for other in ((x+1,y),(x,y+1)):
                    if other in frame:
                        line(pt,frame[other][0],COAL,3)
                        line(pt,frame[other][0],ACCENT,1.5)
            for side,(pt,*_) in frame.items():
                q.fillRect(box(pt,6),QColor(COAL))
                q.fillRect(box(pt,4),QColor(INK if self.hover==(self.index,'size',side) else ACCENT))
        if target is not None and origin is not None:
            for width,col in [(2,COAL),(1,ACCENT)]:
                q.setPen(QPen(QColor(col),width,Qt.DashLine))
                q.drawLine(QPointF(*origin),QPointF(*target))
            q.setBrush(QColor(COAL))
            q.setPen(QPen(QColor(ACCENT),2))
            q.drawEllipse(box(target,8))
            q.drawEllipse(box(target,3))
        for i,p in marks.items():
            if not self.rect().adjusted(-16,-16,16,16).contains(QPointF(*p).toPoint()):continue
            if i<=-2:
                q.setPen(QPen(QColor(ACCENT if i==self.index else '#aadfff'),2))
                q.setBrush(QColor(COAL))
                q.drawEllipse(box(p,12))
                q.drawEllipse(box(p,5))
                if i==self.index:
                    q.drawText(QPointF(*(p+[17,28])),f"R {self.item(i)['radius']:.2f}")
                continue
            l=self.view.project['lights'][i]
            q.setOpacity(1. if l['enabled'] or i==self.index else .55)
            q.setBrush(QColor(COAL))
            q.setPen(QPen(QColor(INK if self.hover and self.hover[0]==i else ACCENT if i==self.index else l['color']),2 if i==self.index else 1))
            q.drawRect(box(p,13))
            icon(KINDS[l['kind']],l['color']).paint(q,box(p,8).toRect())
        q.setOpacity(1.)
        if self.mode=='rotate' and origin is not None:
            for axis,m in self.rings():
                color=ACCENT if self.hover==(self.index,'rotate',axis) else AXES[axis]
                points=(m@CIRCLE).T+origin
                poly=QPolygonF([QPointF(*point) for point in points])
                for width,c in ((5,COAL),(2.5,color)):
                    q.setPen(QPen(QColor(c),width))
                    q.drawPolyline(poly)
                rect=box(points[12+axis*38],9)
                q.fillRect(rect,QColor(COAL))
                q.setPen(QColor(color))
                q.drawText(rect,Qt.AlignCenter,'XYZ'[axis])
        elif pivot is not None:
            for normal,c in self.planes(pivot,arrows):
                col=ACCENT if self.hover==(self.index,self.mode,normal+3) else AXES[normal]
                q.fillRect(box(c,8),QColor(COAL))
                q.fillRect(box(c,6),QColor(col))
                q.fillRect(box(c,4),QColor(COAL))
            for i,d in arrows.items():
                col=ACCENT if self.hover==(self.index,self.mode,i) else AXES[i]
                n=d/np.linalg.norm(d)
                perp=np.array([-n[1],n[0]])
                tip=pivot+d
                for w,c in ((6,COAL),(3,col)):line(pivot+n*14,tip-n*6,c,w)
                q.setPen(QPen(QColor(COAL),1.4))
                q.setBrush(QColor(col))
                q.drawPolygon(QPolygonF([QPointF(*a) for a in [tip,tip-n*15+perp*7,tip-n*15-perp*7]]))
                rect=box(tip+n*12,9)
                q.fillRect(rect,QColor(COAL))
                q.setPen(QColor(col))
                q.drawText(rect,Qt.AlignCenter,'XYZ'[i])
        if self.drag:
            idx,key,axis=self.drag['handle']
            if key=='size':
                l=self.item(idx)
                text=f"Радиус {l['radius']:.3f}" if idx<=-2 else f"{l['width']:.3f} × {l['height']:.3f}"
            elif key=='rotate':
                text=f"{'XYZ'[axis]}   {self.drag['shown']:+.1f}°"
            else:
                delta=np.subtract(self.item(idx)[key],self.drag[key])
                text='    '.join(f'{k} {x:+.3f}' for k,x in zip('XYZ',delta))
            rect=QRectF(12,self.height()-42,q.fontMetrics().horizontalAdvance(text)+24,30)
            q.fillRect(rect,QColor(COAL))
            q.setPen(QColor(INK))
            q.drawText(rect,Qt.AlignCenter,text)
        q.end()
