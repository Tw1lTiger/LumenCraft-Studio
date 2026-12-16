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
float lcWindow(vec3 v,vec3 axis,float width,float roll){
    vec3 u=lcRight(axis,roll);
    vec2 xy=vec2(dot(u,v),dot(cross(u,axis),v));
    float t=dot(axis,v);
    float edge=max(abs(xy.x),abs(xy.y)*1.12)/width;
    float bars=smoothstep(.02,.11,min(abs(xy.x),abs(xy.y)));
    return smoothstep(-.18,.08,t)*(1.-smoothstep(.78,1.12,edge))*(.44+.56*bars);
}
vec3 lcShade(vec3 albedo,vec3 p,vec3 eye){
    vec3 n=normalize(cross(dFdx(p),dFdy(p)));
    if(any(lessThan(p,vec3(-.001)))||any(greaterThan(p,lcSize+.001)))return albedo;
    vec3 ray=p-eye;
    float distanceToEye=max(length(ray),.0001);
    vec3 dir=ray/distanceToEye;
    vec3 result=albedo*lcEnv.x*vec3(1.,.9,.85);
    float jitter=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
    vec3 mist=vec3(0.);
    for(int i=0;i<lcCount;i++){
        vec4 a=lcA[i],b=lcB[i],c=lcC[i];
        vec3 v=p-a.xyz;
        float d=max(length(v),.001);
        vec3 axis=normalize(b.xyz-a.xyz);
        float radius=max(.01,b.w);
        float falloff=1.-smoothstep(0.,radius,d);
        vec3 power=c.rgb*c.a;
        float diffuse=.28+.72*abs(dot(n,v/d));
        float focus=1.;
        float glow=0.;
        float width=lcD[i].x;
        if(a.w==1.) {
            focus=lcCone(v,axis,width)+.12*exp(-d*2.);
            glow=1.-smoothstep(.045,.103,d);
        }else if(a.w==2.){
            focus=lcWindow(v,axis,width,lcD[i].z)+.28*exp(-.42*d);
            diffuse=.34+.66*abs(dot(n,axis));
            glow=1.-smoothstep(.02,.17,abs(dot(v,axis)));
            glow*=1.-smoothstep(.74,1.07,d/width);
        }else if(a.w==3.){
            float plane=dot(v,axis);
            vec3 right=lcRight(axis,lcD[i].z);
            vec2 xy=vec2(dot(v,right),dot(v,cross(right,axis)));
            glow=(1.-smoothstep(.96,1.02,max(abs(xy.x),abs(xy.y)*1.32)/width))*(1.-smoothstep(.018,.04,abs(plane)));
            focus=smoothstep(-.09,.05,plane)*exp(-d*1.9);
        }else glow=1.-smoothstep(.03,.1,d);
        result+=power*(albedo+.075)*focus*falloff*diffuse;
        result+=power*glow*(a.w==3. ? albedo*.65+.08 : vec3(.75));
        float closest=clamp(dot(a.xyz-eye,dir),0.,distanceToEye);
        float off=length(eye+dir*closest-a.xyz);
        if(a.w!=2.)mist+=power*.16*exp(-off/(a.w==3.?width:.14));
        if((a.w==1.||a.w==2.) && lcD[i].y>0. && off<radius){
            float halfSpan=sqrt(max(0.,radius*radius-off*off));
            float start=max(0.,closest-halfSpan);
            float dt=(min(distanceToEye,closest+halfSpan)-start)/16.;
            float sum=0.;
            for(int j=0;j<16;j++){
                vec3 samplePos=eye+dir*(start+(float(j)+jitter)*dt)-a.xyz;
                float m=a.w==1.?lcCone(samplePos,axis,width):lcWindow(samplePos,axis,width,lcD[i].z);
                sum+=m*(1.-smoothstep(0.,radius,length(samplePos)));
            }
            mist+=power*lcD[i].y*(1.-exp(-sum*dt))*.36;
        }
    }
    vec3 col=result+mist;
    col=min(col,vec3(.8))+.2*(1.-exp(-5.*max(vec3(0.),col-.8)));
    float haze=1.-exp(-max(0.,min(distanceToEye,length(lcSize))-.4)*lcEnv.y);
    return mix(col,max(col,lcFog),haze);
}
