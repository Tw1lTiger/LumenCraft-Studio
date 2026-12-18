// Shared viewport and vanilla shader. Position relative to the selection minimum.
float lcCone(vec3 v,vec3 axis,float slope,float blend){
    float t=dot(axis,v);
    float r=length(v-axis*t)/(.065+max(t,0.)*slope);
    return smoothstep(-.02,.06,t)*(1.-smoothstep(1.-max(.001,blend),1.,r));
}
vec3 lcRight(vec3 axis,float roll){
    vec3 u=normalize(cross(axis,abs(axis.y)>.98?vec3(0,0,1):vec3(0,1,0)));
    return u*cos(roll)+cross(axis,u)*sin(roll);
}
float lcEdge(vec2 xy,vec2 extent,float legacyAspect){
    if(legacyAspect>0.)return max(abs(xy.x),abs(xy.y)*legacyAspect)/extent.x;
    vec2 uv=abs(xy)/extent;
    return max(uv.x,uv.y);
}
float lcWindow(vec3 v,vec3 axis,vec3 u,vec2 extent,float legacyAspect,vec4 frame){
    vec2 xy=vec2(dot(u,v),dot(cross(u,axis),v));
    float t=dot(axis,v);
    float edge=lcEdge(xy,extent,legacyAspect);
    float bars=1.;
    if(frame.y>.5){
        float pitch=2.*extent.y/(frame.y+1.);
        float mid=(frame.y-1.)*.5;
        float y=xy.y-frame.z;
        float nearest=clamp(round(y/pitch+mid),0.,frame.y-1.)-mid;
        bars=smoothstep(.02,.11,min(abs(xy.x),abs(y-nearest*pitch)*.13/frame.w));
    }
    return smoothstep(-.18,.08,t)*(1.-smoothstep(.78,1.12,edge))*(.44+.56*bars);
}
// Clip the view segment to the light's depth first. The nearest point on
// the projected axis remains visible even for sub-block shafts between vertices.
float lcShaft(vec3 o,vec3 dir,float endRay,vec3 axis,float reach,float radius,float slope,float blend,float scatter){
    float z=dot(o,axis),dz=dot(dir,axis);
    vec2 t=(vec2(0.,reach)-z)/(abs(dz)<.00001?.00001:dz);
    float lo=max(0.,min(t.x,t.y)),hi=min(endRay,max(t.x,t.y));
    if(hi<=lo)return 0.;
    vec3 v=dir-axis*dz;
    float vv=dot(v,v);
    float mid=vv<.00001?.5*(lo+hi):clamp(-dot(o,v)/vv,lo,hi);
    float depth=clamp(z+dz*mid,0.,reach);
    float width=.065+depth*slope;
    float r=length(o+dir*mid-axis*depth)/width;
    if(r>=1.)return 0.;
    float edge=1.-smoothstep(1.-max(.001,blend),1.,r);
    float core=exp(-r*r/mix(.006,.12,scatter));
    float chord=width*sqrt(max(0.,1.-r*r)/max(.001,vv));
    float span=min(hi,mid+chord)-max(lo,mid-chord);
    float density=mix(.045,.28,scatter)+core*mix(.95,.58,scatter);
    return edge*density*(1.-smoothstep(0.,radius,depth))*(1.-exp(-2.*span/width));
}
float lcShaftWindow(vec3 o,vec3 dir,float endRay,vec3 axis,vec3 right,vec2 extent,float reach,float radius,vec4 frame){
    mat3 basis=transpose(mat3(right,cross(right,axis),axis));
    vec3 q=basis*o,v=basis*dir;
    vec3 inv=1./mix(v,vec3(.00001),lessThan(abs(v),vec3(.00001)));
    vec3 a=(vec3(-extent,0.)-q)*inv,b=(vec3(extent,reach)-q)*inv;
    vec3 nearT=min(a,b),farT=max(a,b);
    float lo=max(0.,max(nearT.x,max(nearT.y,nearT.z)));
    float hi=min(endRay,min(farT.x,min(farT.y,farT.z)));
    if(hi<=lo)return 0.;
    vec3 h=q+v*(.5*(lo+hi));
    float scatter=fract(frame.x)*4.;
    float bars=1.;
    if(frame.y>.5){
        float pitch=2.*extent.y/(frame.y+1.),mid=(frame.y-1.)*.5;
        float y=h.y-frame.z;
        float dy=y-(clamp(round(y/pitch+mid),0.,frame.y-1.)-mid)*pitch;
        float penumbra=scatter*h.z*.045;
        bars=mix(.06,.3,scatter)+(1.-mix(.06,.3,scatter))*smoothstep(.015,.07+penumbra,min(abs(h.x),abs(dy)*.13/frame.w));
    }
    float edge=max(abs(h.x)/extent.x,abs(h.y)/extent.y);
    return bars*(1.-smoothstep(1.-.02-.23*scatter,1.,edge))*(1.-smoothstep(0.,radius,h.z))*(1.-exp(-(1.+1.8*scatter)*(hi-lo)))*.72;
}
vec3 lcBounce(int base,vec3 uv,ivec3 grid){
    vec3 q=clamp(uv*vec3(grid)-.5,vec3(0.),vec3(grid)-1.);
    vec3 total=vec3(0.);
    for(int i=0;i<8;i++){
        ivec3 bit=ivec3(i&1,(i>>1)&1,i>>2);
        ivec3 cell=min(ivec3(q)+bit,grid-1);
        vec3 weight=mix(1.-fract(q),fract(q),vec3(bit));
        uint word=lcWord(base+(cell.x*grid.y+cell.y)*grid.z+cell.z);
        vec3 c=vec3(word&255u,(word>>8)&255u,(word>>16)&255u)/128.;
        total+=c*c*weight.x*weight.y*weight.z;
    }
    return total;
}
float lcShadow(vec3 v,vec3 axis,vec3 right,vec3 up,vec2 extent,float kind,int start,int res,float softness){
    if(res==0)return 1.;
    vec2 uv;
    float d;
    if(kind==2.||kind==4.){
        uv=vec2(dot(v,right),dot(v,up))/extent;
        d=dot(v,axis);
        if(max(abs(uv.x),abs(uv.y))>1. || d<=0.)return 1.;
    }else{
        d=length(v);
        vec3 a=abs(v);
        vec3 local=v;
        int face=0;
        if(a.y>a.x && a.y>=a.z){local=v.yzx;face=2;}
        else if(a.z>a.x && a.z>a.y){local=v.zxy;face=4;}
        uv=local.yz/max(.0001,abs(local.x));
        start+=(face+(local.x<0.?1:0))*res*res/2;
    }
    vec2 xy=(uv*.5+.5)*float(res)-.5;
#ifdef LC_COMPACT
    uvec4 depths=lcFace(start/8);
#endif
    float sum=0.;
    for(int i=0;i<4;i++){
        ivec2 bit=ivec2(i&1,i>>1);
        ivec2 cell=clamp(ivec2(floor(xy))+bit,ivec2(0),ivec2(res-1));
#ifdef LC_COMPACT
        uint code=(depths[cell.y]>>(8*cell.x))&255u;
        float hit=code==255u?512.:exp2(float(code)/28.)-1.;
#else
        int index=cell.y*res+cell.x;
        uint pair=lcWord(start+index/2);
        float hit=float((pair>>((index&1)*16))&65535u)/128.;
#endif
        vec2 w=mix(1.-fract(xy),fract(xy),vec2(bit));
        float bias=.025+min(.12,d*.6/float(res));
        float transition=.008+softness*.14;
#ifdef LC_COMPACT
        // A four-texel window map cannot resolve individual blocker steps.
        if(kind==2.)transition+=softness*min(.8,max(extent.x,extent.y)*.5);
#endif
        sum+=w.x*w.y*(1.-smoothstep(hit+bias,hit+bias+transition,d));
    }
#ifdef LC_COMPACT
    if(kind==2. && softness>0.){
        float edge=max(abs(uv.x),abs(uv.y));
        return mix(sum,1.,smoothstep(1.-.35*softness,1.,edge));
    }
#endif
    return mix(step(.5,sum),sum,softness);
}
float lcFogDistance(vec3 eye,vec3 dir,float endRay,vec3 ext,bool box){
    vec2 interval;
    if(box){
        vec3 inv=1./mix(dir,vec3(.000001),lessThan(abs(dir),vec3(.000001)));
        vec3 a=(-ext-eye)*inv,b=(ext-eye)*inv;
        vec3 lo=min(a,b),hi=max(a,b);
        interval=vec2(max(max(lo.x,lo.y),lo.z),min(min(hi.x,hi.y),hi.z));
    }else{
        float t=-dot(eye,dir);
        float h=sqrt(max(0.,t*t-dot(eye,eye)+ext.z*ext.z));
        interval=vec2(t-h,t+h);
    }
    return max(0.,min(endRay,interval.y)-max(0.,interval.x));
}
float lcHaze(vec3 eye,vec3 dir,float distanceToEye,vec3 size,vec4 air,float density,float height){
    float path=lcFogDistance(eye-size*.5,dir,distanceToEye,size*.5,true);
    return 1.-exp(-max(0.,min(path,air.y)-air.x)*density*(1.-smoothstep(air.z,air.z+1.,height)));
}
float lcRand(vec2 cell){
    vec3 h=fract(vec3(cell.xyx)*vec3(.1031,.103,.0973));
    h+=dot(h,h.yzx+33.33);
    return fract((h.x+h.y)*h.z);
}
vec3 lcLocal(vec3 albedo,vec3 p,vec3 eye,vec3 n,vec3 lcSize,vec2 lcEnv,vec3 lcFog,int first,int last,
             int surfaces,int base,vec4 grid,vec4 grade,vec4 air,vec4 fx,vec4 lens,vec3 shafts,bool interpolated){
    vec3 ray=p-eye;
    float distanceToEye=max(length(ray),.0001);
    vec3 dir=ray/distanceToEye;
    float finish=0.;
#ifndef LC_VERTEX
    vec3 material=vec3(0.);
    // Probe just behind the visible face, so adjacent blocks can differ.
    vec3 normal=dot(n,dir)>0.?-n:n;
    for(int j=last+surfaces-1;j>=last;j--){
        vec4 low=lcRead(j,0),high=lcRead(j,1);
        vec3 tolerance=mix(vec3(.0001),vec3(.002),lessThan(high.xyz-low.xyz,vec3(.004)));
        vec3 q=p-normal*.0006;
        if(any(lessThan(q,low.xyz-tolerance))||any(greaterThan(q,high.xyz+tolerance)))continue;
        vec4 tint=lcRead(j,2);
        albedo*=tint.rgb;
        material=vec3(low.w,high.w,tint.a);
        finish=lcRead(j,3).x;
        break;
    }
    float jitter=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
#else
    vec3 material=vec3(0.);
    vec3 normal=vec3(0.);
    float jitter=.5;
#endif
    vec3 col;
    vec4 localFog=vec4(0.);
#ifdef LC_INTERPOLATE
    if(interpolated){
        col=albedo*(lcMultiplier*(finish==3.?.25:1.)+material.z)+lcAdditive.rgb;
        localFog=lcVolume;
    }else{
#endif
    vec3 surfaceColor=albedo;
    albedo*=finish==3.?.25:(finish==2.?.48:1.);
    vec3 result=albedo*lcEnv.x*vec3(1.,.9,.85)+surfaceColor*material.z;
    if(grid.w>0.)result+=albedo*air.w*lcBounce(base,p/lcSize,ivec3(grid.xyz));
    vec3 mist=vec3(0.);
    for(int i=first;i<last;i++){
#ifdef LC_VERTEX
        vec4 a,b,c,shape,frame,tuning,anim;
        lcLoad(i,a,b,c,shape,frame,tuning,anim);
#else
        vec4 a=lcRead(i,0),b=lcRead(i,1),c=lcRead(i,2),shape=lcRead(i,3),frame=lcRead(i,4);
        vec4 tuning=lcRead(i,5),anim=lcRead(i,6);
#endif
#ifdef LC_TRACKS
        c=lcAnimate(i,c);
#endif
        if(c.a<=0.)continue;
        if(anim.x>0.)c.a*=1.-anim.x*(.5+.5*cos(6.2831853*lcTime*anim.y));
        vec3 v=p-a.xyz;
        float d=max(length(v),.001);
        vec3 axis=normalize(b.xyz-a.xyz);
        float radius=max(.01,b.w);
#ifdef LC_COMPACT
        // Even when the surface is out of range a beam can cross the eye ray.
        if(a.w<=1. && d>radius){
            float t=clamp(dot(a.xyz-eye,dir),0.,distanceToEye);
            float reach=max(radius,max(1.6,lens.x>0.?.5+.24*t:0.));
            vec3 nearRay=eye+dir*t-a.xyz;
            if(dot(nearRay,nearRay)>reach*reach)continue;
        }
#endif
        float falloff=1.-smoothstep(0.,radius,d);
        vec3 power=c.rgb*c.a;
        float diffuse=.28+.72*abs(dot(n,v/d));
        float focus=1.;
        float glow=0.;
        float width=shape.x;
        vec2 extent=shape.xw;
        bool legacy=frame.x>.5;
        vec3 right=lcRight(axis,shape.z);
        vec3 up=cross(right,axis);
        if(a.w>=6.){
            mat3 transform=transpose(mat3(right,up,axis));
            float segment=lcFogDistance(transform*(eye-a.xyz),transform*dir,distanceToEye,vec3(extent,radius),a.w==7.);
            localFog+=vec4(c.rgb,1.)*(segment*c.a*.1);
            continue;
        }
        // Shadow offsets are absolute; base indexes the separate bounce table.
        int offset=int(tuning.x);
        float diag=length(lcSize);
        vec3 shadowVec=a.w==4.?p-.5*lcSize+axis*diag:v;
        vec2 shadowSize=a.w==4.?vec2(diag):extent*1.13;
        float plane=dot(v,axis);
        vec2 xy=vec2(dot(v,right),dot(v,up));
        float edge=lcEdge(xy,extent,legacy?1.32:0.);
        if(a.w>=2. && !legacy){
            // Distance to the closest point on the emitting rectangle.
            d=length(vec3(max(abs(xy)-extent,vec2(0.)),plane));
            falloff=1.-smoothstep(0.,radius,d);
        }
        if(a.w==1.) {
            focus=lcCone(v,axis,width,tuning.z)+.12*exp(-d*2.);
            glow=1.-smoothstep(.045,.103,d);
        }else if(a.w==2.){
            focus=lcWindow(v,axis,right,extent,legacy?1.12:0.,frame)+.28*exp(-.42*d);
            diffuse=.34+.66*abs(dot(n,axis));
            glow=1.-smoothstep(.02,.17,abs(dot(v,axis)));
            glow*=1.-smoothstep(.74,1.07,legacy?d/width:edge);
        }else if(a.w==4.){
            falloff=1.;
            diffuse=.1+.9*abs(dot(n,axis));
        }else if(a.w==3.||a.w==5.){
            if(a.w==5.){
                edge=length(xy/extent);
                d=length(vec3(xy*(1.-1./max(edge,1.)),plane));
                falloff=1.-smoothstep(0.,radius,d);
            }
            glow=(1.-smoothstep(.96,1.02,edge))*(1.-smoothstep(.018,.04,abs(plane)));
            focus=(anim.w<0.?1.:smoothstep(-.09,.05,plane))*exp(-d*(a.w==3.?1.9:.35));
        }else glow=1.-smoothstep(.03,.1,d);
        float visibility=1.;
        if(falloff>0. || (a.w!=2. && a.w!=4.))
            visibility=lcShadow(shadowVec,axis,right,up,shadowSize,a.w,offset,int(grid.w),tuning.y);
#ifdef LC_VERTEX
        // Terrain has no normal attribute. Use a diffuse average at shared corners.
        vec3 irradiance=power*focus*pow(falloff,abs(anim.w))*.7*visibility*anim.z;
        result+=irradiance;
        mist+=irradiance*.075;
        vec3 emission=power*glow*tuning.w;
        if(a.w==3.)result+=emission*.65;
        mist+=emission*(a.w==3.?.08:.75);
#else
        result+=power*(albedo+.075)*focus*pow(falloff,abs(anim.w))*diffuse*visibility*anim.z;
        if(material.y>0. && falloff>0. && visibility>0.){
            vec3 toward=a.w==4.?-axis:-v/max(.001,length(v));
            vec3 halfDir=(toward-dir)/max(.001,length(toward-dir));
            float shine=pow(max(0.,dot(halfDir,normal)),mix(160.,3.,sqrt(material.x)));
            float rim=pow(1.-clamp(dot(normal,-dir),0.,1.),5.);
            vec3 reflection=finish==2.?mix(surfaceColor,vec3(1.),rim):vec3(finish==1.?.35+2.*rim:1.);
            result+=reflection*power*shine*material.y*visibility*focus*falloff*max(0.,dot(normal,toward));
        }
        result+=power*glow*tuning.w*(a.w==3. ? albedo*.65+.08 : vec3(.75));
#endif
        if(a.w==4.)continue;
        float closest=clamp(dot(a.xyz-eye,dir),0.,distanceToEye);
        float off=length(eye+dir*closest-a.xyz);
        if(lens.x>0. && closest>0. && tuning.w>0.){
            float peak=max(power.r,max(power.g,power.b))*tuning.w;
            float excess=max(0.,peak-lens.y);
            float spread=.045+.022*closest;
            float radial=off;
            if(a.w>=2.){
                vec3 h=eye+dir*closest-a.xyz;
                vec2 r=vec2(dot(h,right),dot(h,up));
                radial=length(vec3(max(abs(r)-extent,vec2(0.)),dot(h,axis)));
            }
            if(excess>0. && radial<spread*10.){
                float visible=lcShadow(eye-a.xyz,axis,right,up,shadowSize,a.w,offset,int(grid.w),tuning.y);
                mist+=c.rgb*visible*excess*lens.x*.23*exp(-radial/spread);
            }
        }
        if(visibility>0. && a.w==3. && !legacy){
            vec3 nearRay=eye+dir*closest-a.xyz;
            vec2 uv=vec2(dot(nearRay,right),dot(nearRay,up))/extent;
            mist+=power*.16*exp(-max(max(abs(uv.x),abs(uv.y)),abs(dot(nearRay,axis))/min(extent.x,extent.y)));
        }else if(a.w!=2.)mist+=visibility*power*.16*exp(-off/(a.w==3.?width:.14));
#ifndef LC_COMPACT
        float bound=radius+((a.w==2. && !legacy)?length(extent):0.);
        if((a.w==1.||a.w==2.) && shape.y>0. && off<bound && fx.x>0.){
            float halfSpan=sqrt(max(0.,bound*bound-off*off));
            float start=max(0.,closest-halfSpan);
            float dt=(min(distanceToEye,closest+halfSpan)-start)/fx.x;
            float sum=0.;
            for(int j=0;j<int(fx.x);j++){
                vec3 samplePos=eye+dir*(start+(float(j)+jitter)*dt)-a.xyz;
                float m=a.w==1.?lcCone(samplePos,axis,width,tuning.z):lcWindow(samplePos,axis,right,extent,legacy?1.12:0.,frame);
                if(m<=0.)continue;
                m*=lcShadow(samplePos,axis,right,up,shadowSize,a.w,offset,int(grid.w),tuning.y);
                if(fx.y>0.)m*=1.+fx.y*sin(dot(samplePos,vec3(12.,18.,21.))+lcTime)*jitter;
                float depth=a.w==2. && !legacy?abs(dot(samplePos,axis)):length(samplePos);
                sum+=m*(1.-smoothstep(0.,radius,depth));
            }
            float beam=a.w==1.?lcShaft(eye-a.xyz,dir,distanceToEye,axis,radius,radius,width,tuning.z,frame.x):
                lcShaftWindow(eye-a.xyz,dir,distanceToEye,axis,right,extent,radius,radius,frame);
            shafts+=power*shape.y*beam*smoothstep(0.,.08,sum*dt);
        }
#endif
    }
#ifdef LC_VERTEX
    lcAdditive=vec4(mist,lcHaze(eye,dir,distanceToEye,lcSize,air,lcEnv.y,p.y));
    lcVolume=localFog;
    return result;
#else
    col=result+mist;
#endif
#ifdef LC_INTERPOLATE
    }
#endif
#ifndef LC_VERTEX
    if(fx.y>0.)shafts*=1.+fx.y*sin(dot(p,vec3(12.,18.,21.))+lcTime)*jitter;
    col+=shafts;
    col=min(col,vec3(.8))+.2*(1.-exp(-5.*max(vec3(0.),col-.8)));
#ifdef LC_INTERPOLATE
    float haze=interpolated?lcAdditive.a:lcHaze(eye,dir,distanceToEye,lcSize,air,lcEnv.y,p.y);
#else
    float haze=lcHaze(eye,dir,distanceToEye,lcSize,air,lcEnv.y,p.y);
#endif
    col=mix(col,max(col,lcFog),haze);
    if(localFog.w>0.)col=mix(col,localFog.rgb/localFog.w,1.-exp(-localFog.w));
    col*=exp2(grade.x)*vec3(1.+grade.w*.35,1.,1.-grade.w*.35);
    col=mix(vec3(dot(col,vec3(.2126,.7152,.0722))),col,grade.z);
    col=(col-.5)*grade.y+.5;
    vec2 uv=gl_FragCoord.xy/max(lcScreen,vec2(1.))-.5;
    if(fx.z<0.)jitter=lcRand(floor(gl_FragCoord.xy)+floor(lcTime*24.)*vec2(13.,19.));
    return max(vec3(0.),col*(1.-fx.w*smoothstep(.04,.5,dot(uv,uv)))+abs(fx.z)*(jitter-.5));
#endif
}
