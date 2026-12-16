// Shared viewport and vanilla shader. Position relative to the selection minimum.
float lcCone(vec3 v,vec3 axis,float slope){
    float t=dot(axis,v);
    float r=length(v-axis*t)/(.065+max(t,0.)*slope);
    return smoothstep(-.02,.06,t)*(1.-smoothstep(.45,1.,r));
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
vec3 lcLocal(vec3 albedo,vec3 p,vec3 eye,vec3 n,vec3 lcSize,vec2 lcEnv,vec3 lcFog,int first,int last){
    vec3 ray=p-eye;
    float distanceToEye=max(length(ray),.0001);
    vec3 dir=ray/distanceToEye;
    vec3 result=albedo*lcEnv.x*vec3(1.,.9,.85);
    float jitter=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
    vec3 mist=vec3(0.);
    for(int i=first;i<last;i++){
        vec4 a=lcRead(i,0),b=lcRead(i,1),c=lcRead(i,2),shape=lcRead(i,3),frame=lcRead(i,4);
        vec3 v=p-a.xyz;
        float d=max(length(v),.001);
        vec3 axis=normalize(b.xyz-a.xyz);
        float radius=max(.01,b.w);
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
        float plane=dot(v,axis);
        vec2 xy=vec2(dot(v,right),dot(v,up));
        float edge=lcEdge(xy,extent,legacy?1.32:0.);
        if(a.w>=2. && !legacy){
            // Distance to the closest point on the emitting rectangle.
            d=length(vec3(max(abs(xy)-extent,vec2(0.)),plane));
            falloff=1.-smoothstep(0.,radius,d);
        }
        if(a.w==1.) {
            focus=lcCone(v,axis,width)+.12*exp(-d*2.);
            glow=1.-smoothstep(.045,.103,d);
        }else if(a.w==2.){
            focus=lcWindow(v,axis,right,extent,legacy?1.12:0.,frame)+.28*exp(-.42*d);
            diffuse=.34+.66*abs(dot(n,axis));
            glow=1.-smoothstep(.02,.17,abs(dot(v,axis)));
            glow*=1.-smoothstep(.74,1.07,legacy?d/width:edge);
        }else if(a.w==3.){
            glow=(1.-smoothstep(.96,1.02,edge))*(1.-smoothstep(.018,.04,abs(plane)));
            focus=smoothstep(-.09,.05,plane)*exp(-d*1.9);
        }else glow=1.-smoothstep(.03,.1,d);
        result+=power*(albedo+.075)*focus*falloff*diffuse;
        result+=power*glow*(a.w==3. ? albedo*.65+.08 : vec3(.75));
        float closest=clamp(dot(a.xyz-eye,dir),0.,distanceToEye);
        float off=length(eye+dir*closest-a.xyz);
        if(a.w==3. && !legacy){
            vec3 nearRay=eye+dir*closest-a.xyz;
            vec2 uv=vec2(dot(nearRay,right),dot(nearRay,up))/extent;
            mist+=power*.16*exp(-max(max(abs(uv.x),abs(uv.y)),abs(dot(nearRay,axis))/min(extent.x,extent.y)));
        }else if(a.w!=2.)mist+=power*.16*exp(-off/(a.w==3.?width:.14));
        float bound=radius+((a.w==2. && !legacy)?length(extent):0.);
        if((a.w==1.||a.w==2.) && shape.y>0. && off<bound){
            float halfSpan=sqrt(max(0.,bound*bound-off*off));
            float start=max(0.,closest-halfSpan);
            float dt=(min(distanceToEye,closest+halfSpan)-start)/16.;
            float sum=0.;
            for(int j=0;j<16;j++){
                vec3 samplePos=eye+dir*(start+(float(j)+jitter)*dt)-a.xyz;
                float m=a.w==1.?lcCone(samplePos,axis,width):lcWindow(samplePos,axis,right,extent,legacy?1.12:0.,frame);
                float depth=a.w==2. && !legacy?abs(dot(samplePos,axis)):length(samplePos);
                sum+=m*(1.-smoothstep(0.,radius,depth));
            }
            mist+=power*shape.y*(1.-exp(-sum*dt))*.36;
        }
    }
    vec3 col=result+mist;
    col=min(col,vec3(.8))+.2*(1.-exp(-5.*max(vec3(0.),col-.8)));
    float haze=1.-exp(-max(0.,min(distanceToEye,length(lcSize))-.4)*lcEnv.y);
    return mix(col,max(col,lcFog),haze);
}
